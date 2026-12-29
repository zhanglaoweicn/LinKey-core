"""Knowledge-node evidence ledger and L0-L4 mastery state machine.

The existing per-mistake ``mastery_probability`` stays untouched: it schedules
one wrong question's review.  This module tracks a learner's *knowledge node*
mastery from durable evidence records:

* activity/看课/练过只到 L1；
* 提取/应用练习累计达到阈值到 L2；
* 独立复测达到课程门槛 + 复述通过到 L3；
* 变式/迁移或编程运行通过到 L4；
* 延迟复测失败会把 L3 降回 L2 并标「待复测」，L4 不自动降级；
* 学生自评（如课后自检「我做对了」）只作为接触/活动记录，不计入 L2-L4。

Nothing here promotes mastery from an unconfirmed (advisory) course profile,
from a self-reported record, or from a record whose scoring model requires
manual confirmation.
"""

from __future__ import annotations
from contextlib import closing

import json
import time
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.services.k12_study import store as _store
from deeptutor.services.k12_study.course_profiles import (
    is_authoritative,
    normalize_subject,
    resolve_course_profile,
)

EVIDENCE_TYPES = (
    "activity",
    "retrieval",
    "explanation",
    "application",
    "delayed_retest",
    "transfer",
    "code_run",
)

INDEPENDENCE_LEVELS = (
    "independent",
    "light_support",
    "repeated_support",
    "dependent",
    "unknown",
)

RESULT_VALUES = (
    "correct",
    "incorrect",
    "partial",
    "passed",
    "failed",
    "completed",
)


class EvidenceRecordIn(BaseModel):
    """One evidence/activity record submitted by a learning surface."""

    model_config = ConfigDict(extra="ignore")

    child_id: str = "default"
    node_id: str = ""
    subject: str = ""
    title: str = ""
    evidence_type: Literal[
        "activity",
        "retrieval",
        "explanation",
        "application",
        "delayed_retest",
        "transfer",
        "code_run",
    ] = "retrieval"
    result: Literal[
        "correct",
        "incorrect",
        "partial",
        "passed",
        "failed",
        "completed",
    ] = "correct"
    score: float | None = None
    total: float | None = None
    accuracy: float | None = None
    hints_level: int = Field(default=0, ge=0, le=5)
    independence: Literal[
        "independent",
        "light_support",
        "repeated_support",
        "dependent",
        "unknown",
    ] = "independent"
    retell_passed: bool | None = None
    manual_confirmed: bool = False
    self_reported: bool = False
    assessment_mode: str = ""
    source: str = ""
    source_id: str = ""
    session_id: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


def _outcome(record: dict[str, Any]) -> float:
    evidence_type = str(record.get("evidence_type") or "")
    result = str(record.get("result") or "")
    if evidence_type == "activity":
        return 0.0
    if evidence_type == "explanation":
        if record.get("retell_passed") is True or result in ("passed", "correct", "completed"):
            return 1.0
        if result == "partial":
            return 0.5
        return 0.0
    score, total = record.get("score"), record.get("total")
    if isinstance(score, (int, float)) and isinstance(total, (int, float)) and total > 0:
        return max(0.0, min(1.0, float(score) / float(total)))
    accuracy = record.get("accuracy")
    if isinstance(accuracy, (int, float)):
        return max(0.0, min(1.0, float(accuracy)))
    if result in ("correct", "passed", "completed"):
        return 1.0
    if result == "partial":
        return 0.5
    return 0.0


def _passed(record: dict[str, Any]) -> bool:
    if str(record.get("evidence_type") or "") == "explanation":
        return bool(record.get("retell_passed")) or str(record.get("result") or "") in (
            "passed",
            "correct",
            "completed",
        )
    return _outcome(record) >= 0.8


def _record_hints(record: dict[str, Any]) -> int:
    try:
        return max(0, int(record.get("hints_level") or 0))
    except (TypeError, ValueError):
        return 0


