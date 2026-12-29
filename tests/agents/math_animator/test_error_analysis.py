"""Localized error analysis and structured visual-review feedback tests."""

from __future__ import annotations

import pytest

from deeptutor.agents.math_animator.error_analysis import (
    analyze_manim_error,
    build_localized_repair_context,
)
from deeptutor.agents.math_animator.models import VisualReviewImprovement, VisualReviewResult
from deeptutor.agents.math_animator.agents.visual_review_agent import _normalize_review_result

_CODE = """from manim import *

class Demo(Scene):
    def construct(self):
        title = Text("Hi").to_edge(UP)
        eq = MathTex(r"\\frac{a}{b}").move_to(ORIGIN)
        self.play(FadeInn(eq))
        self.wait(1)
"""


def test_error_analysis_locates_line_and_enclosing_function() -> None:
    error = (
        'File "scene.py", line 7, in construct\n'
        "NameError: name 'FadeInn' is not defined\n"
    )
    result = analyze_manim_error(_CODE, error, attempt=1)
    assert result.error_type == "NameError"
    assert result.line_number == 7
    assert "FadeInn" in result.block_excerpt
    assert result.block_label == "construct"
    assert "focused_fix" in result.strategy
    assert any("FadeInn" in hint for hint in result.hints)


def test_error_analysis_strategy_escalates_on_later_attempts() -> None:
    error = "TypeError: bad argument"
    assert "focused_fix" in analyze_manim_error(_CODE, error, attempt=1).strategy
    assert "comprehensive_review" in analyze_manim_error(_CODE, error, attempt=2).strategy
    assert "conservative_rewrite" in analyze_manim_error(_CODE, error, attempt=3).strategy


def test_static_latex_error_line_is_extracted() -> None:
    error = "Static scene check failed:\n- LaTeX on L6: \\frac is missing a required argument"
    result = analyze_manim_error(_CODE, error, attempt=1)
    assert result.error_type == "StaticSceneCheck"
    assert result.line_number == 6
    assert any("LaTeX" in hint for hint in result.hints)


def test_localized_context_preserves_original_error() -> None:
    original = "NameError: name 'x' is not defined"
    enriched = build_localized_repair_context(_CODE, original, attempt=1)
    assert original in enriched
    assert "Localized error analysis" in enriched
    assert "repair_strategy" in enriched


def test_visual_review_improvements_normalized() -> None:
    result = _normalize_review_result(
        {
            "passed": False,
            "summary": "标题压到公式",
            "issues": [],
            "suggested_fix": "上移标题",
            "improvements": [
                {
                    "problem": "标题与公式重叠",
                    "object_affected": "title",
                    "line_number": "5",
                    "suggested_change": "title.to_edge(UP)",
                    "severity": "high",
                },
                {"problem": "", "suggested_change": ""},
                "bad-row",
            ],
        },
        frame_count=6,
    )
    assert result.passed is False
    assert result.reviewed_frames == 6
    assert len(result.improvements) == 1
    assert result.improvements[0].line_number == 5
    assert result.improvements[0].object_affected == "title"
    # Legacy issues list is populated for UI compatibility.
    assert result.issues == ["标题与公式重叠"]


def test_visual_review_model_backward_compatible() -> None:
    result = VisualReviewResult(passed=False, summary="x", suggested_fix="y", reviewed_frames=3)
    assert result.improvements == []
    improved = VisualReviewResult(
        passed=False,
        improvements=[VisualReviewImprovement(problem="p", suggested_change="s")],
    )
    assert improved.improvements[0].problem == "p"


@pytest.mark.asyncio
async def test_retry_manager_sends_structured_review_improvement_for_localized_repair() -> None:
    from deeptutor.agents.math_animator.models import GeneratedCode, RenderResult
    from deeptutor.agents.math_animator.retry_manager import CodeRetryManager

    class Renderer:
        def __init__(self) -> None:
            self.calls = 0

        async def render(self, *, code, output_mode, quality):
            self.calls += 1
            if self.calls == 1:
                return RenderResult(output_mode=output_mode, quality=quality)
            return RenderResult(output_mode=output_mode, quality=quality)

    seen_errors: list[str] = []

    async def review(_code, _result):
        if not seen_errors:
            return VisualReviewResult(
                passed=False,
                summary="标题与公式重叠",
                improvements=[
                    VisualReviewImprovement(
                        problem="title overlaps eq",
                        object_affected="title",
                        line_number=5,
                        suggested_change="title.to_edge(UP)",
                    )
                ],
            )
        return VisualReviewResult(passed=True)

    async def repair(code, error_message, attempt):
        seen_errors.append(error_message)
        return GeneratedCode(code=code)

    manager = CodeRetryManager(
        renderer=Renderer(),
        repair_callback=repair,
        review_callback=review,
        max_retries=1,
    )
    await manager.render_with_retries(initial_code=_CODE, output_mode="video", quality="low")
    assert seen_errors
    assert "title overlaps eq" in seen_errors[0]
    assert "line 5" in seen_errors[0]
    assert "Localized error analysis" in seen_errors[0]
    assert "focused_fix" in seen_errors[0]
