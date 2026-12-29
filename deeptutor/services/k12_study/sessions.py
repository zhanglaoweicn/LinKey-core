"""Structured daily study sessions, step state and event stream.

A session is a small, resumable state machine.  The chat/tutoring surfaces log
facts (answers, hints, retells, stuck/aha moments) instead of reconstructing
them later from conversation text.  Modes mirror the self-study design:

* full  完整学习日: warmup → lesson → retell → practice → quiz → closure
* light 轻保温日:   warmup → review
* free  自由探索日: explore

The service stores only facts; it never invents a mastery judgement here.  The
evidence ledger and report layer consume these events.
"""

from __future__ import annotations
from contextlib import closing

from datetime import date, datetime, timedelta
import json
import time
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.services.k12_study import store as _store
from deeptutor.services.k12_study.course_profiles import normalize_subject

MODE_LABELS = {
    "full": "完整学习日",
    "light": "轻保温日",
    "free": "自由探索日",
}

STAGE_LABELS = {
    "warmup": "先修保温",
    "lesson": "课件学习",
    "retell": "合上讲一遍",
    "practice": "分步练习",
    "quiz": "小测验",
    "closure": "收尾记录",
    "review": "错题回看",
    "explore": "自由探索",
    "done": "今天收工",
}

MODE_STAGES: dict[str, tuple[str, ...]] = {
    "full": ("warmup", "lesson", "retell", "practice", "quiz", "closure"),
    "light": ("warmup", "review"),
    "free": ("explore",),
}

EVENT_KINDS = {
    "ask",
    "answer",
    "hint",
    "retell",
    "stuck",
    "aha",
    "idle",
    "note",
    "stage_completed",
    "session_start",
}


class SessionCreateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    child_id: str = "default"
    mode: Literal["full", "light", "free"] = "full"
    subject: str = ""
    node_id: str = ""
    node_title: str = ""
    budget_min: int = Field(default=30, ge=5, le=240)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SessionEventIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: str
    node_id: str = ""
    subject: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)


class StageAdvanceIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    completed_stage: str = ""
    next_stage: str = ""
    summary: str = ""


def _local_date(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time()).astimezone().strftime("%Y-%m-%d")


def _day_window(date_str: str) -> tuple[float, float]:
    day = datetime.strptime(date_str, "%Y-%m-%d").astimezone()
    return day.timestamp(), (day + timedelta(days=1)).timestamp()


def _payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    # Bound stored payloads so an accidental huge paste cannot bloat SQLite.
    encoded = _store.json_dumps(payload)
    if len(encoded) > 12000:
        # Keep a bounded prefix of likely-useful fields instead of dropping all.
        trimmed = {
            str(k): (str(v)[:500] if isinstance(v, str) else v)
            for k, v in payload.items()
            if k in {
                "question",
                "item_id",
                "correct",
                "hint_level",
                "hints_level",
                "seconds",
                "wrong_pattern",
                "quality",
                "detail",
                "qType",
                "text",
                "topic",
                "stage",
                "next_stage",
            }
        }
        encoded = _store.json_dumps(trimmed)
        if len(encoded) > 12000:
            raise ValueError("event payload is too large")
        return trimmed
    return payload


def _row_to_session(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "child_id": row["child_id"],
        "date": row["date"],
        "mode": row["mode"],
        "mode_label": MODE_LABELS.get(row["mode"], row["mode"]),
        "status": row["status"],
        "subject": row["subject"],
        "node_id": row["node_id"],
        "node_title": row["node_title"],
        "stage": row["stage"],
        "stage_label": STAGE_LABELS.get(row["stage"], row["stage"]),
        "budget_min": int(row["budget_min"] or 0),
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
        "metadata": _store.json_loads(row["metadata_json"], {}),
    }


def _row_to_event(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "session_id": row["session_id"],
        "child_id": row["child_id"],
        "kind": row["kind"],
        "node_id": row["node_id"],
        "subject": row["subject"],
        "payload": _store.json_loads(row["payload_json"], {}),
        "created_at": row["created_at"],
    }


def _steps_for(mode: str, stage: str, status: str) -> list[dict[str, Any]]:
    stages = MODE_STAGES.get(mode, MODE_STAGES["full"])
    if status == "completed" or stage == "done":
        current_index = len(stages)
    else:
        try:
            current_index = stages.index(stage)
        except ValueError:
            current_index = 0
    out: list[dict[str, Any]] = []
    for index, key in enumerate(stages):
        if index < current_index:
            state = "done"
        elif index == current_index:
            state = "current"
        else:
            state = "todo"
        out.append({"key": key, "label": STAGE_LABELS.get(key, key), "state": state})
    return out


