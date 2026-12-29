"""Video lesson capability: cloud question-bank hit emits a playable result."""

from __future__ import annotations

import asyncio

from deeptutor.agents.video_lesson import capability


class _FakeStream:
    def __init__(self) -> None:
        self.progress_events: list[dict] = []
        self.result_payload: dict | None = None

    async def progress(self, **kwargs):
        self.progress_events.append(kwargs)

    async def result(self, payload: dict, source: str = ""):
        self.result_payload = payload


def test_question_bank_hit_emits_cloud_player_without_generation():
    stream = _FakeStream()
    hit = {
        "hit": True,
        "lesson_id": "problem:abc123",
        "title": "一元一次方程讲解",
        "duration_s": 90,
        "question_hash": "abc123",
        "player_url": "https://cloud.test/v1/lessons/problem_abc123/player",
        "meta": {"summary": "移项合并，系数化为一。", "citations": []},
    }
    asyncio.run(
        capability._emit_question_bank_hit(
            hit, stream=stream, usage=None, source="video_lesson"
        )
    )
    assert any("无需重新生成" in str(e.get("message") or "") for e in stream.progress_events)
    payload = stream.result_payload or {}
    assert payload["artifacts"][0]["url"].endswith("/v1/lessons/problem_abc123/player")
    assert payload["render"]["cached"] == "question_bank"
    assert payload["question_bank"]["no_generation"] is True
    assert payload["question_bank"]["hit"] is True
    assert payload["code"]["content"] == ""
