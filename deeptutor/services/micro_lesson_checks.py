"""Post-lesson self-check questions and retell gate for micro-lessons.

Built-in/cloud lessons are tied to a knowledge card. This module exposes that
card's worked examples as short self-check questions and records the learner's
self-check / retell into the K12 evidence ledger (and active study session)
without changing the player or lesson generation pipelines.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.knowledge_cards.store import get_card

_TURN_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_BUILTIN_PREFIX = "builtin_"
_CLOUD_PREFIX = "cloud_"


def _text(value: Any, limit: int = 500) -> str:
    return str(value or "").strip()[:limit]


def resolve_lesson_card(
    turn_id: str, *, home: str | Path | None = None
) -> tuple[dict[str, Any] | None, str]:
    """Resolve the knowledge card behind a lesson turn id.

    Supports builtin_<card>, cloud_<lesson> (including _standard suffix), and
    generated lesson meta.json with an explicit card_id. Never guesses a card
    for unrelated generated lessons.
    """
    tid = str(turn_id or "").strip()
    if not _TURN_RE.fullmatch(tid):
        return None, ""
    if tid.startswith(_BUILTIN_PREFIX):
        cid = tid[len(_BUILTIN_PREFIX):]
        card = get_card(cid, home=home)
        return (card, cid) if card else (None, "")
    if tid.startswith(_CLOUD_PREFIX):
        key = tid[len(_CLOUD_PREFIX):]
        candidates = [key]
        if key.endswith("_standard"):
            candidates.append(key[: -len("_standard")])
        for cid in candidates:
            card = get_card(cid, home=home)
            if card:
                return card, cid
        return None, ""
    meta_path = (
        get_runtime_home(home)
        / "data"
        / "user"
        / "workspace"
        / "chat"
        / "video_lesson"
        / tid
        / "artifacts"
        / "meta.json"
    )
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    cid = _text(meta.get("card_id") if isinstance(meta, dict) else "", 80)
    if not cid:
        return None, ""
    card = get_card(cid, home=home)
    return (card, cid) if card else (None, "")


def _card_hint(card: dict[str, Any]) -> str:
    hints = card.get("hints_ladder") or []
    if not isinstance(hints, list):
        return ""
    for item in hints:
        if isinstance(item, dict):
            text = _text(item.get("hint") or item.get("text") or "", 240)
        else:
            text = _text(item, 240)
        if text:
            return text
    return ""


def _example_checks(card: dict[str, Any]) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []
    hint = _card_hint(card)
    examples = card.get("example_problems") or []
    if not isinstance(examples, list):
        return checks
    for example in examples:
        if len(checks) >= 2:
            break
        if not isinstance(example, dict):
            continue
        prompt = _text(example.get("question"), 500)
        answer = _text(example.get("answer"), 300)
        if not prompt or not answer:
            continue
        explanation = _text(example.get("check"), 400)
        if not explanation:
            steps = example.get("steps") or []
            if isinstance(steps, list):
                explanation = "；".join(_text(s, 120) for s in steps[-2:] if _text(s))
        checks.append(
            {
                "id": f"example-{len(checks) + 1}",
                "kind": "example",
                "prompt": prompt,
                "answer": answer,
                "explanation": explanation,
                "hint": hint,
            }
        )
    return checks


def _retell_payload(card: dict[str, Any]) -> dict[str, Any]:
    title = _text(card.get("title"), 120)
    points = [
        _text(item, 160)
        for item in (card.get("key_points") or [])[:4]
        if _text(item)
    ]
    lines: list[str] = []
    for index, step in enumerate((card.get("teaching_steps") or [])[:5], 1):
        if isinstance(step, dict):
            head = _text(step.get("step"), 80)
            detail = _text(step.get("detail"), 220)
            if head and detail:
                lines.append(f"{index}. {head}：{detail}")
            elif head or detail:
                lines.append(f"{index}. {head or detail}")
        else:
            value = _text(step, 220)
            if value:
                lines.append(f"{index}. {value}")
    reference = "\n".join(lines) if lines else "\n".join(f"· {p}" for p in points)
    return {
        "prompt": f"合上讲一遍：{title}的关键步骤和易错点是什么？",
        "reference": reference[:1200],
        "points": points,
    }


def build_lesson_checks(card: dict[str, Any]) -> dict[str, Any]:
    return {
        "card_id": _text(card.get("id"), 80),
        "title": _text(card.get("title"), 160),
        "subject": _text(card.get("subject"), 40),
        "grade": _text(card.get("grade"), 40),
        "review": _text(card.get("review"), 20) or "seed",
        "checks": _example_checks(card),
        "retell": _retell_payload(card),
    }


def lesson_checks_payload(
    turn_id: str, *, home: str | Path | None = None
) -> dict[str, Any]:
    tid = str(turn_id or "").strip()
    if not _TURN_RE.fullmatch(tid):
        return {"ok": False, "error": "invalid lesson id", "checks": [], "retell": None}
    card, cid = resolve_lesson_card(tid, home=home)
    if not card:
        return {
            "ok": False,
            "error": "这节课还没有关联知识卡，暂无课后自检题。",
            "checks": [],
            "retell": None,
        }
    payload = build_lesson_checks(card)
    payload["ok"] = True
    payload["turn_id"] = tid
    payload["card_id"] = payload.get("card_id") or cid
    return payload


def _active_session_id(
    child_id: str, card: dict[str, Any], *, home: str | Path | None = None
) -> str:
    try:
        from deeptutor.services.k12_study import sessions

        current = sessions.get_current_session(child_id, home=home)
        if not current or current.get("status") != "active":
            return ""
        session_subject = _text(current.get("subject"), 40).lower()
        card_subject = _text(card.get("subject"), 40).lower()
        if session_subject and card_subject and session_subject != card_subject:
            return ""
        return _text(current.get("id"), 80)
    except Exception:  # noqa: BLE001 — session linkage is additive
        return ""


def record_self_check(
    turn_id: str,
    payload: dict[str, Any] | None,
    *,
    home: str | Path | None = None,
) -> dict[str, Any]:
    """Record a post-lesson check or retell into K12 evidence + active session."""
    tid = str(turn_id or "").strip()
    if not _TURN_RE.fullmatch(tid):
        return {"ok": False, "error": "invalid lesson id"}
    card, cid = resolve_lesson_card(tid, home=home)
    if not card:
        return {"ok": False, "error": "这节课还没有关联知识卡，无法记录自检。"}
    data = payload if isinstance(payload, dict) else {}
    child_id = _text(data.get("child_id"), 80) or "default"
    session_id = _text(data.get("session_id"), 80) or _active_session_id(
        child_id, card, home=home
    )
    subject = _text(card.get("subject"), 40)
    title = _text(card.get("title"), 160)

    from deeptutor.services.k12_study import evidence, sessions

    kind = _text(data.get("kind") or "check", 20).lower()
    if kind == "retell":
        quality = _text(data.get("quality"), 20).lower()
        if quality not in {"full", "partial", "none"}:
            return {"ok": False, "error": "quality 必须是 full、partial 或 none"}
        text = _text(data.get("text"), 1000)
        if session_id:
            try:
                sessions.log_event(
                    session_id,
                    {
                        "kind": "retell",
                        "node_id": cid,
                        "subject": subject,
                        "payload": {
                            "quality": quality,
                            "text": text[:500],
                            "stage": "lesson",
                        },
                    },
                    home=home,
                )
                node = evidence.get_node(child_id, cid, home=home)
                return {
                    "ok": True,
                    "kind": "retell",
                    "recorded": True,
                    "via": "session_event",
                    "quality": quality,
                    "session_id": session_id,
                    "node": (node or {}).get("node") if isinstance(node, dict) else None,
                }
            except Exception:  # noqa: BLE001 — fall back to direct evidence
                session_id = ""
        result = evidence.record_evidence(
            {
                "child_id": child_id,
                "node_id": cid,
                "subject": subject,
                "title": title,
                "evidence_type": "explanation",
                "result": (
                    "passed"
                    if quality == "full"
                    else ("partial" if quality == "partial" else "incorrect")
                ),
                "retell_passed": quality == "full",
                "hints_level": 0,
                "independence": "independent",
                "source": "micro_lesson_retell",
                "source_id": f"{tid}:retell",
                "session_id": session_id,
                "metadata": {
                    "lesson_title": title,
                    "quality": quality,
                    "text": text[:500],
                },
            },
            home=home,
        )
        return {
            "ok": True,
            "kind": "retell",
            "recorded": True,
            "via": "evidence",
            "quality": quality,
            "session_id": session_id,
            **result,
        }

    check_id = _text(data.get("check_id"), 80)
    checks = _example_checks(card)
    check = next((item for item in checks if item["id"] == check_id), None)
    if check is None:
        return {"ok": False, "error": "自检题不存在，请刷新课后自检。"}
    correct = data.get("correct")
    if not isinstance(correct, bool):
        return {"ok": False, "error": "correct 必须是 true 或 false"}
    try:
        hints_level = max(0, min(5, int(data.get("hints_level") or 0)))
    except (TypeError, ValueError):
        hints_level = 0
    result = evidence.record_evidence(
        {
            "child_id": child_id,
            "node_id": cid,
            "subject": subject,
            "title": title,
            "evidence_type": "retrieval",
            "result": "correct" if correct else "incorrect",
            "hints_level": hints_level,
            "independence": "independent" if hints_level == 0 else "light_support",
            # 这是学生对照答案后的自评，不是系统判分：只留作学习接触记录。
            "self_reported": True,
            "source": "micro_lesson_self_check",
            "source_id": f"{tid}:{check_id}",
            "session_id": session_id,
            "metadata": {
                "lesson_title": title,
                "check_id": check_id,
                "question": check["prompt"][:200],
                "self_report": True,
            },
        },
        home=home,
    )
    session_logged = False
    if session_id:
        try:
            sessions.log_event(
                session_id,
                {
                    "kind": "answer",
                    "node_id": cid,
                    "subject": subject,
                    "payload": {
                        "correct": correct,
                        "hints_level": hints_level,
                        "qType": "micro_lesson_self_check",
                        "question": check["prompt"][:200],
                        "item_id": check_id,
                        "self_reported": True,
                    },
                },
                home=home,
            )
            session_logged = True
        except Exception:  # noqa: BLE001 — session event is additive
            session_logged = False
    return {
        "ok": True,
        "kind": "check",
        "recorded": True,
        "via": "evidence",
        "check_id": check_id,
        "correct": correct,
        "hints_level": hints_level,
        "self_reported": True,
        "session_logged": session_logged,
        "session_id": session_id,
        **result,
    }


def load_lesson_meta(
    turn_id: str, *, home: str | Path | None = None
) -> dict[str, Any]:
    """Best-effort read of a lesson's meta.json (local generated / builtin)."""
    tid = str(turn_id or "").strip()
    if not _TURN_RE.fullmatch(tid):
        return {}
    candidates: list[Path] = []
    if tid.startswith(_BUILTIN_PREFIX):
        cid = tid[len(_BUILTIN_PREFIX):]
        try:
            from deeptutor.services.knowledge_cards.store import (
                lessons_root,
                load_manifest,
            )

            entry = load_manifest().get("lessons", {}).get(cid, {})
            if isinstance(entry, dict) and entry.get("path"):
                candidates.append(
                    lessons_root()
                    / str(entry.get("path", "")).replace("lesson.html", "meta.json")
                )
        except Exception:  # noqa: BLE001 — builtin lookup is additive
            pass
    candidates.append(
        get_runtime_home(home)
        / "data"
        / "user"
        / "workspace"
        / "chat"
        / "video_lesson"
        / tid
        / "artifacts"
        / "meta.json"
    )
    for path in candidates:
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict):
            return loaded
    return {}


