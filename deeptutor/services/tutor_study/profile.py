"""Unified student profile and Today agenda for the LinkTutor shell.

One read model over: mistake ledger, practice bank, K12 mastery evidence and
the active study plan.  Used by ``/tutor`` (Today), the parent report and the
deterministic learner-profile prompt injected into solving.
"""

from __future__ import annotations

import time
from collections import Counter
from typing import Any

from deeptutor.services.tutor_study import plan as plan_service
from deeptutor.services.tutor_study import practice, store
from deeptutor.services.tutor_study.store import resolve_child

_ERROR_TAG_CN = {
    "concept_confusion": "概念混淆",
    "calculation": "计算失误",
    "misread": "审题失误",
    "modeling_failure": "建模失败",
    "reasoning_break": "推理断裂",
    "prerequisite_gap": "前置知识断层",
    "expression_gap": "表达不清",
    "memory_decay": "记忆不牢",
    "transfer_difficulty": "迁移困难",
    "hint_dependency": "提示依赖",
}


def _mistake_snapshot(child_id: str, now: float) -> dict[str, Any]:
    try:
        from deeptutor.services.mistakes.models import MistakeStatus
        from deeptutor.services.mistakes.store import MistakeStore

        mistakes = MistakeStore().list(child_id=child_id)
    except Exception:  # noqa: BLE001 — profile must work even with no ledger
        return {
            "active": 0,
            "due": 0,
            "resolved": 0,
            "total": 0,
            "tags": [],
            "weak_points": [],
            "recent": [],
        }
    active = [m for m in mistakes if m.status == MistakeStatus.ACTIVE]
    resolved = [m for m in mistakes if m.status == MistakeStatus.RESOLVED]
    due = [
        m
        for m in active
        if m.repetition is None or float(m.repetition.next_review_at or 0) <= now
    ]
    tag_counts = Counter(tag for m in active for tag in (m.error_tags or []))
    kp_counts = Counter(
        point
        for m in active
        for point in ([m.card_id] if m.card_id else []) + list(m.knowledge_points or [])
        if str(point).strip()
    )
    due_sorted = sorted(
        due,
        key=lambda m: (
            float(m.mastery_probability if m.mastery_probability is not None else 0.35),
            -float(m.updated_at or 0),
        ),
    )
    return {
        "active": len(active),
        "due": len(due),
        "resolved": len(resolved),
        "total": len(mistakes),
        "tags": [
            {"tag": tag, "label": _ERROR_TAG_CN.get(tag, tag), "count": count}
            for tag, count in tag_counts.most_common(6)
        ],
        "weak_points": [
            {"kp": point, "count": count} for point, count in kp_counts.most_common(8)
        ],
        "recent": [
            {
                "id": m.id,
                "question": str(m.question_text or "")[:120],
                "subject": str(m.subject or ""),
                "error_tags": list(m.error_tags or []),
                "mastery_probability": m.mastery_probability,
            }
            for m in sorted(active, key=lambda item: item.updated_at or 0, reverse=True)[:5]
        ],
        "due_items": [
            {
                "id": m.id,
                "question": str(m.question_text or "")[:160],
                "question_latex": str(m.question_latex or ""),
                "subject": str(m.subject or ""),
                "error_tags": list(m.error_tags or []),
                "mastery_probability": m.mastery_probability,
                "next_review_at": (
                    float(m.repetition.next_review_at) if m.repetition is not None else None
                ),
            }
            for m in due_sorted[:10]
        ],
    }


