import asyncio
from unittest.mock import AsyncMock
import pytest
from deeptutor.api.routers import homework as hw
from deeptutor.services.mistakes import grading


@pytest.mark.parametrize("extra", [
    {"confidence": 0.3}, {"confidence": float("nan")}, {"consistent": False},
    {"needs_review": True}, {"confidence": "unknown"},
])
def test_review_does_not_ingest(monkeypatch, extra):
    problem = dict(id="p", text="Q", answer_text="A", options={"A":"one"}, bbox=[1,2,3,4])
    session = {"id":"s","reads":[{"n":1,"problems":[problem]}]}
    grade = AsyncMock(return_value={"correct":False, **extra})
    monkeypatch.setattr(hw, "_load_session", lambda _: session)
    monkeypatch.setattr(hw, "_crop_snapshot_bytes", lambda *_: b"img")
    monkeypatch.setattr(grading, "grade_answer", grade)
    monkeypatch.setattr(grading, "ingest_graded_mistake", lambda *a, **k: pytest.fail("ingested"))
    page = asyncio.run(hw.grade_homework_page({"session_id":"s"}))
    assert "A. one" in grade.await_args.args[0]
    assert grade.await_args.kwargs["image_base64"] == "aW1n"
    single = asyncio.run(hw._grade_homework_impl(dict(question_text="Q", child_answer="A",
        grade_band="primary", ingest=True)))
    for result in (page["results"][0], single):
        assert result["correct"] is None and result["needs_review"]
        assert not result.get("mistake_id")


def test_teacher_conflict():
    assert hw._review_gate({"teacher_verdict":"correct"}, {"correct":False})["correct"] is None
    assert hw._review_gate({}, {"correct":False,"confidence":0.95})["correct"] is False
