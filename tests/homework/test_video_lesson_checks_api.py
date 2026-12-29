"""Post-lesson checks/self-check routes for video lessons."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers.homework import router
from deeptutor.services.k12_study import evidence, sessions


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def test_checks_routes_are_declared_before_turn_detail():
    paths = [getattr(route, "path", "") for route in router.routes]
    detail = paths.index("/homework/video-lessons/{turn_id}")
    assert paths.index("/homework/video-lessons/{turn_id}/checks") < detail
    assert paths.index("/homework/video-lessons/{turn_id}/self-check") < detail


def test_checks_returns_card_examples_and_retell():
    res = _client().get(
        "/api/homework/video-lessons/builtin_math-009/checks"
    ).json()
    assert res["ok"] is True
    assert res["card_id"] == "math-009"
    assert len(res["checks"]) >= 1
    assert res["checks"][0]["prompt"]
    assert res["checks"][0]["answer"]
    assert res["retell"]["prompt"]


def test_checks_unknown_lesson_returns_no_questions():
    res = _client().get("/api/homework/video-lessons/builtin_no-such-card/checks").json()
    assert res["ok"] is False
    assert res["checks"] == []
    assert res["retell"] is None


def test_self_check_records_evidence_and_session_event(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    session = sessions.create_session(
        {
            "child_id": "kid-api",
            "mode": "full",
            "subject": "math",
            "node_id": "math-009",
            "budget_min": 30,
        },
        home=tmp_path,
    )
    res = _client().post(
        "/api/homework/video-lessons/builtin_math-009/self-check",
        json={
            "child_id": "kid-api",
            "kind": "check",
            "check_id": "example-1",
            "correct": True,
            "hints_level": 0,
        },
    ).json()
    assert res["ok"] is True
    assert res["recorded"] is True
    assert res["self_reported"] is True
    assert res["counted"] is False
    assert res["session_logged"] is True
    assert res["session_id"] == session["id"]
    records = evidence.list_evidence("kid-api", node_id="math-009", home=tmp_path)
    assert records and records[0]["evidence_type"] == "retrieval"
    assert records[0]["self_reported"] is True
    events = sessions.get_session(session["id"], home=tmp_path)["events"]
    assert any(
        item["kind"] == "answer" and item["payload"].get("self_reported") is True
        for item in events
    )


def test_self_check_rejects_invalid_payload(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    res = _client().post(
        "/api/homework/video-lessons/builtin_math-009/self-check",
        json={"child_id": "kid-api", "kind": "check", "check_id": "missing", "correct": True},
    ).json()
    assert res["ok"] is False
    res = _client().post(
        "/api/homework/video-lessons/builtin_math-009/self-check",
        json={"child_id": "kid-api", "kind": "retell", "quality": "great"},
    ).json()
    assert res["ok"] is False
