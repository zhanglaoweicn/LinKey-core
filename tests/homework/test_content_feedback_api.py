"""Content feedback routes for lesson quality triage."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers.homework import router


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def test_content_feedback_post_list_and_stats(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    res = _client().post(
        "/api/homework/content-feedback",
        json={
            "target_type": "video_lesson",
            "target_id": "builtin_math-009",
            "card_id": "math-009",
            "lesson_title": "解一元一次方程",
            "category": "wrong_answer",
            "message": "例题答案不对",
            "child_id": "kid-1",
        },
    ).json()
    assert res["ok"] is True
    feedback_id = res["item"]["id"]

    listed = _client().get(
        "/api/homework/content-feedback?target_id=builtin_math-009&status=open"
    ).json()
    assert listed["ok"] is True
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == feedback_id

    stats = _client().get("/api/homework/content-feedback/stats").json()
    assert stats["ok"] is True
    assert stats["total"] == 1
    assert stats["open"] == 1
    assert stats["by_target"][0]["target_id"] == "builtin_math-009"


def test_content_feedback_rejects_unknown_category(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    res = _client().post(
        "/api/homework/content-feedback",
        json={"target_id": "builtin_math-009", "category": "nope"},
    ).json()
    assert res["ok"] is False
