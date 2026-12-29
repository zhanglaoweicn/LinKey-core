"""Structured grading verdict summary (value/reason/source/error_types/knowledge)."""

from __future__ import annotations

import asyncio

from deeptutor.agents.grading.grading_agent import _normalize
from deeptutor.services.mistakes.grading import grade_answer


class _Agent:
    async def process(self, *args, **kwargs):
        return _normalize(
            {
                "correct": False,
                "correct_answer": "7",
                "error_tags": ["calculation"],
                "explanation": "把减法算成了加法。",
                "knowledge": ["加减法应用题", "加减法应用题", ""],
                "confidence": 0.8,
            }
        )


def test_normalize_keeps_deduped_knowledge_labels() -> None:
    result = _normalize(
        {
            "correct": True,
            "correct_answer": "5",
            "error_tags": [],
            "explanation": "对。",
            "knowledge": ["分数加法", " 分数加法 ", "通分"],
            "confidence": 0.9,
        }
    )
    assert result["knowledge"] == ["分数加法", "通分"]


def test_grade_answer_emits_structured_verdict(monkeypatch) -> None:
    monkeypatch.setattr("deeptutor.services.mistakes.grading.GradingAgent", _Agent)
    result = asyncio.run(grade_answer("12 - 5 = ?", "5", question_latex="12 - 5 = ?"))
    assert result["verdict"]["value"] == "incorrect"
    assert result["verdict"]["error_types"] == ["calculation"]
    assert result["verdict"]["knowledge"] == ["加减法应用题"]
    assert result["verdict"]["reason"]
    assert result["verdict"]["source"] in ("llm", "cross_check", "subject_check", "local")
    assert result["verdict"]["parts"] == []
    # existing flat fields stay intact for old consumers
    assert result["correct"] is False
    assert result["error_tags"] == ["calculation"]