def record_checkpoint_answer(
    turn_id: str,
    payload: dict[str, Any] | None,
    *,
    home: str | Path | None = None,
) -> dict[str, Any]:
    """Grade a per-scene checkpoint answer against meta.json and record evidence.

    The answer key stays server-side (meta.json); the client only submits
    ``scene_index`` + selected option index. Multiple-choice checkpoints are
    auto-graded and stored as self-reported retrieval activity so a video quiz
    never inflates mastery on its own.
    """
    tid = str(turn_id or "").strip()
    if not _TURN_RE.fullmatch(tid):
        return {"ok": False, "error": "invalid lesson id"}
    data = payload if isinstance(payload, dict) else {}
    try:
        scene_index = int(data.get("scene_index"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "scene_index 必须是整数"}
    if isinstance(data.get("scene_index"), bool):
        return {"ok": False, "error": "scene_index 必须是整数"}
    meta = load_lesson_meta(tid, home=home)
    raw_checkpoints = meta.get("checkpoints") if isinstance(meta, dict) else []
    checkpoint = None
    if isinstance(raw_checkpoints, list):
        for item in raw_checkpoints:
            if not isinstance(item, dict):
                continue
            try:
                item_index = int(item.get("scene_index"))
            except (TypeError, ValueError):
                continue
            if item_index == scene_index:
                checkpoint = item
                break
    if checkpoint is None:
        return {"ok": False, "error": "这道随堂小测不存在，请刷新课件。"}
    options = [
        str(opt).strip()
        for opt in (checkpoint.get("options") or [])
        if str(opt).strip()
    ]
    try:
        answer_index = int(checkpoint.get("answer"))
    except (TypeError, ValueError):
        answer_index = -1
    if len(options) < 2 or not (0 <= answer_index < len(options)):
        return {"ok": False, "error": "题目答案数据损坏，暂时无法判分。"}
    selected_raw = data.get("selected")
    if isinstance(selected_raw, bool):
        return {"ok": False, "error": "selected 必须是选项下标"}
    try:
        selected = int(selected_raw)
    except (TypeError, ValueError):
        return {"ok": False, "error": "selected 必须是选项下标"}
    if not (0 <= selected < len(options)):
        return {"ok": False, "error": "selected 超出选项范围"}
    correct = selected == answer_index
    hint_used = bool(data.get("hint_used") or data.get("hint") or data.get("retry"))
    question = _text(checkpoint.get("question"), 200)
    explain = _text(checkpoint.get("explain"), 300)
    child_id = _text(data.get("child_id"), 80) or "default"

    card, cid = resolve_lesson_card(tid, home=home)
    recorded = False
    session_logged = False
    session_id = ""
    record: dict[str, Any] = {}
    if card:
        from deeptutor.services.k12_study import evidence, sessions

        session_id = _text(data.get("session_id"), 80) or _active_session_id(
            child_id, card, home=home
        )
        subject = _text(card.get("subject"), 40)
        title = _text(card.get("title"), 160)
        result = evidence.record_evidence(
            {
                "child_id": child_id,
                "node_id": cid,
                "subject": subject,
                "title": title,
                "evidence_type": "retrieval",
                "result": "correct" if correct else "incorrect",
                "hints_level": 1 if hint_used else 0,
                "independence": "light_support" if hint_used else "independent",
                # 视频内小测按元数据自动判分，但仍是课堂接触活动，不单独抬掌握度。
                "self_reported": True,
                "source": "micro_lesson_checkpoint",
                "source_id": f"{tid}:checkpoint:{scene_index}",
                "session_id": session_id,
                "metadata": {
                    "lesson_title": title,
                    "scene_index": scene_index,
                    "question": question,
                    "selected": selected,
                    "correct": correct,
                },
            },
            home=home,
        )
        recorded = True
        record = result.get("record", result) if isinstance(result, dict) else {}
        if session_id:
            try:
                sessions.log_event(
                    session_id,
                    {
                        "kind": "answer",
                        "node_id": cid,
                        "subject": subject,
                        "payload": {
                            "correct": correct,
                            "hints_level": 1 if hint_used else 0,
                            "qType": "micro_lesson_checkpoint",
                            "question": question,
                            "item_id": f"checkpoint:{scene_index}",
                            "self_reported": True,
                        },
                    },
                    home=home,
                )
                session_logged = True
            except Exception:  # noqa: BLE001 — session linkage is additive
                session_logged = False
    from deeptutor.services.lesson_adaptation import next_step, reviewed_prior
    band = str(data.get("grade_band") or "")
    if not band and home is None:
        try:
            from deeptutor.services.profiles import grade_band_for
            band = grade_band_for(child_id)
        except Exception:
            pass
    return {
        "ok": True,
        "guidance": next_step(correct, hint_used, band),
        "prior": reviewed_prior(cid, home) if not correct and recorded else "",
        "scene_index": scene_index,
        "selected": selected,
        "answer": answer_index,
        "correct": correct,
        "hint_used": hint_used,
        "question": question,
        "explain": explain,
        "recorded": recorded,
        "via": "evidence" if recorded else "none",
        "session_logged": session_logged,
        "session_id": session_id,
        "record": record,
    }


__all__ = [
    "build_lesson_checks",
    "lesson_checks_payload",
    "load_lesson_meta",
    "record_checkpoint_answer",
    "record_self_check",
    "resolve_lesson_card",
]
