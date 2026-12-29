"""Lesson context / watch-progress routes for video lessons."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers.homework import router


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def test_context_and_progress_routes_are_declared_before_turn_detail():
    paths = [getattr(route, "path", "") for route in router.routes]
    detail = paths.index("/homework/video-lessons/{turn_id}")
    assert paths.index("/homework/video-lessons/progress") < detail
    assert paths.index("/homework/lesson-context") < detail


def test_progress_roundtrip_and_context(tmp_path, monkeypatch, sample_builtin_lesson):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("LINKEY_ENABLE_KNOWLEDGE_MICRO_LESSONS", "1")
    client = _client()

    res = client.post(
        "/api/homework/video-lessons/progress",
        json={
            "turn_id": "builtin_math-003",
            "card_id": "math-003",
            "child_id": "kid-api",
            "action": "open",
            "duration_s": 110,
        },
    ).json()
    assert res["ok"] is True
    res = client.get("/api/homework/video-lessons/progress?child_id=kid-api").json()
    assert res["ok"] is True
    assert res["lessons"]["builtin_math-003"]["plays"] == 1

    ctx = client.get(
        "/api/homework/lesson-context?turn_id=builtin_math-003&child_id=kid-api"
    ).json()
    assert ctx["ok"] is True
    assert ctx["card_id"] == "math-003"
    assert ctx["kp"]["subject"] == "math"
    items = [item for group in ctx["outline"] for item in group["items"]]
    assert any(item["id"] == "math-003" and item["current"] for item in items)

    detail = client.get("/api/homework/video-lessons/builtin_math-003").json()
    assert detail["ok"] is True
    assert detail["card_id"] == "math-003"
    assert detail["kp_ids"] == ["math-003"]


def test_context_by_card_id_and_invalid_progress(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    client = _client()
    ctx = client.get(
        "/api/homework/lesson-context?card_id=math-003&child_id=kid-api"
    ).json()
    assert ctx["ok"] is True
    res = client.post(
        "/api/homework/video-lessons/progress",
        json={"turn_id": "bad id!", "child_id": "kid-api"},
    ).json()
    assert res["ok"] is False