def build_profile(
    child_id: str = "",
    *,
    home: str | Any | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    moment = time.time() if now is None else now
    profile_meta: dict[str, Any] = {}
    try:
        from deeptutor.services import profiles

        profile_meta = profiles.get(child) or {}
    except Exception:  # noqa: BLE001
        profile_meta = {}
    mistakes = _mistake_snapshot(child, moment)
    bank_stats = store.bank_stats(child, now=moment, home=home)
    bank_overview = practice.practice_overview(child, home=home)
    try:
        from deeptutor.services.k12_study.evidence import list_mastery

        mastery = list_mastery(child, home=str(home) if home else None)
    except Exception:  # noqa: BLE001
        mastery = {"nodes": [], "counts": {"total": 0, "verified": 0, "pending": 0, "levels": {}}}
    weak_nodes = sorted(
        [
            node
            for node in mastery.get("nodes") or []
            if 0 < int(node.get("mastery_level") or 0) < plan_service.MASTERED_LEVEL
        ],
        key=lambda node: (int(node.get("mastery_level") or 0), -float(node.get("updated_at") or 0)),
    )[:6]
    try:
        next_step = plan_service.next_objective(child, home=home)
    except Exception:  # noqa: BLE001
        next_step = {"plan": None, "next": None, "remaining": 0, "mastered": 0, "skipped": 0}
    weak_points = plan_service.weak_knowledge_points(child, limit=8, home=home)
    return {
        "child_id": child,
        "name": str(profile_meta.get("name") or ""),
        "grade_band": str(profile_meta.get("grade_band") or ""),
        "textbook_edition": str(profile_meta.get("textbook_edition") or ""),
        "generated_at": moment,
        "mistakes": mistakes,
        "bank": bank_stats,
        "practice": {
            "due_count": bank_overview["due_count"],
            "subjects": bank_overview["subjects"],
        },
        "mastery": {
            "counts": mastery.get("counts") or {},
            "weak_nodes": [
                {
                    "node_id": node.get("node_id"),
                    "title": node.get("title"),
                    "subject": node.get("subject"),
                    "mastery_level": node.get("mastery_level"),
                    "next_review_at": node.get("next_review_at"),
                }
                for node in weak_nodes
            ],
        },
        "plan": next_step,
        "weak_knowledge_points": weak_points,
    }


def today(
    child_id: str = "",
    *,
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Compact agenda for the student Today page."""
    profile = build_profile(child_id, home=home)
    child = profile["child_id"]
    queue = practice.practice_queue(child, limit=8, home=home)
    try:
        from deeptutor.services.mistakes.models import MistakeStatus
        from deeptutor.services.mistakes.store import MistakeStore

        active_count = sum(
            1
            for m in MistakeStore().list(child_id=child)
            if m.status == MistakeStatus.ACTIVE
        )
    except Exception:  # noqa: BLE001
        active_count = profile["mistakes"]["active"]
    return {
        "ok": True,
        "profile": profile,
        "due_mistakes": profile["mistakes"]["due"],
        "due_mistakes_preview": profile["mistakes"].get("due_items", []),
        "due_practice": bank_overview_due(profile, queue),
        "practice_preview": queue["queue"],
        "next_objective": profile["plan"].get("next"),
        "plan": profile["plan"].get("plan"),
        "active_mistakes": active_count,
        "actions": _actions(profile, queue),
    }


def bank_overview_due(profile: dict[str, Any], queue: dict[str, Any]) -> int:
    return int(queue.get("due_count") or profile.get("bank", {}).get("due") or 0)


def _actions(profile: dict[str, Any], queue: dict[str, Any]) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    if profile["mistakes"]["due"]:
        actions.append(
            {
                "kind": "mistakes",
                "title": f"复习 {profile['mistakes']['due']} 道到期错题",
                "href": "/tutor/training",
                "priority": 1,
            }
        )
    if queue.get("due_count"):
        actions.append(
            {
                "kind": "practice",
                "title": f"完成 {queue['due_count']} 道到期练习",
                "href": "/tutor/practice",
                "priority": 2,
            }
        )
    objective = profile.get("plan", {}).get("next")
    if objective:
        actions.append(
            {
                "kind": "plan",
                "title": f"学习计划：{objective.get('title')}",
                "href": "/tutor/plan",
                "priority": 3,
            }
        )
    if not actions:
        actions.append(
            {
                "kind": "capture",
                "title": "拍一页题开始今天的学习",
                "href": "/tutor/capture",
                "priority": 4,
            }
        )
    return actions


def profile_prompt(child_id: str = "", *, home: str | Any | None = None) -> str:
    """Deterministic learner-profile digest for solving prompts (best effort)."""
    try:
        profile = build_profile(child_id, home=home)
    except Exception:  # noqa: BLE001
        return ""
    lines: list[str] = []
    mistakes = profile.get("mistakes") or {}
    if mistakes.get("active"):
        lines.append(f"- 错题本还有 {mistakes['active']} 道待订正（到期 {mistakes.get('due', 0)} 道）。")
    if mistakes.get("tags"):
        lines.append(
            "- 主要错因："
            + "、".join(f"{row['label']}{row['count']}次" for row in mistakes["tags"][:3])
            + "。"
        )
    weak = profile.get("weak_knowledge_points") or []
    if weak:
        lines.append(
            "- 薄弱知识点："
            + "、".join(str(row.get("title") or row.get("kp_id")) for row in weak[:3])
            + "。"
        )
    bank = profile.get("bank") or {}
    if bank.get("total"):
        lines.append(
            f"- 练习题库共 {bank['total']} 题，已掌握 {bank.get('mastered', 0)} 题，待复习 {bank.get('due', 0)} 题。"
        )
    objective = (profile.get("plan") or {}).get("next")
    if objective:
        lines.append(f"- 当前学习计划下一步：{objective.get('title')}。")
    if not lines:
        return ""
    return "【这个孩子的学习档案（讲题时自然用上，不要一次全部罗列）】\n" + "\n".join(lines)


__all__ = ["build_profile", "profile_prompt", "today"]
