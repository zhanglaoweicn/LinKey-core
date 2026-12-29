"""Mistake-notebook advanced loop: tag → diagnose → train → variants → record → paper.

The notebook already stores mistakes, schedules reviews, generates variants and
plans worksheets. This module connects those islands into an explicit,
deterministic next-action pipeline so a mistake can become a score-improvement
clue instead of a one-off transcript capture:

    tag → diagnose → think_train (Socratic / retell) → variants
        → targeted_record (variant/related mistake) → self-test paper

No LLM call is required for the overview or prompts; optional model calls stay
in the existing grading/variant services.
"""

from __future__ import annotations

import time
from collections import Counter
from typing import Any

from .models import Mistake, MistakeStatus
from .store import MistakeStore

STAGE_ORDER = (
    "confirm_verdict",
    "tag",
    "diagnose",
    "variants",
    "think_train",
    "review",
    "self_test",
    "done",
)

_ERROR_THINKING = {
    "modeling_failure": "先画出/写出题目中的物理过程或数量关系，再从图中找条件；你能把已知量和所求量分别标在图上吗？",
    "reasoning_break": "请把这一步到下一步的依据说出来：下一步是由哪个条件触发的？如果缺少这个条件，还能继续吗？",
    "prerequisite_gap": "这题依赖哪个前置概念/公式？先用一句话回忆它，再回到本题。",
    "concept_confusion": "这两个容易混淆的概念，区别在条件、对象还是结论？请各举一个例子。",
    "misread": "请重新圈出题目中的限制词（如“至少”“不超过”“不计”），这些词改变了什么？",
    "calculation": "不看最终答案，单独检查等式/单位/符号：你会用哪种方法快速复核？",
}


def _status_value(mistake: Mistake) -> str:
    return str(getattr(mistake.status, "value", mistake.status) or "")


def loop_stage(mistake: Mistake, now: float | None = None) -> str:
    """Deterministic next action for one mistake."""
    now = now if now is not None else time.time()
    if _status_value(mistake) != MistakeStatus.ACTIVE.value:
        return "done"
    if getattr(mistake, "needs_review", False):
        return "confirm_verdict"
    if not mistake.error_tags:
        return "tag"
    if not str(getattr(mistake, "mistake_analysis", "") or "").strip():
        return "diagnose"
    if not mistake.variants:
        return "variants"
    if int(getattr(mistake, "independent_streak", 0) or 0) < 2 or not bool(getattr(mistake, "retell_passed", False)):
        return "think_train"
    if mistake.is_due(now):
        return "review"
    return "self_test"


def _stage_reason(mistake: Mistake, stage: str, now: float) -> str:
    if stage == "confirm_verdict":
        return "判分存在分歧，先由家长/老师确认答案。"
    if stage == "tag":
        return "还没有错因标签；先判断是概念、建模、推理还是计算问题。"
    if stage == "diagnose":
        return "缺少错因说明；先补一句“我错在哪”。"
    if stage == "variants":
        return "还没有举一反三的变式题，生成同陷阱变式。"
    if stage == "think_train":
        if int(getattr(mistake, "independent_streak", 0) or 0) < 2:
            return "需要两次独立答对（不能看提示/解析）。"
        return "独立答对已达标；合上讲一遍通过后再算订正。"
    if stage == "review":
        return "已到复习时间，先独立重做。"
    if stage == "self_test":
        return "已具备自测条件，可进入专项/自主组卷。"
    return "已订正/归档，不需要继续追。"


def _hint_lines(mistake: Mistake) -> list[str]:
    card_id = str(getattr(mistake, "card_id", "") or "")
    if not card_id:
        return []
    try:
        from deeptutor.services.knowledge_cards.store import get_card

        card = get_card(card_id) or {}
        hints = card.get("hints_ladder") or []
        rows: list[str] = []
        for item in hints[:3]:
            if isinstance(item, dict):
                text = str(item.get("hint") or item.get("text") or item.get("prompt") or "").strip()
            else:
                text = str(item or "").strip()
            if text:
                rows.append(text[:140])
        return rows
    except Exception:  # noqa: BLE001
        return []


def _card_probe_prompts(mistake: Mistake) -> list[dict[str, str]]:
    """Card v3 probe_deeper questions (no answers / response levels leaked)."""
    card_id = str(getattr(mistake, "card_id", "") or "")
    if not card_id:
        return []
    try:
        from deeptutor.services.knowledge_cards.store import get_card

        card = get_card(card_id) or {}
        diagnostic = card.get("diagnostic")
        if not isinstance(diagnostic, dict):
            return []
        rows: list[dict[str, str]] = []
        for index, item in enumerate((diagnostic.get("probe_deeper") or [])[:2], start=1):
            text = str(item or "").strip()
            if not text:
                continue
            rows.append({
                "id": f"card_probe:{index}",
                "label": "本考点追问",
                "prompt": text[:200],
                "focus": "card_probe",
            })
        return rows
    except Exception:  # noqa: BLE001 — missing card must not block the loop
        return []