def _session_payload(
    conn: Any,
    row: Any,
    *,
    include_events: bool = False,
) -> dict[str, Any]:
    session = _row_to_session(row)
    stages = MODE_STAGES.get(session["mode"], MODE_STAGES["full"])
    if session["status"] == "completed" or session["stage"] == "done":
        next_step = None
        current_step = None
    else:
        current_step = session["stage"] if session["stage"] in stages else stages[0]
        next_step = {
            "stage": current_step,
            "label": STAGE_LABELS.get(current_step, current_step),
        }
    session["steps"] = _steps_for(session["mode"], session["stage"], session["status"])
    session["current_step"] = current_step
    session["next_step"] = next_step
    session["stages"] = list(stages)
    if include_events:
        rows = conn.execute(
            "SELECT * FROM events WHERE session_id = ? ORDER BY id ASC",
            (session["id"],),
        ).fetchall()
        session["events"] = [_row_to_event(r) for r in rows]
    return session


def create_session(
    payload: dict[str, Any] | SessionCreateIn,
    *,
    home: str | None = None,
) -> dict[str, Any]:
    item = payload if isinstance(payload, SessionCreateIn) else SessionCreateIn.model_validate(payload or {})
    child_id = str(item.child_id or "default").strip() or "default"
    stages = MODE_STAGES[item.mode]
    session_id = "sess_" + uuid4().hex[:16]
    now = time.time()
    date_str = _local_date(now)
    subject = normalize_subject(item.subject)
    with closing(_store.connect(home)) as conn:
        # One active session per child: starting another closes the stale one
        # rather than leaving two "current" breaks competing in the UI.
        active = conn.execute(
            "SELECT * FROM sessions WHERE child_id = ? AND status = 'active' ORDER BY started_at DESC",
            (child_id,),
        ).fetchall()
        for old in active:
            conn.execute(
                "UPDATE sessions SET status = 'abandoned', ended_at = ?, stage = 'done' WHERE id = ?",
                (now, old["id"]),
            )
        conn.execute(
            """INSERT INTO sessions
               (id, child_id, date, mode, status, subject, node_id, node_title,
                stage, budget_min, started_at, metadata_json)
               VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?)""",
            (
                session_id,
                child_id,
                date_str,
                item.mode,
                subject,
                str(item.node_id or "").strip(),
                str(item.node_title or "").strip(),
                stages[0],
                int(item.budget_min),
                now,
                _store.json_dumps(item.metadata),
            ),
        )
        conn.execute(
            """INSERT INTO events
               (session_id, child_id, kind, node_id, subject, payload_json, created_at)
               VALUES (?, ?, 'session_start', ?, ?, ?, ?)""",
            (
                session_id,
                child_id,
                str(item.node_id or "").strip(),
                subject,
                _store.json_dumps(
                    {
                        "mode": item.mode,
                        "budget_min": int(item.budget_min),
                        "stage": stages[0],
                        "node_title": str(item.node_title or "").strip(),
                    }
                ),
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        session = _session_payload(conn, row, include_events=True)
    session["resumed"] = False
    return session


def _get_session_row(conn: Any, session_id: str) -> Any:
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (str(session_id),)).fetchone()
    if row is None:
        raise ValueError("session not found")
    return row


def get_session(session_id: str, *, home: str | None = None) -> dict[str, Any]:
    with closing(_store.connect(home)) as conn:
        row = _get_session_row(conn, session_id)
        return _session_payload(conn, row, include_events=True)


def get_current_session(
    child_id: str = "default",
    *,
    home: str | None = None,
) -> dict[str, Any] | None:
    clean_child = str(child_id or "default").strip() or "default"
    today = _local_date()
    with closing(_store.connect(home)) as conn:
        row = conn.execute(
            """SELECT * FROM sessions
               WHERE child_id = ? AND status = 'active'
               ORDER BY started_at DESC LIMIT 1""",
            (clean_child,),
        ).fetchone()
        if row is None:
            row = conn.execute(
                """SELECT * FROM sessions
                   WHERE child_id = ? AND date = ?
                   ORDER BY started_at DESC LIMIT 1""",
                (clean_child, today),
            ).fetchone()
        if row is None:
            return None
        session = _session_payload(conn, row, include_events=True)
    session["is_today"] = session["date"] == today
    session["resumed"] = session["status"] == "active" and session["date"] != today
    return session


def advance_stage(
    session_id: str,
    payload: dict[str, Any] | StageAdvanceIn | None = None,
    *,
    home: str | None = None,
) -> dict[str, Any]:
    item = (
        payload
        if isinstance(payload, StageAdvanceIn)
        else StageAdvanceIn.model_validate(payload or {})
    )
    now = time.time()
    with closing(_store.connect(home)) as conn:
        row = _get_session_row(conn, session_id)
        if row["status"] != "active":
            raise ValueError("session is not active")
        mode = row["mode"]
        stages = MODE_STAGES.get(mode, MODE_STAGES["full"])
        current = row["stage"]
        if item.completed_stage and item.completed_stage != current:
            raise ValueError(
                f"completed_stage {item.completed_stage!r} does not match current stage {current!r}"
            )
        try:
            index = stages.index(current)
        except ValueError:
            raise ValueError(f"invalid current stage: {current!r}") from None
        default_next = stages[index + 1] if index + 1 < len(stages) else "done"
        next_stage = item.next_stage or default_next
        if next_stage != "done" and next_stage not in stages:
            raise ValueError(f"invalid next_stage: {next_stage!r}")
        if next_stage != "done":
            next_index = stages.index(next_stage)
            if next_index <= index:
                raise ValueError("next_stage must move forward")
        status = "completed" if next_stage == "done" else "active"
        ended_at = now if status == "completed" else None
        conn.execute(
            "UPDATE sessions SET stage = ?, status = ?, ended_at = ? WHERE id = ?",
            (next_stage, status, ended_at, session_id),
        )
        conn.execute(
            """INSERT INTO events
               (session_id, child_id, kind, node_id, subject, payload_json, created_at)
               VALUES (?, ?, 'stage_completed', ?, ?, ?, ?)""",
            (
                session_id,
                row["child_id"],
                row["node_id"],
                row["subject"],
                _store.json_dumps(
                    {
                        "stage": current,
                        "next_stage": next_stage,
                        "summary": str(item.summary or "")[:500],
                    }
                ),
                now,
            ),
        )
        conn.commit()
        fresh = _get_session_row(conn, session_id)
        return _session_payload(conn, fresh, include_events=True)


def log_event(
    session_id: str,
    payload: dict[str, Any] | SessionEventIn,
    *,
    home: str | None = None,
) -> dict[str, Any]:
    item = payload if isinstance(payload, SessionEventIn) else SessionEventIn.model_validate(payload or {})
    kind = str(item.kind or "").strip()
    if kind not in EVENT_KINDS:
        raise ValueError(f"unsupported event kind: {kind or 'missing'}")
    if kind in ("stage_completed", "session_start"):
        raise ValueError(f"{kind} is written by the session lifecycle, not the event API")
    clean_payload = _payload(item.payload)
    if kind == "retell":
        quality = clean_payload.get("quality")
        if quality is not None and quality not in ("full", "partial", "none"):
            raise ValueError("retell.quality must be full, partial or none")
    if kind == "answer" and "correct" in clean_payload:
        if not isinstance(clean_payload.get("correct"), bool):
            raise ValueError("answer.correct must be boolean")
    now = time.time()
    with closing(_store.connect(home)) as conn:
        row = _get_session_row(conn, session_id)
        if row["status"] != "active":
            raise ValueError("session is not active")
        node_id = str(item.node_id or row["node_id"] or "").strip()
        subject = normalize_subject(item.subject or row["subject"])
        cursor = conn.execute(
            """INSERT INTO events
               (session_id, child_id, kind, node_id, subject, payload_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                session_id,
                row["child_id"],
                kind,
                node_id,
                subject,
                _store.json_dumps(clean_payload),
                now,
            ),
        )
        conn.commit()
        event_row = conn.execute("SELECT * FROM events WHERE id = ?", (cursor.lastrowid,)).fetchone()
        event = _row_to_event(event_row)
        # A passed retell in a session is explanation evidence when the
        # session is attached to a knowledge node. Keep this best-effort: a
        # missing profile/card must never fail the event write itself.
        if kind == "retell" and node_id:
            quality = str(clean_payload.get("quality") or "partial")
            try:
                from deeptutor.services.k12_study import evidence as _evidence

                _evidence.record_evidence(
                    {
                        "child_id": row["child_id"],
                        "node_id": node_id,
                        "subject": subject,
                        "evidence_type": "explanation",
                        "result": (
                            "passed"
                            if quality == "full"
                            else ("partial" if quality == "partial" else "incorrect")
                        ),
                        "retell_passed": quality == "full",
                        "hints_level": 0,
                        "independence": "independent",
                        "source": "daily_session_retell",
                        "source_id": session_id,
                        "session_id": session_id,
                    },
                    home=home,
                )
            except Exception:  # noqa: BLE001 — evidence hook is additive, never blocks the event
                pass
        return event


def sessions_for_date(
    child_id: str,
    date_str: str,
    *,
    home: str | None = None,
) -> list[dict[str, Any]]:
    clean_child = str(child_id or "default").strip() or "default"
    start, end = _day_window(date_str)
    with closing(_store.connect(home)) as conn:
        rows = conn.execute(
            """SELECT * FROM sessions
               WHERE child_id = ? AND started_at >= ? AND started_at < ?
               ORDER BY started_at ASC""",
            (clean_child, start, end),
        ).fetchall()
        return [_session_payload(conn, row, include_events=False) for row in rows]


def events_for_date(
    child_id: str,
    date_str: str,
    *,
    home: str | None = None,
) -> list[dict[str, Any]]:
    clean_child = str(child_id or "default").strip() or "default"
    start, end = _day_window(date_str)
    with closing(_store.connect(home)) as conn:
        rows = conn.execute(
            """SELECT * FROM events
               WHERE child_id = ? AND created_at >= ? AND created_at < ?
               ORDER BY created_at ASC, id ASC""",
            (clean_child, start, end),
        ).fetchall()
        return [_row_to_event(row) for row in rows]


def sessions_between(
    child_id: str,
    start: float,
    end: float,
    *,
    home: str | None = None,
) -> list[dict[str, Any]]:
    clean_child = str(child_id or "default").strip() or "default"
    with closing(_store.connect(home)) as conn:
        rows = conn.execute(
            """SELECT * FROM sessions
               WHERE child_id = ? AND started_at >= ? AND started_at < ?
               ORDER BY started_at ASC""",
            (clean_child, start, end),
        ).fetchall()
        return [_session_payload(conn, row, include_events=False) for row in rows]


def events_between(
    child_id: str,
    start: float,
    end: float,
    *,
    home: str | None = None,
) -> list[dict[str, Any]]:
    clean_child = str(child_id or "default").strip() or "default"
    with closing(_store.connect(home)) as conn:
        rows = conn.execute(
            """SELECT * FROM events
               WHERE child_id = ? AND created_at >= ? AND created_at < ?
               ORDER BY created_at ASC, id ASC""",
            (clean_child, start, end),
        ).fetchall()
        return [_row_to_event(row) for row in rows]


def evidence_between(
    child_id: str,
    start: float,
    end: float,
    *,
    home: str | None = None,
) -> list[dict[str, Any]]:
    clean_child = str(child_id or "default").strip() or "default"
    with closing(_store.connect(home)) as conn:
        rows = conn.execute(
            """SELECT * FROM evidence
               WHERE child_id = ? AND created_at >= ? AND created_at < ?
               ORDER BY created_at ASC, rowid ASC""",
            (clean_child, start, end),
        ).fetchall()
    from deeptutor.services.k12_study.evidence import _row_to_evidence

    return [_row_to_evidence(row) for row in rows]



def log_answer_for_active_session(
    child_id: str,
    *,
    subject: str = "",
    node_id: str = "",
    item_id: str = "",
    correct: bool,
    hints_level: int = 0,
    question_text: str = "",
    home: str | None = None,
) -> dict[str, Any] | None:
    """Mirror a real training answer into the child's current active session.

    Best-effort: no active session means this returns None and the existing
    training flow is untouched. The answer event is what the daily report's
    independence/retell breakdown and active-session UI consume.
    """
    try:
        current = get_current_session(child_id, home=home)
        if not current or current.get("status") != "active":
            return None
        payload = {
            "item_id": str(item_id or ""),
            "question": str(question_text or "")[:240],
            "correct": bool(correct),
            "hint_level": max(0, int(hints_level or 0)),
        }
        return log_event(
            str(current["id"]),
            {
                "kind": "answer",
                "node_id": str(node_id or current.get("node_id") or ""),
                "subject": str(subject or current.get("subject") or ""),
                "payload": payload,
            },
            home=home,
        )
    except Exception:  # noqa: BLE001 — session mirroring never blocks grading
        return None

__all__ = [
    "EVENT_KINDS",
    "MODE_LABELS",
    "MODE_STAGES",
    "STAGE_LABELS",
    "SessionCreateIn",
    "SessionEventIn",
    "StageAdvanceIn",
    "advance_stage",
    "create_session",
    "events_between",
    "events_for_date",
    "evidence_between",
    "get_current_session",
    "get_session",
    "log_event",
    "log_answer_for_active_session",
    "sessions_between",
    "sessions_for_date",
]