def _record_independence(record: dict[str, Any]) -> str:
    value = str(record.get("independence") or "unknown")
    return value if value in INDEPENDENCE_LEVELS else "unknown"


def _review_window_days(records: list[dict[str, Any]], mastery: int) -> int | None:
    if mastery < 3:
        return 1 if any(
            str(r.get("evidence_type") or "") not in ("activity",)
            for r in records
            if int(r.get("counts_as_evidence") or 0) and not bool(r.get("self_reported"))
        ) else None
    delayed = sorted(
        (
            r
            for r in records
            if int(r.get("counts_as_evidence") or 0)
            and str(r.get("evidence_type") or "") == "delayed_retest"
        ),
        key=lambda r: float(r.get("created_at") or 0),
    )
    if delayed and not _passed(delayed[-1]):
        return 3
    delayed_passes = sum(1 for r in delayed if _passed(r))
    if delayed_passes >= 2:
        return 30
    if delayed_passes >= 1:
        return 14
    return 7


def compute_node_state(
    records: list[dict[str, Any]],
    profile: dict[str, Any],
) -> dict[str, Any]:
    """Derive (mastery_level, evidence_state, next_review_at) from all records."""
    if not records:
        return {
            "mastery_level": 0,
            "evidence_state": "none",
            "next_review_at": None,
            "last_touched": None,
        }
    ordered = sorted(records, key=lambda r: float(r.get("created_at") or 0))
    formal = [
        r
        for r in ordered
        if int(r.get("counts_as_evidence") or 0) and not bool(r.get("self_reported"))
    ]
    self_report_records = [r for r in ordered if bool(r.get("self_reported"))]
    activity_records = [
        r
        for r in ordered
        if str(r.get("evidence_type") or "") == "activity" and not bool(r.get("self_reported"))
    ]
    last_touched = float(ordered[-1].get("created_at") or time.time())

    # L1 — 有学习活动记录（含看课/练习/自评自检），不代表掌握。
    mastery = 1 if (formal or activity_records or self_report_records) else 0

    # L2 — 提取/应用练习 ≥3 次、提示不超过 S2、正确率 ≥60%。
    retrieval = [
        r
        for r in formal
        if str(r.get("evidence_type") or "") in ("retrieval", "application")
        and _record_hints(r) <= 2
    ]
    if len(retrieval) >= 3:
        accuracy = sum(_outcome(r) for r in retrieval) / len(retrieval)
        if accuracy >= 0.6:
            mastery = max(mastery, 2)

    # L3 — 独立复测达到课程门槛（默认 5 题且 ≥80%）+ 复述通过。
    requirements = profile.get("evidence_requirements") or {}
    min_items = max(1, int(requirements.get("min_items") or 5))
    min_accuracy = float(requirements.get("min_accuracy") or 0.8)
    require_retell = bool(requirements.get("require_retell", True))
    assessments = [
        r
        for r in formal
        if str(r.get("evidence_type") or "") in ("retrieval", "application", "delayed_retest")
        and _record_hints(r) <= 1
        and _record_independence(r) in ("independent", "light_support", "unknown")
    ]
    retell_ok = any(
        str(r.get("evidence_type") or "") == "explanation"
        and _passed(r)
        and _record_hints(r) == 0
        for r in formal
    )
    if len(assessments) >= min_items:
        accuracy = sum(_outcome(r) for r in assessments) / len(assessments)
        if accuracy >= min_accuracy and (retell_ok or not require_retell):
            mastery = max(mastery, 3)

    # L4 — 变式/迁移或编程运行通过，且无提示、独立完成。
    if any(
        str(r.get("evidence_type") or "") in ("transfer", "code_run")
        and _passed(r)
        and _record_hints(r) == 0
        and _record_independence(r) == "independent"
        for r in formal
    ):
        mastery = max(mastery, 4)

    # 延迟复测失败：L3 降到 L2（历史记录保留，不撤销点亮）；L4 不自动降级。
    evidence_state = "activity"
    if formal:
        delayed = sorted(
            (
                r
                for r in formal
                if str(r.get("evidence_type") or "") == "delayed_retest"
            ),
            key=lambda r: float(r.get("created_at") or 0),
        )
        delayed_failed = bool(delayed and not _passed(delayed[-1]))
        if mastery == 3 and delayed_failed:
            mastery = 2
        if mastery >= 3:
            evidence_state = "verified"
        else:
            evidence_state = "pending_retest"
    elif activity_records or self_report_records:
        evidence_state = "activity"
    else:
        evidence_state = "none"

    days = _review_window_days(ordered, mastery)
    next_review_at = last_touched + days * 86400 if days is not None else None
    return {
        "mastery_level": mastery,
        "evidence_state": evidence_state,
        "next_review_at": next_review_at,
        "last_touched": last_touched,
    }


