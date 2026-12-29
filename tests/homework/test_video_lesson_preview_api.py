"""Free preview gate + lesson metadata fields on video lesson APIs."""

from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers.homework import router


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def test_preview_route_declared_before_turn_detail():
    paths = [getattr(route, "path", "") for route in router.routes]
    assert paths.index("/homework/video-lessons/preview") < paths.index(
        "/homework/video-lessons/{turn_id}"
    )


def test_preview_returns_board_steps_and_policy(monkeypatch):
    async def fake_complete(*args, **kwargs):
        return "1. 先看题目条件\n2. 列出方程并求解\n答案：x=2"

    monkeypatch.setattr("deeptutor.services.llm.factory.complete", fake_complete)
    res = _client().post(
        "/api/homework/video-lessons/preview",
        json={"question": "解方程 2x+3=7，求 x 的值。", "language": "zh"},
    ).json()
    assert res["ok"] is True
    assert res["content_type"] == "problem"
    assert "x=2" in res["board_text"]
    assert res["question"] == "解方程 2x+3=7，求 x 的值。"
    assert res["subject"] in {"math", ""}
    assert res["estimated_minutes"] == [1, 3]


def test_preview_rejects_empty_question():
    res = _client().post("/api/homework/video-lessons/preview", json={"question": " "}).json()
    assert res["ok"] is False


def test_preview_survives_llm_failure(monkeypatch):
    async def broken(*args, **kwargs):
        raise RuntimeError("llm down")

    monkeypatch.setattr("deeptutor.services.llm.factory.complete", broken)
    res = _client().post(
        "/api/homework/video-lessons/preview",
        json={"question": "计算 (-7)+3-(-5) 的值。"},
    ).json()
    assert res["ok"] is True
    assert res["board_text"] == ""


def test_detail_exposes_structured_meta_for_problem_lesson(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    base = tmp_path / "data" / "user" / "workspace" / "chat" / "video_lesson" / "turn-meta-1" / "artifacts"
    base.mkdir(parents=True, exist_ok=True)
    (base / "lesson.html").write_text("<html><title>测试题讲解</title></html>", encoding="utf-8")
    (base / "meta.json").write_text(
        json.dumps(
            {
                "title": "测试题讲解",
                "question": "计算 1+1",
                "subject": "math",
                "duration_s": 90,
                "card_id": "math-003",
                "content_type": "problem",
                "level": "基础",
                "purposes": ["典型例题", "方法总结"],
                "kp_ids": ["math-003"],
                "primary_kp": "math-003",
                "variant_of": "orig-lesson-1",
                "lesson_version": 2,
                "scene_count": 4,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    res = _client().get("/api/homework/video-lessons/turn-meta-1").json()
    assert res["ok"] is True
    assert res["content_type"] == "problem"
    assert res["level"] == "基础"
    assert res["purposes"] == ["典型例题", "方法总结"]
    assert res["kp_ids"] == ["math-003"]
    assert res["primary_kp"] == "math-003"
    assert res["variant_of"] == "orig-lesson-1"
    assert res["lesson_version"] == 2
    assert res["scene_count"] == 4


def test_builtin_detail_defaults_to_knowledge_metadata(monkeypatch, sample_builtin_lesson):
    monkeypatch.setenv("LINKEY_ENABLE_KNOWLEDGE_MICRO_LESSONS", "1")
    res = _client().get("/api/homework/video-lessons/builtin_math-003").json()
    assert res["ok"] is True
    assert res["content_type"] == "knowledge"
    assert res["kp_ids"] == ["math-003"]
    assert res["primary_kp"] == "math-003"


def test_builtin_detail_disabled_and_missing(monkeypatch, sample_builtin_lesson):
    url = "/api/homework/video-lessons/builtin_math-003"
    monkeypatch.setenv("LINKEY_ENABLE_KNOWLEDGE_MICRO_LESSONS", "0")
    assert _client().get(url).json()["disabled"] is True
    monkeypatch.setenv("LINKEY_ENABLE_KNOWLEDGE_MICRO_LESSONS", "1")
    sample_builtin_lesson.unlink()
    result = _client().get(url).json()
    assert result["ok"] is False and result["reason"] == "lesson_missing"
