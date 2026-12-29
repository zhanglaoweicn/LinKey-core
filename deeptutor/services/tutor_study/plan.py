"""Study plans built from weak spots + the K12 mastery evidence ledger.

A plan is an ordered list of objectives.  Progress is never tracked by a stage
counter: an objective is considered mastered when the child's K12 evidence
ledger reaches L3 (or the objective was explicitly marked/skipped), so mastered
objectives are skipped automatically on the next lookup.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any

from deeptutor.services.tutor_study import store
from deeptutor.services.tutor_study.store import resolve_child

logger = logging.getLogger(__name__)

#: K12 evidence ledger mastery level that counts as independently mastered.
MASTERED_LEVEL = 3


def _mastery_map(child_id: str, home: str | Any | None = None) -> dict[str, dict[str, Any]]:
    try:
        from deeptutor.services.k12_study.evidence import list_mastery

        payload = list_mastery(child_id, home=str(home) if home else None)
    except Exception:  # noqa: BLE001 — missing ledger is simply "nothing mastered"
        return {}
    return {str(node.get("node_id") or ""): node for node in payload.get("nodes") or []}


def is_node_mastered(child_id: str, node_id: str, home: str | Any | None = None) -> bool:
    if not str(node_id or "").strip():
        return False
    try:
        from deeptutor.services.k12_study.evidence import get_node

        detail = get_node(child_id, str(node_id), home=str(home) if home else None)
        node = (detail or {}).get("node") or {}
        return int(node.get("mastery_level") or 0) >= MASTERED_LEVEL
    except Exception:  # noqa: BLE001
        return False


def weak_knowledge_points(
    child_id: str,
    *,
    subject: str = "",
    limit: int = 12,
    home: str | Any | None = None,
) -> list[dict[str, Any]]:
    """Aggregate weak KPs from active mistakes and low-mastery K12 nodes."""
    child = resolve_child(child_id)
    counts: Counter[str] = Counter()
    subjects: dict[str, str] = {}
    tags: dict[str, Counter[str]] = {}
    titles: dict[str, str] = {}
    try:
        from deeptutor.services.mistakes.models import MistakeStatus
        from deeptutor.services.mistakes.store import MistakeStore

        for mistake in MistakeStore().list(child_id=child, status=MistakeStatus.ACTIVE.value):
            if subject and str(mistake.subject or "") != subject:
                continue
            card = str(mistake.card_id or "").strip()
            points = [str(p).strip() for p in mistake.knowledge_points if str(p).strip()]
            if card:
                # Prefer the aligned knowledge card as the single objective; its
                # human-readable title is resolved below so plans never show a
                # raw card id as the objective name.
                points = [card]
            if not points and str(mistake.structure_title or "").strip():
                points.append(str(mistake.structure_title).strip())
            for point in dict.fromkeys(points):
                counts[point] += 1
                subjects.setdefault(point, str(mistake.subject or ""))
                tags.setdefault(point, Counter()).update(str(t) for t in mistake.error_tags or [])
                if point == card and point not in titles:
                    try:
                        from deeptutor.services.knowledge_cards.store import get_card

                        info = get_card(card) or {}
                        title = str(info.get("title") or info.get("name") or "").strip()
                        if title:
                            titles[point] = title
                    except Exception:  # noqa: BLE001
                        pass
    except Exception:  # noqa: BLE001
        logger.debug("weak point aggregation from mistakes failed", exc_info=True)

    mastery = _mastery_map(child, home=home)
    rows: list[dict[str, Any]] = []
    for node_id, node in mastery.items():
        if subject and str(node.get("subject") or "") != subject:
            continue
        level = int(node.get("mastery_level") or 0)
        if level >= MASTERED_LEVEL or level <= 0:
            continue
        title = str(node.get("title") or node_id)
        rows.append(
            {
                "kp_id": node_id,
                "title": title,
                "subject": str(node.get("subject") or ""),
                "mistake_count": int(counts.get(node_id, 0) or counts.get(title, 0)),
                "mastery_level": level,
                "error_tags": [tag for tag, _ in tags.get(node_id, Counter()).most_common(3)],
            }
        )
    # Merge mistake-only knowledge points (not in the K12 ledger yet).
    seen = {row["kp_id"] for row in rows} | {row["title"] for row in rows}
    for point, count in counts.most_common():
        if point in seen:
            continue
        level = int((mastery.get(point) or {}).get("mastery_level") or 0)
        if level >= MASTERED_LEVEL:
            continue
        rows.append(
            {
                "kp_id": point,
                "title": titles.get(point) or point,
                "subject": subjects.get(point, ""),
                "mistake_count": count,
                "mastery_level": level,
                "error_tags": [tag for tag, _ in tags.get(point, Counter()).most_common(3)],
            }
        )
    rows.sort(
        key=lambda row: (
            -int(row["mistake_count"]),
            int(row.get("mastery_level") or 0),
        )
    )
    return rows[: max(1, min(int(limit or 12), 50))]


def generate_plan(
    child_id: str,
    *,
    goal: str = "",
    subject: str = "",
    title: str = "",
    max_objectives: int = 8,
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Create a deterministic plan from the child's current weak knowledge points."""
    child = resolve_child(child_id)
    weaknesses = weak_knowledge_points(child, subject=subject, limit=max_objectives, home=home)
    plan_title = str(title or "").strip() or (
        f"{subject or '综合'}学习计划" if not str(goal or "").strip() else str(goal).strip()[:80]
    )
    plan = store.create_plan(
        child,
        title=plan_title,
        goal=str(goal or ""),
        subject=str(subject or ""),
        home=home,
    )
    if weaknesses:
        for item in weaknesses[:max_objectives]:
            store.add_objective(
                plan["id"],
                child,
                title=str(item["title"]),
                subject=str(item.get("subject") or subject or ""),
                knowledge_type="concept",
                node_id=str(item.get("kp_id") or ""),
                module_title="薄弱点优先",
                source="weak_point",
                home=home,
            )
    else:
        # No weak data yet: seed one concrete objective from the goal/subject so
        # the plan is actionable immediately and can be edited later.
        seed = str(goal or subject or "基础巩固").strip()
        store.add_objective(
            plan["id"],
            child,
            title=seed,
            subject=str(subject or ""),
            knowledge_type="concept",
            module_title="起点",
            source="goal",
            home=home,
        )
    return get_plan(child, plan["id"], home=home) or plan


