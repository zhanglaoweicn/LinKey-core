"""Step-wise partial credit: rubric build, score validation, grading integration."""

from __future__ import annotations

import asyncio

from deeptutor.services.step_grading import (
    build_step_rubric,
    format_rubric_prompt,
    normalize_step_scores,
)


def test_build_rubric_from_steps_and_points() -> None:
    rubric = build_step_rubric(
        "求速度",
        steps=[
            {"claim": "确定受力", "expression": "F=ma", "result": "a=2"},
            {"claim": "代入运动学公式", "expression": "v=v0+at", "result": "v=4"},
        ],
        points=10,
        subject="physics",
    )
    assert rubric["total"] == 10.0
    assert rubric["derived_from"] == "steps"
    assert len(rubric["items"]) == 2
    assert round(sum(item["max"] for item in rubric["items"]), 2) == 10.0
    assert "按步骤采分" in format_rubric_prompt(rubric)


def test_normalize_step_scores_clamps_and_computes_totals() -> None:
    rubric = build_step_rubric("q", "(1) 列出方程并化简得到关系式\n(2) 代入数值计算并写单位", points=8)
    out = normalize_step_scores({
        "step_scores": [
            {"id": "s1", "awarded": 99, "evidence": "列出方程"},
            {"id": "s2", "awarded": 1, "status": "partial", "evidence": "代入错误"},
        ]
    }, rubric)
    assert len(out["step_scores"]) == 2
    assert out["step_scores"][0]["awarded"] == 4.0
    assert out["step_scores"][1]["awarded"] == 1.0
    assert out["partial_score"]["awarded"] == 5.0
    assert out["partial_score"]["total"] == 8.0
    assert out["partial_score"]["ratio"] == 0.625


def test_grade_answer_passes_rubric_and_keeps_partial_credit(monkeypatch) -> None:
    from deeptutor.services.mistakes import grading

    captured = {}

    class FakeAgent:
        async def process(self, question, child_answer, **kwargs):
            captured.update(kwargs)
            return {
                "correct": False,
                "correct_answer": "4 m/s",
                "error_tags": ["calculation"],
                "explanation": "方向/数值有误",
                "confidence": 0.8,
                "step_scores": [{"id": "s1", "awarded": 2, "evidence": "受力分析正确"}],
            }

    monkeypatch.setattr(grading, "GradingAgent", FakeAgent)
    result = asyncio.run(grading.grade_answer(
        "物体加速求速度", "我先写受力，再算错", subject="physics",
        points=6, solution_steps=["受力分析", "代入计算得结果"],
    ))
    assert captured.get("step_rubric") is not None
    assert result["step_rubric"]["derived_from"] == "steps"
    assert result["partial_score"]["awarded"] == 2.0
    assert result["partial_score"]["total"] == 6.0


def test_scribble_unclear_is_review_not_wrong() -> None:
    from deeptutor.services.mistakes.grading import grade_answer

    result = asyncio.run(grade_answer("1+1=?", "[涂改不清]", subject="math"))
    assert result["correct"] is None
    assert result["needs_review"] is True
    assert "涂改" in result["explanation"]
