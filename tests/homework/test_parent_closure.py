import asyncio
import json
from unittest.mock import Mock
import pytest
from fastapi import HTTPException
from deeptutor.api.routers import homework as hw
from deeptutor.services.mistakes import store as storage
from deeptutor.services.learning_backup import create_backup


def test_recovery_requires_guardian(monkeypatch):
    monkeypatch.setattr(hw, "_parent_session_valid", lambda _: False)
    for result in [hw.learning_recovery_list(None), hw.learning_recovery_copy({}, None)]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(result)
        assert error.value.status_code == 403


def test_recovery_confined_and_non_destructive(monkeypatch, tmp_path):
    monkeypatch.setattr(hw, "_parent_session_valid", lambda _: True)
    monkeypatch.setattr(hw, "_portable_root", lambda: tmp_path)
    source = tmp_path / "mistakes/mistakes.json"
    source.parent.mkdir()
    source.write_text('{"mistakes":[],"api_key":"qa-only"}')
    create_backup(tmp_path)
    files = asyncio.run(hw.learning_recovery_list(None))["files"]
    name, = files
    def recover(filename):
        return asyncio.run(hw.learning_recovery_copy({"name":filename}, None))
    assert not recover("../" + name)["ok"]
    first = recover(name)
    assert first["ok"] and first["count"] == 1
    assert not recover(name)["ok"]
    assert json.loads(next(tmp_path.glob("Recovered-*/mistakes/mistakes.json")).read_text()) == {"mistakes":[]}
    assert "qa-only" in source.read_text()


def test_parent_verdict_rejects_stale_record(monkeypatch, tmp_path):
    monkeypatch.setattr(hw, "_parent_session_valid", lambda _: True)
    db = storage.MistakeStore(tmp_path)
    item = db.add(storage.Mistake(child_id="a", needs_review=True))
    monkeypatch.setattr(storage, "MistakeStore", lambda: db)
    from deeptutor.services import practice_log
    monkeypatch.setattr(practice_log, "PracticeLog", Mock())
    def send(owner, rev):
        return asyncio.run(hw.parent_mistake_verdict(dict(
            id=item.id, child_id=owner, revision=rev, verdict="correct"), None))
    previous = str(item.updated_at)
    assert not send("other", previous)["ok"]
    item.question_text = "corrected"
    assert db.update(item)
    assert not send("a", previous)["ok"]
    assert not db.update(item, expected_revision=previous)
    assert db.get(item.id).needs_review
    assert send("a", str(item.updated_at))["ok"]
    assert not send("a", str(item.updated_at))["ok"]
    assert not db.get(item.id).needs_review


@pytest.mark.parametrize("value", [None, "bad", True, -0.5, 2, "NaN", "inf"])
def test_missing_or_invalid_confidence_requires_review(value):
    from deeptutor.agents.grading.grading_agent import _normalize
    verdict = _normalize({"correct":False, "confidence":value})
    assert hw._review_gate({}, verdict)["correct"] is None


def test_overlapping_crops_skip_model_and_recording(monkeypatch):
    items = [dict(id=str(n), text="Q", answer_text="A", bbox=box, teacher_verdict="correct")
             for n,box in enumerate(([0.1,0.2,0.6,0.2], [105,202,600,200]))]
    session = {"id":"q", "reads":[{"n":1, "problems":items}]}
    monkeypatch.setattr(hw, "_load_session", lambda _: session)
    from deeptutor.services.mistakes import grading
    monkeypatch.setattr(grading, "grade_answer", lambda *a, **k: pytest.fail("unnecessary model call"))
    result = asyncio.run(hw.grade_homework_page({"session_id":"q"}))
    assert result["teacher_marked_solved"] == 0
    assert all(r["needs_review"] and r["skipped"] == "ambiguous_crop" for r in result["results"])
    assert hw._ambiguous_boxes([{"bbox":[0,0,1,.4]}, {"bbox":[0,.4,1,.4]}]) == set()