def _card_meta(node_id: str, subject: str, title: str, home: str | None) -> tuple[str, str]:
    clean_subject = subject
    clean_title = title
    if (not clean_subject or not clean_title) and node_id:
        try:
            from deeptutor.services.knowledge_cards.store import get_card

            card = get_card(node_id, home=home)
        except Exception:  # noqa: BLE001 — card lookup is best-effort metadata
            card = None
        if isinstance(card, dict):
            clean_subject = clean_subject or str(card.get("subject") or "")
            clean_title = clean_title or str(card.get("title") or "")
    return normalize_subject(clean_subject), clean_title or node_id


def _row_to_evidence(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "child_id": row["child_id"],
        "node_id": row["node_id"],
        "subject": row["subject"],
        "title": row["title"],
        "evidence_type": row["evidence_type"],
        "result": row["result"],
        "outcome": float(row["outcome"] or 0),
        "hints_level": int(row["hints_level"] or 0),
        "independence": row["independence"],
        "retell_passed": None if row["retell_passed"] is None else bool(row["retell_passed"]),
        "manual_confirmed": bool(row["manual_confirmed"]),
        "self_reported": bool(row["self_reported"]),
        "assessment_mode": row["assessment_mode"],
        "counts_as_evidence": bool(row["counts_as_evidence"]),
        "profile_status": row["profile_status"],
        "source": row["source"],
        "source_id": row["source_id"],
        "session_id": row["session_id"],
        "metadata": _store.json_loads(row["metadata_json"], {}),
        "created_at": float(row["created_at"]),
    }


def _row_to_node(row: Any) -> dict[str, Any]:
    return {
        "node_id": row["node_id"],
        "child_id": row["child_id"],
        "subject": row["subject"],
        "title": row["title"],
        "mastery_level": int(row["mastery_level"] or 0),
        "evidence_state": row["evidence_state"],
        "last_touched": row["last_touched"],
        "next_review_at": row["next_review_at"],
        "profile_status": row["profile_status"],
        "updated_at": row["updated_at"],
    }


