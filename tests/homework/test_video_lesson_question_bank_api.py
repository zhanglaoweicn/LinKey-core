"""Question-bank match API and cloud problem lesson detail branches."""

from __future__ import annotations

import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers.homework import router
from deeptutor.services import problem_lesson_bank


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


QUESTION = "解方程：3x + 7 = 32 - 2x，求 x 的值。"
DIGEST = problem_lesson_bank.question_digest(QUESTION)


def test_question_bank_route_is_declared_before_turn_id():
    paths = [getattr(route, "path", "") for route in router.routes]
    assert paths.index("/homework/video-lessons/question-bank/match") < paths.index(
        "/homework/video-lessons/{turn_id}"
    )


def test_question_bank_match_returns_playable_cloud_lesson(monkeypatch):
    async def fake_lookup(question, **kwargs):
        assert question == QUESTION
        return {
            "hit": True,
            "lesson_id": f"problem:{DIGEST}",
            "title": "一元一次方程讲解",
            "subject": "math",
            "grade": "七年级",
            "duration_s": 90,
            "question_hash": DIGEST,
            "player_url": f"http://cloud.test/v1/lessons/problem_{DIGEST}/player",
            "no_generation": True,
        }

    monkeypatch.setattr(problem_lesson_bank, "lookup_problem_lesson", fake_lookup)
    res = _client().get(
        "/api/homework/video-lessons/question-bank/match", params={"q": QUESTION}
    ).json()
    assert res["hit"] is True
    assert res["no_generation"] is True
    assert res["source"] == "question_bank"
    assert res["turn_id"] == f"cloud_problem_{DIGEST}"
    assert res["lesson_id"] == f"problem:{DIGEST}"
    assert res["url"].endswith(f"/v1/lessons/problem_{DIGEST}/player")


def test_question_bank_match_misses_or_fails_open(monkeypatch):
    async def empty(question, **kwargs):
        return None

    monkeypatch.setattr(problem_lesson_bank, "lookup_problem_lesson", empty)
    assert _client().get(
        "/api/homework/video-lessons/question-bank/match", params={"q": QUESTION}
    ).json() == {"hit": False}

    async def broken(question, **kwargs):
        raise RuntimeError("cloud down")

    monkeypatch.setattr(problem_lesson_bank, "lookup_problem_lesson", broken)
    assert _client().get(
        "/api/homework/video-lessons/question-bank/match", params={"q": QUESTION}
    ).json() == {"hit": False}


class _FakeResp:
    status_code = 200

    def json(self):
        return {
            "lesson": {
                "lesson_id": f"problem:{DIGEST}",
                "title": "一元一次方程讲解",
                "subject": "math",
                "duration_s": 90,
                "content_type": "problem",
                "question_hash": DIGEST,
                "published": True,
            },
            "manifest": {"lesson_id": f"problem:{DIGEST}"},
            "meta": {
                "question": QUESTION,
                "content_type": "problem",
                "duration_s": 90,
                "chapters": [{"index": 1, "title": "移项", "start_s": 0, "frame": 0}],
            },
            "player_path": f"/v1/lessons/problem_{DIGEST}/player",
        }


class _FakeAsyncClient:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url):
        assert url.endswith(f"/v1/lessons/problem_{DIGEST}")
        return _FakeResp()


def test_cloud_problem_lesson_detail_uses_question_text(monkeypatch):
    import httpx

    from deeptutor.api.routers import knowledge_cards

    monkeypatch.setattr(knowledge_cards, "cloud_lessons_base", lambda: "http://cloud.test")
    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
    res = _client().get(
        f"/api/homework/video-lessons/cloud_problem_{DIGEST}"
    ).json()
    assert res["ok"] is True
    assert res["content_type"] == "problem"
    assert res["question"] == QUESTION
    assert res["url"].endswith(f"/v1/lessons/problem_{DIGEST}/player")
    assert res["chapters"][0]["title"] == "移项"


def test_problem_lesson_with_card_id_stays_problem_in_library(tmp_path, monkeypatch):
    """Problem lessons also carry card_id; meta.content_type must win."""
    import json

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    base = tmp_path / "data" / "user" / "workspace" / "chat" / "video_lesson"
    for turn, content_type, card_id in (
        ("turn-problem", "problem", "math-j3-c05-kp03"),
        ("turn-knowledge", "knowledge", "math-999"),
    ):
        art = base / turn / "artifacts"
        art.mkdir(parents=True, exist_ok=True)
        (art / "lesson.html").write_text("<html><title>t</title></html>", encoding="utf-8")
        (art / "meta.json").write_text(
            json.dumps(
                {
                    "title": turn,
                    "question": "解方程 7x + 5 = 40",
                    "subject": "math",
                    "duration_s": 60,
                    "content_type": content_type,
                    "card_id": card_id,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    # 默认本地精简模式：只显示题目课件，不显示知识点微课。
    res = _client().get("/api/homework/video-lessons").json()
    by_id = {item["turn_id"]: item for item in res["lessons"]}
    assert by_id["turn-problem"]["kind"] == "problem"
    assert "turn-knowledge" not in by_id

    # 打开知识点微课开关后，知识点课恢复显示并保留 kind 分类。
    monkeypatch.setenv("LINKEY_ENABLE_KNOWLEDGE_MICRO_LESSONS", "1")
    res = _client().get("/api/homework/video-lessons").json()
    by_id = {item["turn_id"]: item for item in res["lessons"]}
    assert by_id["turn-problem"]["kind"] == "problem"
    assert by_id["turn-knowledge"]["kind"] == "knowledge"
