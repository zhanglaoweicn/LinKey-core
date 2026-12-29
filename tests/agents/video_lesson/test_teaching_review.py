"""Independent teaching review: structured issues, fail-open behavior."""

from __future__ import annotations

import asyncio
import json

from deeptutor.agents.video_lesson import teaching_review


def test_normalize_review_payload_filters_and_bounds() -> None:
    payload = {
        "ok": False,
        "issues": [
            {
                "severity": "error",
                "category": "math",
                "path": "scenes[1].blocks[0]",
                "message": "x = 6 不满足方程",
                "fix": "改为 x = 5",
            },
            {"severity": "bogus", "message": "讲解稍快"},
            {"message": ""},
            "not an object",
        ],
    }
    issues = teaching_review.normalize_review_payload(payload)
    assert len(issues) == 2
    assert issues[0]["severity"] == "error"
    assert issues[0]["path"] == "scenes[1].blocks[0]"
    assert issues[1]["severity"] == "warn"
    assert issues[1]["category"] == "teaching"
    assert teaching_review.normalize_review_payload({"issues": "bad"}) == []


def test_compact_spec_strips_inline_images_and_builds_reference() -> None:
    spec = {
        "scenes": [{
            "blocks": [
                {"type": "illustration", "src": "data:image/png;base64,AAAA"},
                {"type": "text", "text": "正文"},
            ]
        }]
    }
    compact = teaching_review.compact_spec_for_review(spec)
    assert "data:image" not in compact
    assert "[image]" in compact
    reference = teaching_review.build_reference_text("题目", "知识卡口径")
    assert "题目" in reference and "知识卡口径" in reference


def test_review_lesson_spec_is_fail_open_without_task_model(monkeypatch) -> None:
    monkeypatch.setattr(teaching_review, "task_model_agent", lambda factory: None)
    issues, skipped = asyncio.run(
        teaching_review.review_lesson_spec(
            {"scenes": []}, reference="教学口径", timeout_s=1
        )
    )
    assert issues == []
    assert skipped == "no-task-model"


def test_review_lesson_spec_parses_structured_issues(monkeypatch) -> None:
    class FakeAgent:
        async def review(self, *, reference: str, spec_json: str) -> str:
            return "```json\n" + json.dumps({
                "ok": False,
                "issues": [{
                    "severity": "error",
                    "category": "scope",
                    "path": "narration[0]",
                    "message": "引入超纲结论",
                    "fix": "删掉该结论",
                }],
            }, ensure_ascii=False) + "\n```"

    monkeypatch.setattr(
        teaching_review, "task_model_agent", lambda factory: FakeAgent()
    )
    issues, skipped = asyncio.run(
        teaching_review.review_lesson_spec(
            {"scenes": [], "narration": [{"id": "s1", "text": "超纲"}]},
            reference="教学口径",
            timeout_s=1,
        )
    )
    assert skipped == ""
    assert issues[0]["severity"] == "error"
    assert issues[0]["category"] == "scope"


def test_review_agent_loads_prompts_and_sends_messages(monkeypatch) -> None:
    agent = teaching_review.TeachingReviewAgent(language="zh")
    captured: dict = {}

    async def fake_stream_llm(*, user_prompt="", system_prompt="", messages=None, **kwargs):
        captured["messages"] = messages
        captured["stage"] = kwargs.get("stage")
        yield json.dumps({
            "ok": True,
            "issues": [],
        })

    monkeypatch.setattr(agent, "stream_llm", fake_stream_llm)
    monkeypatch.setattr(
        teaching_review, "task_model_agent", lambda factory: agent
    )
    issues, skipped = asyncio.run(
        teaching_review.review_lesson_spec(
            {"scenes": [], "title": "测试"},
            reference="知识卡口径",
            timeout_s=1,
        )
    )
    assert issues == []
    assert skipped == ""
    assert captured["stage"] == "teaching_review"
    assert captured["messages"][0]["role"] == "system"
    assert "知识卡口径" in captured["messages"][1]["content"]
    assert "测试" in captured["messages"][1]["content"]


def test_review_lesson_spec_bad_json_skips(monkeypatch) -> None:
    class BadAgent:
        async def review(self, *, reference: str, spec_json: str) -> str:
            return "not json at all"

    monkeypatch.setattr(
        teaching_review, "task_model_agent", lambda factory: BadAgent()
    )
    issues, skipped = asyncio.run(
        teaching_review.review_lesson_spec(
            {"scenes": []}, reference="教学口径", timeout_s=1
        )
    )
    assert issues == []
    assert skipped == "bad-json"
