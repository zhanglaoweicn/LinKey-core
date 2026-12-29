"""Manual mistake entry (2026-11-25).

The enum had ``MistakeSource.MANUAL`` but no writer, so parents/children could
not add a mistake without a grading or confusion event. This is that writer:
same dedupe / normalization / scheduling contract as the automatic paths, but
the user explicitly asserts "this is a mistake", so it goes straight to ACTIVE
(no pending-confirmation queue).
"""

from __future__ import annotations

import time
from typing import Any

from deeptutor.learning.models import RepetitionState

from .attribution import infer_error_tags
from .models import ErrorTag, Mistake, MistakeSource, MistakeStatus
from .store import MistakeStore

_VALID_TAGS = {tag.value for tag in ErrorTag}


def ingest_manual_mistake(
    store: MistakeStore,
    *,
    question_text: str,
    question_latex: str = "",
    wrong_answer: str = "",
    correct_answer: str = "",
    options: dict[str, str] | None = None,
    subject: str = "other",
    grade_band: str = "primary_high",
    error_tags: list[str] | None = None,
    user_tags: list[str] | None = None,
    knowledge_points: list[str] | None = None,
    note: str = "",
    child_id: str = "default",
) -> Mistake:
    from .grading import _find_duplicate_mistake
    from .latex_guard import normalize_question_pair

    question_text, question_latex = normalize_question_pair(question_text, question_latex)
    question_text = question_text.strip()[:300]
    if not question_text:
        raise ValueError("question_text 不能为空")
    clean_options = {
        str(key).strip().upper()[:1]: str(value).strip()[:120]
        for key, value in (options or {}).items()
        if str(value).strip()
    }

    duplicate = _find_duplicate_mistake(store, question_text, child_id)
    if duplicate is not None:
        changed = False
        if not duplicate.wrong_answer and wrong_answer:
            duplicate.wrong_answer = str(wrong_answer)[:200]
            changed = True
        if not duplicate.correct_answer and correct_answer:
            duplicate.correct_answer = str(correct_answer)[:300]
            changed = True
        if not duplicate.options and clean_options:
            duplicate.options = clean_options
            changed = True
        if not duplicate.mistake_analysis and note:
            duplicate.mistake_analysis = str(note)[:200]
            changed = True
        if error_tags:
            merged = list(dict.fromkeys([*duplicate.error_tags, *[t for t in error_tags if t in _VALID_TAGS]]))
            if merged != duplicate.error_tags:
                duplicate.error_tags = merged[:2]
                changed = True
        if user_tags:
            merged = list(dict.fromkeys([*duplicate.user_tags, *[str(t).strip()[:20] for t in user_tags if str(t).strip()]]))
            if merged != duplicate.user_tags:
                duplicate.user_tags = merged[:12]
                changed = True
        if changed:
            from .review import refresh_mastery

            refresh_mastery(duplicate)
            store.update(duplicate)
        return duplicate

    tags = [str(t).strip() for t in (error_tags or []) if str(t).strip() in _VALID_TAGS]
    if not tags:
        tags = infer_error_tags(question_text, subject, teacher_comment=note)
    tags = tags[:2]

    points = [str(p).strip() for p in (knowledge_points or []) if str(p).strip()]
    if not points:
        try:
            from deeptutor.services.k12_graph import anchor_knowledge_points

            points = anchor_knowledge_points(question_text, subject)
        except Exception:  # noqa: BLE001 — 锚定失败不阻塞入库
            points = []
    try:
        from .knowledge_points import classify

        subject, points = classify(subject, question_text, points)
    except Exception:  # noqa: BLE001
        pass

    structure_id, structure_title, structure_conf = "", "", 0.0
    try:
        from .structure import match_structure

        hit = match_structure(question_text, subject=subject)
        if hit is not None:
            structure_id, structure_title, structure_conf = hit.structure_id, hit.title, hit.score
    except Exception:  # noqa: BLE001
        pass

    mistake = Mistake(
        child_id=child_id or "default",
        grade_band=grade_band or "primary_high",
        subject=subject or "other",
        question_text=question_text,
        question_latex=question_latex,
        wrong_answer=str(wrong_answer or "")[:200],
        correct_answer=str(correct_answer or "")[:300],
        options=clean_options,
        error_tags=tags,
        knowledge_points=points or [],
        user_tags=[str(t).strip()[:20] for t in (user_tags or []) if str(t).strip()][:12],
        structure_id=structure_id,
        structure_title=structure_title,
        structure_confidence=structure_conf,
        source=MistakeSource.MANUAL,
        status=MistakeStatus.ACTIVE,
        needs_review=False,
        repetition=RepetitionState(next_review_at=time.time()),
        mistake_analysis=str(note or "")[:200],
        teacher_verdict="unknown",
    )
    from .review import refresh_mastery

    refresh_mastery(mistake)
    store.add(mistake)
    return mistake


__all__ = ["ingest_manual_mistake"]
