"""Mistake dispute/supplement: bounded re-grade + overturn archive."""

from __future__ import annotations

import asyncio

from deeptutor.services.mistakes.adjudication import dispute_mistake, supplement_mistake
from deeptutor.services.mistakes.models import Mistake, MistakeStatus
from deeptutor.services.mistakes.store import MistakeStore


def _store_with_mistake(tmp_path, **fields) -> tuple[MistakeStore, Mistake]:
    store = MistakeStore(tmp_path)
    mistake = Mistake(
        question_text="12 - 5 = ?",
        question_latex="12 - 5 = ?",
        wrong_answer="5",
        child_id="kid-1",
        grade_band="primary_high",
        subject="math",
        **fields,
    )
    store.add(mistake)
    return store, mistake


def _grader(correct: bool, explanation: str = "重新核对后确认。"):
    calls = []

    async def grade(question_text, child_answer, **kwargs):
        calls.append((question_text, child_answer, kwargs))
        return {
            "correct": correct,
            "correct_answer": "7",
            "error_tags": [] if correct else ["calculation"],
            "explanation": explanation,
            "knowledge": ["减法"],
            "confidence": 0.9,
        }

    grade.calls = calls
    return grade


def test_dispute_overturns_and_archives_mistake(tmp_path) -> None:
    store, mistake = _store_with_mistake(tmp_path)
    result = asyncio.run(
        dispute_mistake(store, mistake.id, child_id="kid-1", reason="我写的是7", grade_fn=_grader(True))
    )
    assert result["ok"] is True
    assert result["overturned"] is True
    assert result["verdict"]["value"] == "correct"
    assert result["verdict"]["source"] == "dispute"
    assert result["verdict"]["previous"] == "incorrect"
    assert result["disputes_left"] == 1
    assert result["status"] == "archived"
    assert result["correction_status"] == "overturned"
    reloaded = MistakeStore(tmp_path).get(mistake.id)
    assert reloaded is not None
    assert reloaded.status == MistakeStatus.ARCHIVED
    assert reloaded.correction_status == "overturned"
    assert reloaded.verdict_history and reloaded.verdict_history[-1]["kind"] == "dispute"


def test_dispute_keeps_incorrect_and_enforces_limit(tmp_path) -> None:
    store, mistake = _store_with_mistake(tmp_path)
    result = asyncio.run(
        dispute_mistake(store, mistake.id, child_id="kid-1", grade_fn=_grader(False))
    )
    assert result["ok"] is True and result["overturned"] is False
    assert result["disputes_left"] == 1
    assert result["verdict"]["error_types"] == ["calculation"]

    second = asyncio.run(
        dispute_mistake(store, mistake.id, child_id="kid-1", grade_fn=_grader(False))
    )
    assert second["disputes_left"] == 0
    third = asyncio.run(
        dispute_mistake(store, mistake.id, child_id="kid-1", grade_fn=_grader(True))
    )
    assert third["ok"] is False and third["code"] == "dispute_limit"


def test_dispute_rejects_other_child(tmp_path) -> None:
    store, mistake = _store_with_mistake(tmp_path)
    result = asyncio.run(
        dispute_mistake(store, mistake.id, child_id="kid-2", grade_fn=_grader(True))
    )
    assert result["ok"] is False and "档案" in result["error"]


def test_supplement_regrades_new_answer_and_can_overturn(tmp_path) -> None:
    store, mistake = _store_with_mistake(tmp_path)
    still_wrong = asyncio.run(
        supplement_mistake(
            store, mistake.id, child_id="kid-1", answer="8", grade_fn=_grader(False)
        )
    )
    assert still_wrong["ok"] is True and still_wrong["overturned"] is False
    assert still_wrong["supplements_left"] == 1
    assert store.get(mistake.id).wrong_answer == "8"

    # Grader receives the newly supplied answer, not the old one.
    grader = _grader(True)
    overturned = asyncio.run(
        supplement_mistake(
            store, mistake.id, child_id="kid-1", answer="7", grade_fn=grader
        )
    )
    assert overturned["ok"] is True and overturned["overturned"] is True
    assert grader.calls[0][1] == "7"
    assert overturned["status"] == "archived"
    assert overturned["correction_status"] == "overturned"
    assert store.get(mistake.id).wrong_answer == "7"
    history = store.get(mistake.id).verdict_history
    assert [item["kind"] for item in history] == ["supplement", "supplement"]


def test_supplement_validates_answer_and_limit(tmp_path) -> None:
    store, mistake = _store_with_mistake(tmp_path, supplements_left=0)
    empty = asyncio.run(
        supplement_mistake(store, mistake.id, child_id="kid-1", answer="  ", grade_fn=_grader(True))
    )
    assert empty["ok"] is False and "补充" in empty["error"]
    blocked = asyncio.run(
        supplement_mistake(store, mistake.id, child_id="kid-1", answer="7", grade_fn=_grader(True))
    )
    assert blocked["ok"] is False and blocked["code"] == "supplement_limit"


def test_default_grader_forwards_positional_answers(monkeypatch):
    import asyncio
    from deeptutor.services.mistakes import grading, adjudication
    seen = []
    async def grade(question_text, child_answer, *, image_base64):
        seen.append((question_text, child_answer, image_base64))
        return {"correct": True}
    monkeypatch.setattr(grading, "grade_answer", grade)
    result = asyncio.run(adjudication._default_grade("q", "B", image_base64="image"))
    assert result["correct"] and seen == [("q", "B", "image")]


def test_default_grader_outage_keeps_attempts_and_original_answer(tmp_path, monkeypatch):
    from deeptutor.services.mistakes import grading
    store, saved = _store_with_mistake(tmp_path)
    async def unavailable(*args, **kwargs):
        return {"correct":None, "error":"no output"}
    monkeypatch.setattr(grading, "grade_answer", unavailable)
    assert asyncio.run(dispute_mistake(store, saved.id))["code"] == "grading_failed"
    assert asyncio.run(supplement_mistake(store, saved.id, answer="7"))["code"] == "grading_failed"
    assert store.get(saved.id).model_dump() == saved.model_dump()
