"""解法卡查询路由：精确题干 → 上次讲解。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers.homework import router
from deeptutor.services.solution_cards import save_solution_card

QUESTION = "先化简，再求值：(3x+2x²-1)-(x+3x²)，其中x=1。"


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def test_lookup_returns_saved_card(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="原式=-x^2+2x-1\n答案：0",
    )

    res = _client().post(
        "/api/homework/solution-cards/lookup",
        json={"child_id": "kid-a", "question_text": QUESTION},
    ).json()
    assert res["ok"] is True
    assert res["card"]["answer"] == "0"


def test_lookup_without_question_is_rejected() -> None:
    res = _client().post(
        "/api/homework/solution-cards/lookup",
        json={"child_id": "kid-a", "question_text": ""},
    ).json()
    assert res["ok"] is False
    assert res["card"] is None


def test_lookup_records_activity_when_card_has_knowledge_point(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="答案：0",
        kp_ids=["math-051"],
    )
    res = _client().post(
        "/api/homework/solution-cards/lookup",
        json={"child_id": "kid-a", "question_text": QUESTION},
    ).json()
    assert res["ok"] is True
    assert res["card"]["kp_ids"] == ["math-051"]
    from deeptutor.services.k12_study import evidence

    records = evidence.list_evidence("kid-a", node_id="math-051", home=tmp_path)
    assert records and records[0]["evidence_type"] == "activity"


class _FakeSessionStore:
    def __init__(self, existing: set[str]) -> None:
        self.existing = existing

    async def get_session(self, session_id: str):
        return {"id": session_id} if session_id in self.existing else None


def test_locate_returns_existing_conversation_for_exact_solution(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="答案：0",
        source_session_id="s-1",
        source_message_id=42,
        kp_ids=["math-051"],
    )
    monkeypatch.setattr(
        "deeptutor.services.session.get_session_store",
        lambda: _FakeSessionStore({"s-1"}),
    )
    res = _client().post(
        "/api/homework/solution-cards/locate",
        json={"child_id": "kid-a", "question_text": QUESTION},
    ).json()
    assert res["ok"] is True
    assert res["found"] is True
    assert res["session_id"] == "s-1"
    assert res["session_available"] is True
    assert res["message_id"] == "42"
    from deeptutor.services.k12_study import evidence

    records = evidence.list_evidence("kid-a", node_id="math-051", home=tmp_path)
    assert records and records[0]["evidence_type"] == "activity"


def test_locate_marks_deleted_or_unlinked_conversation_unavailable(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="答案：0",
        source_session_id="s-gone",
    )
    monkeypatch.setattr(
        "deeptutor.services.session.get_session_store",
        lambda: _FakeSessionStore(set()),
    )
    res = _client().post(
        "/api/homework/solution-cards/locate",
        json={"child_id": "kid-a", "question_text": QUESTION},
    ).json()
    assert res["ok"] is True
    assert res["found"] is True
    assert res["session_available"] is False
    assert res["session_id"] == "s-gone"

    # A card saved before conversation links existed has no session to open.
    save_solution_card(
        child_id="kid-b",
        question_text=QUESTION,
        solution_text="答案：0",
    )
    unlinked = _client().post(
        "/api/homework/solution-cards/locate",
        json={"child_id": "kid-b", "question_text": QUESTION},
    ).json()
    assert unlinked["found"] is True
    assert unlinked["session_available"] is False
    assert unlinked["session_id"] == ""


def test_locate_is_exact_only_for_typed_input(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="答案：0",
        source_session_id="s-1",
    )
    monkeypatch.setattr(
        "deeptutor.services.session.get_session_store",
        lambda: _FakeSessionStore({"s-1"}),
    )
    res = _client().post(
        "/api/homework/solution-cards/locate",
        json={
            "child_id": "kid-a",
            "question_text": "先化简，求值：(3x+2x²-1)-(x+3x²)，其中x=1。",
        },
    ).json()
    assert res["ok"] is True
    assert res["found"] is False


def test_locate_without_question_is_rejected() -> None:
    res = _client().post(
        "/api/homework/solution-cards/locate",
        json={"child_id": "kid-a", "question_text": ""},
    ).json()
    assert res["ok"] is False
    assert res["found"] is False


def test_answer_feedback_confused_adds_mistake_and_keeps_question(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    res = _client().post(
        "/api/homework/feedback",
        json={
            "verdict": "confused",
            "child_id": "default",
            "session_id": "s-chat",
            "message_id": "m-9",
            "turn_id": "t-9",
            "capability": "deep_solve",
            "question": "铁块浸没水中排开 200 立方厘米水，求浮力",
            "answer": "**答案：1.96 N**",
        },
    ).json()
    assert res["ok"] is True
    assert res.get("mistake_id")
    from deeptutor.services.mistakes.store import MistakeStore

    mistake = MistakeStore().get(res["mistake_id"])
    assert mistake is not None
    assert mistake.source.value == "tutor_dialogue"
    assert mistake.needs_review is True
    assert "浮力" in (mistake.question_text or "")

    # Correct feedback must not create a mistake.
    ok_res = _client().post(
        "/api/homework/feedback",
        json={
            "verdict": "correct",
            "child_id": "default",
            "question": "1+1=?",
            "answer": "2",
        },
    ).json()
    assert ok_res["ok"] is True and "mistake_id" not in ok_res