def record_evidence(
    payload: dict[str, Any] | EvidenceRecordIn,
    *,
    home: str | None = None,
) -> dict[str, Any]:
    record = payload if isinstance(payload, EvidenceRecordIn) else EvidenceRecordIn.model_validate(payload or {})
    child_id = str(record.child_id or "default").strip() or "default"
    node_id = str(record.node_id or "").strip()
    if not node_id:
        raise ValueError("node_id is required")
    subject, title = _card_meta(node_id, normalize_subject(record.subject), record.title.strip(), home)
    profile = resolve_course_profile(subject, home=home)
    authoritative = is_authoritative(profile)
    scoring = profile.get("scoring_model") or {}
    rule = scoring.get(record.assessment_mode) if record.assessment_mode else None
    manual_required = bool(
        isinstance(rule, dict)
        and rule.get("manual_confirm")
        and not record.manual_confirmed
    )
    rule_counts = True if not isinstance(rule, dict) else bool(rule.get("counts_as_evidence", True))
    is_activity = record.evidence_type == "activity"
    self_reported = bool(record.self_reported)
    # 自评只留档为学习接触记录，不进入掌握度证据池。
    counts_as_evidence = bool(
        authoritative
        and not is_activity
        and not self_reported
        and not manual_required
        and rule_counts
    )

    data = record.model_dump()
    data.update(
        {
            "child_id": child_id,
            "node_id": node_id,
            "subject": subject,
            "title": title,
            "hints_level": int(record.hints_level or 0),
            "independence": record.independence,
            "retell_passed": record.retell_passed,
        }
    )
    outcome = _outcome(data)
    evidence_id = uuid4().hex[:16]
    created_at = float(payload_ts(data.get("created_at")) or time.time()) if isinstance(payload, dict) else time.time()

    with closing(_store.connect(home)) as conn:
        conn.execute(
            """INSERT INTO evidence
               (id, child_id, node_id, subject, title, evidence_type, result, outcome,
                hints_level, independence, retell_passed, manual_confirmed,
                self_reported, assessment_mode, counts_as_evidence, profile_status,
                source, source_id, session_id, metadata_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                evidence_id,
                child_id,
                node_id,
                subject,
                title,
                record.evidence_type,
                record.result,
                outcome,
                int(record.hints_level or 0),
                record.independence,
                None if record.retell_passed is None else int(bool(record.retell_passed)),
                int(bool(record.manual_confirmed)),
                int(self_reported),
                str(record.assessment_mode or ""),
                int(counts_as_evidence),
                str(profile.get("profile_status") or ""),
                str(record.source or ""),
                str(record.source_id or ""),
                str(record.session_id or ""),
                _store.json_dumps(record.metadata),
                created_at,
            ),
        )
        rows = conn.execute(
            """SELECT * FROM evidence
               WHERE child_id = ? AND node_id = ?
               ORDER BY created_at ASC, rowid ASC""",
            (child_id, node_id),
        ).fetchall()
        node = None
        if authoritative and (counts_as_evidence or is_activity or self_reported):
            # Advisory, manually-unconfirmed or self-reported records are
            # audit-only: self-reported ones may touch L1 but never move L2-L4.
            state = compute_node_state([_row_to_evidence(r) for r in rows], profile)
            existing = conn.execute(
                "SELECT * FROM nodes WHERE child_id = ? AND node_id = ?",
                (child_id, node_id),
            ).fetchone()
            effective_subject = subject or (existing["subject"] if existing else "")
            effective_title = title or (existing["title"] if existing else node_id)
            conn.execute(
                """INSERT INTO nodes
                   (child_id, node_id, subject, title, mastery_level, evidence_state,
                    last_touched, next_review_at, profile_status, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(child_id, node_id) DO UPDATE SET
                     subject = excluded.subject,
                     title = excluded.title,
                     mastery_level = excluded.mastery_level,
                     evidence_state = excluded.evidence_state,
                     last_touched = excluded.last_touched,
                     next_review_at = excluded.next_review_at,
                     profile_status = excluded.profile_status,
                     updated_at = excluded.updated_at""",
                (
                    child_id,
                    node_id,
                    effective_subject,
                    effective_title,
                    state["mastery_level"],
                    state["evidence_state"],
                    state["last_touched"],
                    state["next_review_at"],
                    str(profile.get("profile_status") or ""),
                    time.time(),
                ),
            )
            node_row = conn.execute(
                "SELECT * FROM nodes WHERE child_id = ? AND node_id = ?",
                (child_id, node_id),
            ).fetchone()
            node = _row_to_node(node_row) if node_row else None
        elif authoritative:
            # Keep returning the existing node (if any) for the caller's UI.
            existing = conn.execute(
                "SELECT * FROM nodes WHERE child_id = ? AND node_id = ?",
                (child_id, node_id),
            ).fetchone()
            node = _row_to_node(existing) if existing else None
        conn.commit()

    return {
        "ok": True,
        "record": _row_to_evidence(
            {
                "id": evidence_id,
                "child_id": child_id,
                "node_id": node_id,
                "subject": subject,
                "title": title,
                "evidence_type": record.evidence_type,
                "result": record.result,
                "outcome": outcome,
                "hints_level": record.hints_level,
                "independence": record.independence,
                "retell_passed": record.retell_passed,
                "manual_confirmed": record.manual_confirmed,
                "self_reported": self_reported,
                "assessment_mode": record.assessment_mode,
                "counts_as_evidence": counts_as_evidence,
                "profile_status": str(profile.get("profile_status") or ""),
                "source": record.source,
                "source_id": record.source_id,
                "session_id": record.session_id,
                "metadata_json": _store.json_dumps(record.metadata),
                "created_at": created_at,
            }
        ),
        "node": node,
        "counted": counts_as_evidence,
        "self_reported": self_reported,
        "advisory": not authoritative,
        "manual_confirmation_required": manual_required,
        "profile_status": profile.get("profile_status"),
        "authorization": profile.get("authorization"),
    }


def payload_ts(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def list_evidence(
    child_id: str = "default",
    *,
    node_id: str = "",
    limit: int = 100,
    home: str | None = None,
) -> list[dict[str, Any]]:
    clean_child = str(child_id or "default").strip() or "default"
    safe_limit = max(1, min(int(limit or 100), 500))
    with closing(_store.connect(home)) as conn:
        if node_id:
            rows = conn.execute(
                """SELECT * FROM evidence
                   WHERE child_id = ? AND node_id = ?
                   ORDER BY created_at DESC, rowid DESC LIMIT ?""",
                (clean_child, node_id, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT * FROM evidence
                   WHERE child_id = ?
                   ORDER BY created_at DESC, rowid DESC LIMIT ?""",
                (clean_child, safe_limit),
            ).fetchall()
    return [_row_to_evidence(row) for row in rows]


def list_mastery(
    child_id: str = "default",
    *,
    subject: str = "",
    home: str | None = None,
) -> dict[str, Any]:
    clean_child = str(child_id or "default").strip() or "default"
    clean_subject = normalize_subject(subject)
    with closing(_store.connect(home)) as conn:
        if clean_subject:
            rows = conn.execute(
                """SELECT * FROM nodes WHERE child_id = ? AND subject = ?
                   ORDER BY mastery_level ASC, updated_at DESC""",
                (clean_child, clean_subject),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT * FROM nodes WHERE child_id = ?
                   ORDER BY mastery_level ASC, updated_at DESC""",
                (clean_child,),
            ).fetchall()
    nodes = [_row_to_node(row) for row in rows]
    counts = {str(level): 0 for level in range(5)}
    for node in nodes:
        level = int(node.get("mastery_level") or 0)
        if 0 <= level <= 4:
            counts[str(level)] += 1
    return {
        "child_id": clean_child,
        "subject": clean_subject,
        "nodes": nodes,
        "counts": {
            "total": len(nodes),
            "verified": sum(1 for n in nodes if int(n["mastery_level"]) >= 3),
            "pending": sum(1 for n in nodes if int(n["mastery_level"]) in (1, 2)),
            "levels": counts,
        },
    }


def get_node(
    child_id: str,
    node_id: str,
    *,
    home: str | None = None,
) -> dict[str, Any] | None:
    clean_child = str(child_id or "default").strip() or "default"
    with closing(_store.connect(home)) as conn:
        row = conn.execute(
            "SELECT * FROM nodes WHERE child_id = ? AND node_id = ?",
            (clean_child, str(node_id)),
        ).fetchone()
        if not row:
            return None
        records = conn.execute(
            """SELECT * FROM evidence WHERE child_id = ? AND node_id = ?
               ORDER BY created_at DESC, rowid DESC LIMIT 50""",
            (clean_child, str(node_id)),
        ).fetchall()
    return {
        "node": _row_to_node(row),
        "evidence": [_row_to_evidence(r) for r in records],
    }


__all__ = [
    "EVIDENCE_TYPES",
    "INDEPENDENCE_LEVELS",
    "RESULT_VALUES",
    "EvidenceRecordIn",
    "compute_node_state",
    "get_node",
    "list_evidence",
    "list_mastery",
    "record_evidence",
]
