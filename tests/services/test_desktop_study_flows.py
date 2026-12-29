"""Desktop study regressions. No external service calls."""
import asyncio

import pytest

from deeptutor.services import kg_diagnosis as kg
from deeptutor.services.llm.exceptions import LLMConfigError


@pytest.mark.parametrize("question,expected", [
    ("计算 56+78", "carry"),
    ("12＋35＝？", "plain"),
    ("", None),
])
def test_primary_addition(monkeypatch, question, expected):
    cards = [
        dict(id="later", title="加法运算律", grade="七年级上", subject="math"),
        dict(id="carry", title="进位加法（两位数加两位数）", grade="二年级上", subject="math"),
        dict(id="plain", title="不进位加法（两位数加两位数）", grade="二年级上", subject="math"),
    ]
    monkeypatch.setattr(kg, "_load_cards", lambda home: cards if question else cards[:1])
    monkeypatch.setattr(kg, "_load_graph", lambda home: ({}, []))
    monkeypatch.setattr(kg, "_merge_graph_with_extras", lambda nodes, home: nodes)
    monkeypatch.setattr(kg, "_load_k12_points", lambda home: ([], {}))
    target, _ = kg._resolve_target(kp="加法", question_text=question, subject="math", grade_band="primary_high")
    assert (target or {}).get("id") == expected
    explicit, _ = kg._resolve_target(kp_id="later", grade_band="primary_high")
    assert explicit["id"] == "later"


def test_preview_without_model(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_VIDEO_PREVIEW", "1")
    from deeptutor.api.routers.homework import preview_video_lesson
    from deeptutor.services.llm import config

    def missing():
        raise LLMConfigError("No active LLM model")

    monkeypatch.setattr(config, "get_llm_config", missing)
    monkeypatch.setattr("deeptutor.services.feature_flags.feature_enabled", lambda key: True)
    result = asyncio.run(preview_video_lesson({"question": "计算 56+78"}))
    assert not result["ok"] and result["code"] == "model_required"
    assert "快速配置" in result["error"]

def test_writing_reopen_and_model_unavailable(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from deeptutor.api.routers.tutor_study import router

    async def missing(*args, **kwargs):
        raise LLMConfigError("No active LLM model")

    monkeypatch.setattr("deeptutor.services.llm.complete", missing)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    docs = "/api/tutor/writing/documents"
    with TestClient(app) as client:
        owner = {"child_id": "writer"}
        content = "今天开花了。" * 120
        created = client.post(docs, json={**owner, "title": "日记", "content": content})
        doc = created.json()["document"]
        listed = client.get(docs, params=owner).json()["documents"]
        assert listed[0]["id"] == doc["id"]
        url = docs + "/" + doc["id"]
        assert client.get(url, params={"child_id": "other"}).status_code == 404
        response = client.post("/api/tutor/writing/edit", json={**owner, "text": content})
        assert response.status_code == 503 and "家长" in response.json()["detail"]
        assert client.get(url, params=owner).json()["document"]["content"] == content