def thinking_prompts(mistake: Mistake) -> list[dict[str, str]]:
    """Socratic follow-up prompts without leaking the final answer."""
    from deeptutor.services.answer_verification import suggest_followups

    followups = suggest_followups(
        mistake.question_text,
        str(getattr(mistake, "mistake_analysis", "") or ""),
        subject=str(getattr(mistake, "subject", "") or ""),
        limit=5,
    )
    prompts = list(followups)
    for probe in _card_probe_prompts(mistake):
        if len(prompts) >= 6:
            break
        if all(item.get("prompt") != probe["prompt"] for item in prompts):
            prompts.append(probe)
    for tag in mistake.error_tags or []:
        template = _ERROR_THINKING.get(str(tag))
        if template and len(prompts) < 6:
            prompts.append({
                "id": f"tag:{tag}",
                "label": "针对错因",
                "prompt": template,
                "focus": str(tag),
            })
    hints = _hint_lines(mistake)
    if hints and len(prompts) < 6:
        prompts.append({
            "id": "hint_ladder",
            "label": "只给一级提示",
            "prompt": f"先只看这一级提示再自己走一步：{hints[0]}",
            "focus": "hint",
        })
    return prompts[:6]


def coach_view(mistake: Mistake, *, now: float | None = None) -> dict[str, Any]:
    now = now if now is not None else time.time()
    stage = loop_stage(mistake, now)
    return {
        "mistake_id": mistake.id,
        "title": (mistake.question_text or "")[:60],
        "next_action": stage,
        "why": _stage_reason(mistake, stage, now),
        "pipeline": {
            "tagged": bool(mistake.error_tags),
            "has_diagnosis": bool(str(getattr(mistake, "mistake_analysis", "") or "").strip()),
            "variants_ready": len(mistake.variants or []),
            "thinking_streak": int(getattr(mistake, "independent_streak", 0) or 0),
            "retell_passed": bool(getattr(mistake, "retell_passed", False)),
            "due": mistake.is_due(now),
            "parent_mistake_id": str(getattr(mistake, "parent_mistake_id", "") or ""),
        },
        "thinking_prompts": thinking_prompts(mistake),
        "hints": _hint_lines(mistake),
        "error_tags": list(mistake.error_tags or []),
        "card_id": str(getattr(mistake, "card_id", "") or ""),
    }


def loop_overview(store: MistakeStore, child_id: str = "default", *, now: float | None = None) -> dict[str, Any]:
    now = now if now is not None else time.time()
    items = [m for m in store.list(child_id=child_id) if _status_value(m) == MistakeStatus.ACTIVE.value]
    counts: Counter[str] = Counter()
    rows: list[dict[str, Any]] = []
    for mistake in items:
        stage = loop_stage(mistake, now)
        counts[stage] += 1
        rows.append({
            **coach_view(mistake, now=now),
            "mastery_probability": mistake.mastery_probability,
            "updated_at": mistake.updated_at,
        })
    stage_rank = {stage: idx for idx, stage in enumerate(STAGE_ORDER)}
    rows.sort(key=lambda row: (
        stage_rank.get(row["next_action"], 99),
        float(row.get("mastery_probability") if row.get("mastery_probability") is not None else 0.35),
        -float(row.get("updated_at") or 0),
    ))
    return {
        "ok": True,
        "child_id": child_id,
        "active_total": len(items),
        "counts": {stage: counts.get(stage, 0) for stage in STAGE_ORDER},
        "next_up": rows[:12],
    }


def record_notes(store: MistakeStore, mistake_id: str, payload: dict[str, Any]) -> Mistake:
    """Store the learner's own explanation / note (for '调教 AI' context)."""
    mistake = store.get(mistake_id)
    if mistake is None:
        raise KeyError(f"mistake not found: {mistake_id}")
    note = str((payload or {}).get("student_note") or (payload or {}).get("note") or "").strip()
    mistake.student_note = note[:600]
    store.update(mistake)
    return mistake


def targeted_record(
    store: MistakeStore,
    parent_id: str,
    payload: dict[str, Any],
) -> Mistake:
    """Record a variant/related question as a linked mistake (专项补录)."""
    from .manual import ingest_manual_mistake

    parent = store.get(parent_id)
    if parent is None:
        raise KeyError(f"parent mistake not found: {parent_id}")
    p = payload or {}
    question = str(p.get("question_text") or p.get("text") or "").strip()
    if not question:
        raise ValueError("question_text 不能为空")
    tags = [str(t) for t in (p.get("error_tags") or parent.error_tags or []) if str(t).strip()][:2]
    created = ingest_manual_mistake(
        store,
        question_text=question,
        question_latex=str(p.get("question_latex") or ""),
        wrong_answer=str(p.get("wrong_answer") or ""),
        correct_answer=str(p.get("correct_answer") or p.get("answer") or ""),
        options=p.get("options") if isinstance(p.get("options"), dict) else {},
        subject=str(p.get("subject") or parent.subject or "other"),
        grade_band=str(p.get("grade_band") or parent.grade_band or "primary_high"),
        error_tags=tags,
        user_tags=list(dict.fromkeys([
            *[str(t) for t in (p.get("user_tags") or []) if str(t).strip()],
            "专项补录",
        ]))[:12],
        knowledge_points=list(p.get("knowledge_points") or parent.knowledge_points or []),
        note=str(p.get("note") or p.get("student_note") or ""),
        child_id=parent.child_id or "default",
    )
    created.parent_mistake_id = parent.id
    if not created.card_id and parent.card_id:
        created.card_id = parent.card_id
    if not created.mistake_analysis and parent.mistake_analysis:
        created.mistake_analysis = parent.mistake_analysis
    store.update(created)
    return created


