from __future__ import annotations

from deeptutor.agents.math_animator.capability import _format_analysis_preview
from deeptutor.agents.math_animator.models import ConceptAnalysis


def test_preview_renders_goal_focus_steps() -> None:
    analysis = ConceptAnalysis(
        learning_goal="理解勾股定理",
        math_focus=["勾股定理", "直角三角形"],
        narrative_steps=["画图", "标边", "列式", "求解"],
    )
    text = _format_analysis_preview(analysis, "zh")
    assert "理解勾股定理" in text
    assert "勾股定理" in text
    assert "画图" in text


def test_preview_empty_when_no_fields() -> None:
    assert _format_analysis_preview(ConceptAnalysis(), "zh") == ""


def test_preview_english_when_language_en() -> None:
    analysis = ConceptAnalysis(learning_goal="Explain the Pythagorean theorem")
    text = _format_analysis_preview(analysis, "en")
    assert "**Goal**" in text
    assert "Pythagorean" in text
