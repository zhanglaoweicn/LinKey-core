"""Evidence-based mistake review state machine regression tests.

Covers independent vs hinted attempts, retell gate, correction/resolution and
the course-profile → question-pipeline blueprint bridge.
"""

from __future__ import annotations

import time

import pytest

from deeptutor.learning.models import RepetitionState
from deeptutor.services.k12_study import course_profiles
from deeptutor.services.mistakes import review
from deeptutor.services.mistakes.models import Mistake, MistakeStatus
from deeptutor.services.mistakes.store import MistakeStore


def _store_with_mistake(tmp_path) -> tuple[MistakeStore, Mistake]:
    store = MistakeStore(tmp_path)
    mistake = Mistake(
        child_id="child-review",
        question_text="解方程 2x = 4",
        correct_answer="x=2",
        subject="math",
        error_tags=["calculation"],
        repetition=RepetitionState(next_review_at=time.time() - 60),
    )
    store.add(mistake)
    return store, mistake


def _make_due(store: MistakeStore, mistake_id: str) -> None:
    """Simulate a later day's due review (clear the same-session guard)."""
    fresh = store.get(mistake_id)
    assert fresh is not None
    past = time.time() - 3 * 86400
    if fresh.repetition is None:
        fresh.repetition = RepetitionState(next_review_at=time.time() - 60)
    fresh.repetition.next_review_at = time.time() - 60
    fresh.repetition.last_review_at = past
    fresh.repetition.last_scheduled_at = past
    store.update(fresh)


def test_two_independent_correct_plus_retell_corrects_mistake(tmp_path):
    store, mistake = _store_with_mistake(tmp_path)

    first = review.record_review_result(store, mistake.id, correct=True)
    assert first is not None
    assert first["independent_streak"] == 1
    assert first["retell_passed"] is False
    assert first["status"] == "active"

    early = review.record_review_result(store, mistake.id, correct=True)
    assert early["independent_streak"] == 1
    assert early["mastered"] is False
    assert store.get(mistake.id).repetition.next_review_at == first["next_review_at"]

    # Retell is allowed after one independent correct, but does not resolve yet.
    retell = review.record_retell_result(store, mistake.id, passed=True)
    assert retell is not None
    assert retell["retell_passed"] is True
    assert retell["status"] == "active"

    _make_due(store, mistake.id)
    second = review.record_review_result(store, mistake.id, correct=True)
    assert second is not None
    assert second["independent_streak"] == 2
    assert second["correction_status"] == "corrected"
    assert second["mastered"] is True
    assert second["status"] == "resolved"
    stored = store.get(mistake.id)
    assert stored is not None
    assert stored.status == MistakeStatus.RESOLVED
    assert stored.correction_status == "corrected"
    assert "复述" in (stored.mastery_reason or "") or "订正" in (stored.mastery_reason or "")


def test_hinted_attempt_is_not_independent_and_breaks_streak(tmp_path):
    store, mistake = _store_with_mistake(tmp_path)
    first = review.record_review_result(store, mistake.id, correct=True)
    assert first is not None and first["independent_streak"] == 1

    _make_due(store, mistake.id)
    hinted = review.record_review_result(
        store, mistake.id, correct=True, independent=False, hints_level=2
    )
    assert hinted is not None
    assert hinted["independent"] is False
    assert hinted["hints_level"] == 2
    assert hinted["independent_streak"] == 0
    assert hinted["retell_passed"] is False
    assert hinted["mastered"] is False
    assert hinted["status"] == "active"


def test_retell_requires_independent_success_and_unclear_resets(tmp_path):
    store, mistake = _store_with_mistake(tmp_path)
    with pytest.raises(ValueError, match="独立"):
        review.record_retell_result(store, mistake.id, passed=True)

    review.record_review_result(store, mistake.id, correct=True)
    unclear = review.record_retell_result(store, mistake.id, passed=False)
    assert unclear is not None
    assert unclear["independent_streak"] == 0
    assert unclear["retell_passed"] is False
    stored = store.get(mistake.id)
    assert stored is not None
    assert stored.repetition is not None
    assert stored.repetition.next_review_at >= time.time() + 80000


def test_course_profile_blueprint_for_question_pipeline(tmp_path):
    plan = course_profiles.pipeline_question_plan("math", 10, home=tmp_path)
    assert plan == (
        ["choice", "short_answer", "written"],
        {"choice": 6, "short_answer": 3, "written": 1},
    )
    scaled = course_profiles.pipeline_question_plan("math", 5, home=tmp_path)
    assert scaled is not None
    types, counts = scaled
    assert sum(counts.values()) == 5
    assert set(types) == set(counts)

    # Advisory/unconfirmed subjects must not get a formal blueprint.
    assert course_profiles.pipeline_question_plan("chinese", 10, home=tmp_path) is None

    course_profiles.update_course_profile("english", {"profile_status": "active"}, home=tmp_path)
    english = course_profiles.pipeline_question_plan("english", 10, home=tmp_path)
    assert english is not None
    types, counts = english
    assert sum(counts.values()) == 10
    assert set(types) == {"choice", "short_answer"}


def test_deep_question_contract_accepts_subject():
    from deeptutor.runtime.request_contracts import validate_capability_config

    cleaned = validate_capability_config(
        "deep_question",
        {"mode": "custom", "topic": "一元二次方程", "subject": "math", "num_questions": 10},
    )
    assert cleaned["subject"] == "math"
    assert cleaned["num_questions"] == 10


def test_retell_route_is_registered():
    from deeptutor.api.routers.homework import router

    paths = {getattr(route, "path", "") for route in router.routes}
    assert "/homework/mistakes/retell" in paths

def test_legacy_streak_without_retell_does_not_resolve(tmp_path):
    store, mistake = _store_with_mistake(tmp_path)
    for _ in range(2):
        review.record_review_result(store, mistake.id, correct=True)
        _make_due(store, mistake.id)
    third = review.record_review_result(store, mistake.id, correct=True)
    assert third is not None
    assert third["master_streak"] == 3
    assert third["retell_passed"] is False
    assert third["mastered"] is False
    assert third["status"] == "active"