def get_plan(
    child_id: str,
    plan_id: str,
    *,
    home: str | Any | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    plan = store.get_plan(child, plan_id, home=home)
    if plan is None:
        return None
    mastery = _mastery_map(child, home=home)
    objectives: list[dict[str, Any]] = []
    for objective in plan.get("objectives") or []:
        item = dict(objective)
        node = mastery.get(str(item.get("node_id") or ""))
        level = int((node or {}).get("mastery_level") or 0)
        item["mastery_level"] = level
        if (
            item.get("status") not in {"skipped", "mastered"}
            and item.get("node_id")
            and level >= MASTERED_LEVEL
        ):
            # Evidence ledger says mastered → reflect it without a separate counter.
            updated = store.update_objective(
                child, item["id"], status="mastered", home=home
            )
            if updated:
                item = {**item, **updated, "mastery_level": level}
        objectives.append(item)
    plan["objectives"] = objectives
    plan["summary"] = _summarize(plan)
    return plan


def _summarize(plan: dict[str, Any]) -> dict[str, Any]:
    objectives = plan.get("objectives") or []
    pending = [o for o in objectives if o.get("status") in {"pending", "learning"}]
    mastered = [o for o in objectives if o.get("status") == "mastered"]
    skipped = [o for o in objectives if o.get("status") == "skipped"]
    next_obj = pending[0] if pending else None
    return {
        "total": len(objectives),
        "mastered": len(mastered),
        "skipped": len(skipped),
        "remaining": len(pending),
        "next_objective": next_obj,
        "completed": bool(objectives) and not pending,
    }


def next_objective(
    child_id: str,
    *,
    plan_id: str = "",
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Return the next non-mastered objective (skipping mastered/skipped ones)."""
    child = resolve_child(child_id)
    if plan_id:
        plan = get_plan(child, plan_id, home=home)
        if plan is None:
            raise ValueError("plan not found")
    else:
        plans = store.list_plans(child, status="active", home=home)
        plan = get_plan(child, str(plans[0]["id"]), home=home) if plans else None
    if plan is None:
        return {
            "plan": None,
            "next": None,
            "remaining": 0,
            "mastered": 0,
            "skipped": 0,
            "message": "还没有学习计划",
        }
    summary = _summarize(plan)
    return {
        "plan": {
            "id": plan["id"],
            "title": plan.get("title"),
            "goal": plan.get("goal"),
            "subject": plan.get("subject"),
        },
        "next": summary["next_objective"],
        "remaining": summary["remaining"],
        "mastered": summary["mastered"],
        "skipped": summary["skipped"],
        "completed": summary["completed"],
        "message": "" if summary["next_objective"] else (
            "计划里的目标都已掌握，可以新建计划或做到期复习" if plan.get("objectives") else "计划还没有目标"
        ),
    }


def sync_objective_after_practice(
    child_id: str,
    node_id: str,
    *,
    correct: bool,
    home: str | Any | None = None,
) -> None:
    """Reflect one practice result on matching plan objectives."""
    child = resolve_child(child_id)
    if not str(node_id or "").strip():
        return
    for plan_summary in store.list_plans(child, status="active", home=home):
        plan = store.get_plan(child, str(plan_summary["id"]), home=home)
        if not plan:
            continue
        for objective in plan.get("objectives") or []:
            if str(objective.get("node_id") or "") != str(node_id):
                continue
            if objective.get("status") in {"mastered", "skipped"}:
                continue
            mastered = is_node_mastered(child, node_id, home=home)
            target = "mastered" if mastered else ("learning" if correct else "pending")
            if target != objective.get("status"):
                store.update_objective(child, objective["id"], status=target, home=home)


def mark_objective(
    child_id: str,
    objective_id: str,
    status: str,
    *,
    home: str | Any | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    updated = store.update_objective(child, objective_id, status=status, home=home)
    if updated is None:
        raise ValueError("objective not found")
    return updated


__all__ = [
    "MASTERED_LEVEL",
    "generate_plan",
    "get_plan",
    "is_node_mastered",
    "mark_objective",
    "next_objective",
    "sync_objective_after_practice",
    "weak_knowledge_points",
]
