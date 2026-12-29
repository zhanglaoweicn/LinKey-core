"""Static pre-render checks for generated Manim scenes (2026-12-15)."""

from __future__ import annotations

import pytest

from deeptutor.agents.math_animator.models import AnimationStep, SceneDesign
from deeptutor.agents.math_animator.renderer import (
    ManimRenderError,
    ManimRenderService,
    _render_env,
)
from deeptutor.agents.math_animator.scene_checks import (
    validate_latex_fragment,
    validate_output_code,
    validate_scene_source,
)
from deeptutor.agents.math_animator.scene_template import build_scene_code_from_design
from deeptutor.agents.math_animator.visual_review import VisualReviewService


def _scene(body: str) -> str:
    return (
        "from manim import *\n\n"
        "class Demo(Scene):\n"
        "    def construct(self):\n" + body
    )


def test_valid_scene_passes_and_reports_complexity() -> None:
    report = validate_scene_source(
        _scene('        eq = MathTex(r"\\frac{a}{b}")\n        self.wait(1)\n')
    )
    assert report.valid, report.errors
    assert report.scene_names == ["Demo"]
    assert report.complexity["tex_calls"] == 1
    assert report.complexity["wait_calls"] == 1


@pytest.mark.parametrize(
    ("source", "needle"),
    [
        ("class Demo(Scene):", "syntax error"),
        ("import os\n" + _scene("        pass\n"), "Import not allowed"),
        (_scene('        open("x")\n'), "Prohibited call"),
        (_scene("        self.camera.animate.shift(UP)\n"), "animate self.camera"),
        (_scene('        MathTex(r"\\frac{a}")\n'), "missing a required argument"),
        (_scene('        MathTex(r"\\frac{a}{b")\n'), "unclosed brace"),
        (_scene("        x.__class__\n"), "dunder"),
    ],
)
def test_invalid_scene_is_rejected_before_render(source: str, needle: str) -> None:
    report = validate_scene_source(source)
    assert not report.valid
    assert any(needle in item for item in report.errors), report.errors


def test_image_mode_requires_anchor_blocks_and_valid_blocks() -> None:
    report = validate_output_code("from manim import *\nclass A(Scene): pass", output_mode="image")
    assert not report.valid and "YON_IMAGE" in " ".join(report.errors)

    good = (
        "### YON_IMAGE_1_START ###\n"
        "from manim import *\nclass A(Scene):\n    pass\n"
        "### YON_IMAGE_1_END ###"
    )
    assert validate_output_code(good, output_mode="image").valid


def test_template_output_passes_static_checks() -> None:
    design = SceneDesign(
        title="勾股定理",
        steps=[
            AnimationStep(headline="先看两条直角边", formula="a^(2)+b^(2)", note="建立平方关系"),
            AnimationStep(headline="代入 6 和 8", formula="6^(2)+8^(2)=c^(2)", note="求斜边平方"),
            AnimationStep(headline="开方得斜边", formula="c=10", note="结论并停留"),
        ],
    )
    code = build_scene_code_from_design(design)
    report = validate_scene_source(code)
    assert report.valid, report.errors


def test_raw_latex_is_suggested_not_fatal() -> None:
    report = validate_scene_source(
        "from manim import *\nclass A(Scene):\n    def construct(self):\n        MathTex(\"x^2\")\n"
    )
    assert report.valid
    assert any("raw strings" in item for item in report.suggestions)


@pytest.mark.asyncio
async def test_renderer_blocks_invalid_code_before_subprocess(tmp_path) -> None:
    service = ManimRenderService("static-check", output_dir=tmp_path)
    with pytest.raises(ManimRenderError, match="Static scene check failed"):
        await service.render(code="print('no scene')", output_mode="video", quality="low")
    # The source file is not even written for a statically invalid candidate.
    assert not (service.source_dir / "scene.py").exists()


def test_render_env_strips_credentials(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "secret")
    env = _render_env()
    assert "OPENAI_API_KEY" not in env
    assert "DEEPSEEK_API_KEY" not in env
    assert "PATH" in env


def test_visual_review_uses_six_frames_for_long_videos() -> None:
    times = VisualReviewService._choose_timestamps(30.0)
    assert len(times) == 6
    assert all(0 <= t <= 30 for t in times)
    assert times == sorted(times)
    assert len(VisualReviewService._choose_timestamps(5.0)) == 3


def test_latex_fragment_allows_optional_sqrt_arg() -> None:
    assert validate_latex_fragment(r"\sqrt[3]{x}") == ([], [])
    errors, _ = validate_latex_fragment(r"\frac{a}")
    assert errors