def plan_paper(
    store: MistakeStore,
    child_id: str = "default",
    *,
    mode: str = "weak",
    count: int = 12,
    subject: str = "",
    error_tag: str = "",
    knowledge_point: str = "",
    include_variants: bool = False,
) -> dict[str, Any]:
    """Select mistakes/variants for self-assembled paper with filters."""
    from .knowledge_points import canonicalize

    mode = mode if mode in {"weak", "review", "mixed"} else "weak"
    try:
        count = max(1, min(30, int(count or 12)))
    except (TypeError, ValueError):
        count = 12
    now = time.time()
    rows: list[tuple[float, Mistake]] = []
    for m in store.list(child_id=child_id):
        if _status_value(m) != MistakeStatus.ACTIVE.value:
            continue
        if subject and str(m.subject or "") != subject:
            continue
        if error_tag and error_tag not in (m.error_tags or []):
            continue
        if knowledge_point:
            points = canonicalize(m.subject, m.question_text, m.knowledge_points)
            if knowledge_point not in points and str(m.structure_title or "") != knowledge_point:
                continue
        mastery = m.mastery_probability if isinstance(m.mastery_probability, (int, float)) else 0.35
        due = bool(m.repetition and now >= m.repetition.next_review_at)
        age_days = max(0.0, (now - float(m.updated_at or m.created_at or now)) / 86400)
        recency = max(0.0, 1.0 - min(age_days, 14.0) / 14.0)
        error_weight = min(3, len(m.error_tags or [])) / 3
        if mode == "review":
            score = (1.0 if due else 0.0) * 3 + (1 - mastery) + recency * 0.3
        elif mode == "mixed":
            score = (1 - mastery) * 0.7 + recency * 0.3
        else:
            score = (1 - mastery) * 0.65 + (0.35 if due else 0) + recency * 0.15 + error_weight * 0.15
        rows.append((score, m))
    rows.sort(key=lambda item: item[0], reverse=True)

    picked: list[tuple[Mistake, dict[str, Any] | None]] = []
    if mode == "mixed":
        buckets: dict[str, list[Mistake]] = {}
        for _, m in rows:
            key = (m.knowledge_points or [""])[0] or m.structure_title or "待归因"
            buckets.setdefault(key, []).append(m)
        keys = sorted(buckets, key=lambda k: (-len(buckets[k]), k))
        while len(picked) < count and any(buckets.values()):
            for key in keys:
                if buckets[key] and len(picked) < count:
                    picked.append((buckets[key].pop(0), None))
    else:
        picked = [(m, None) for _, m in rows[:count]]

    if include_variants:
        expanded: list[tuple[Mistake, dict[str, Any] | None]] = []
        for mistake, _ in picked:
            expanded.append((mistake, None))
            for idx, variant in enumerate((mistake.variants or [])[:2]):
                if len(expanded) >= count:
                    break
                if isinstance(variant, dict) and str(variant.get("text") or "").strip():
                    expanded.append((mistake, {"variant_index": idx, **variant}))
        picked = expanded[:count]

    paper_items: list[dict[str, Any]] = []
    for mistake, variant in picked:
        if variant is not None:
            paper_items.append({
                "kind": "variant",
                "question_text": str(variant.get("text") or ""),
                "answer": str(variant.get("answer") or ""),
                "mistake_id": mistake.id,
                "variant_index": int(variant.get("variant_index") or 0),
                "subject": mistake.subject,
                "error_tags": list(mistake.error_tags or []),
            })
        else:
            paper_items.append({
                "kind": "mistake",
                "question_text": mistake.question_text,
                "answer": mistake.correct_answer,
                "mistake_id": mistake.id,
                "subject": mistake.subject,
                "error_tags": list(mistake.error_tags or []),
            })
    return {
        "ok": True,
        "mode": mode,
        "count": len(picked),
        "mistake_ids": [m.id for m, _ in picked],
        "mistakes": [m.model_dump(mode="json") for m, _ in picked],
        "items": paper_items,
        "filters": {
            "subject": subject,
            "error_tag": error_tag,
            "knowledge_point": knowledge_point,
            "include_variants": include_variants,
        },
    }


__all__ = [
    "STAGE_ORDER",
    "coach_view",
    "loop_overview",
    "loop_stage",
    "plan_paper",
    "record_notes",
    "targeted_record",
    "thinking_prompts",
]
