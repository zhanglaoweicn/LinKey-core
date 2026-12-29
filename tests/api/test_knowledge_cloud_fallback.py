"""Cloud knowledge fallback: long-tail cards/points can be read from cloud."""

from __future__ import annotations

import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import knowledge_cards


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(knowledge_cards.router, prefix="/api")
    return TestClient(app)


def test_get_card_falls_back_to_cloud(monkeypatch) -> None:
    async def fake_get(path: str, **kwargs):
        assert path == "/v1/cards/cloud-card-1"
        return {
            "found": True,
            "card": {"id": "cloud-card-1", "title": "云端新知识点", "definition": "来自云端"},
        }

    monkeypatch.setattr(knowledge_cards, "cloud_lessons_base", lambda: "http://cloud.test")
    monkeypatch.setattr(knowledge_cards, "_cloud_get", fake_get)
    res = _client().get("/api/knowledge-cards/cloud-card-1").json()
    assert res["found"] is True
    assert res["cloud"] is True
    assert res["card"]["title"] == "云端新知识点"


def test_cloud_card_fallback_fails_closed_to_not_found(monkeypatch) -> None:
    async def fake_get(path: str, **kwargs):
        return None

    monkeypatch.setattr(knowledge_cards, "cloud_lessons_base", lambda: "http://cloud.test")
    monkeypatch.setattr(knowledge_cards, "_cloud_get", fake_get)
    res = _client().get("/api/knowledge-cards/no-such-card").json()
    assert res == {"found": False, "card": None}


def test_match_falls_back_to_cloud_only_when_local_misses(monkeypatch) -> None:
    async def fake_get(path: str, **kwargs):
        assert path == "/v1/cards/match"
        return {
            "query": kwargs["params"]["q"],
            "matches": [{"score": 42.0, "card": {"id": "cloud-card-2", "title": "云端卡"}}],
        }

    monkeypatch.setattr(
        knowledge_cards,
        "match_question_detailed",
        lambda q, top_k=1: {"matches": [], "option_matches": {}, "related": []},
    )
    monkeypatch.setattr(knowledge_cards, "cloud_lessons_base", lambda: "http://cloud.test")
    monkeypatch.setattr(knowledge_cards, "_cloud_get", fake_get)
    res = _client().get("/api/knowledge-cards/match?q=一个本地没有的新题").json()
    assert res["cloud"] is True
    assert res["matches"][0]["card"]["id"] == "cloud-card-2"


def test_library_merges_cloud_only_knowledge_points(monkeypatch) -> None:
    monkeypatch.setenv("LINKEY_ENABLE_KNOWLEDGE_MICRO_LESSONS", "1")

    async def fake_get(path: str, **kwargs):
        if path == "/v1/knowledge-points":
            return {
                "points": [
                    {"id": "cloud-point-1", "subject": "math", "grade": "七年级上", "title": "云端新增知识点"}
                ]
            }
        return None

    monkeypatch.setattr(knowledge_cards, "cloud_lessons_base", lambda: "")
    monkeypatch.setattr(knowledge_cards, "_cloud_get", fake_get)
    from deeptutor.services import knowledge_sync

    monkeypatch.setattr(knowledge_sync, "sync_status", lambda *a, **k: {"counts": {}})
    res = _client().get("/api/knowledge-cards/library").json()
    ids = {
        item["id"]
        for group in res["groups"]
        for item in group["items"]
    }
    assert "cloud-point-1" in ids
    assert res["total"] >= 690


def test_cloud_get_unavailable_returns_none(monkeypatch) -> None:
    monkeypatch.setattr(knowledge_cards, "cloud_lessons_base", lambda: "")
    assert asyncio.run(knowledge_cards._cloud_get("/v1/cards/x")) is None
