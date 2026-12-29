"""Deterministic function-curve / tangent-secant templates for the math animator."""

from __future__ import annotations

import asyncio
import importlib.util
import shutil
import math
from pathlib import Path

import pytest

from deeptutor.agents.math_animator.models import AnimationStep, ConceptAnalysis, SceneDesign
from deeptutor.agents.math_animator.scene_checks import validate_scene_source
from deeptutor.agents.math_animator.visual_templates import (
    build_visual_template_code,
    detect_visual_template,
    extract_expression,
)
from deeptutor.services.math_expr import expression_to_python_source

needs_manim = pytest.mark.skipif(
    importlib.util.find_spec("manim") is None or shutil.which("latex") is None,
    reason="manim or latex not installed",
)


def _design(title: str = "二次函数 y=x^2-2x-3") -> SceneDesign:
    return SceneDesign(
        title=title,
        steps=[
            AnimationStep(headline="画出图像", formula="y=x^2-2x-3", note="先看开口方向"),
            AnimationStep(headline="标出顶点", formula="(1, -4)", note="配方得顶点"),
            AnimationStep(headline="找出零点", formula="x=-1, 3", note="与 x 轴交点"),
        ],
    )


def test_extract_expression_handles_y_equals_and_bare_formula() -> None:
    assert extract_expression(["画 y=x^2-2x-3 的图像"]) == "x^2-2x-3"
    assert extract_expression(["求 x^2 在 x=1 处的切线"]) == "x^2"
    assert extract_expression(["一句没有公式的话"]) is None
    assert extract_expression(["y = __import__('os')"]) is None


def test_expression_to_python_source_is_whitelisted_math() -> None:
    assert expression_to_python_source("x^2-1") == "x ** 2 - 1"
    src = expression_to_python_source("2sin(x)+pi")
    assert "math.sin" in src and "math.pi" in src
    namespace: dict = {"math": math}
    exec(f"def f(x): return {src}", namespace)  # noqa: S102 — test the generated whitelist
    assert namespace["f"](math.pi / 6) == pytest.approx(1.0 + math.pi)


def test_detect_template_routes_curve_and_tangent() -> None:
    curve_req = "画出 y=x^2-2x-3 的函数图像，标出顶点和零点"
    tangent_req = "求曲线 y=x^2 在 x=1 处的切线斜率"
    assert detect_visual_template(user_input=curve_req, analysis=ConceptAnalysis(), design=_design()) == "function_curve"
    assert detect_visual_template(user_input=tangent_req, analysis=ConceptAnalysis(), design=_design()) == "tangent_secant"
    assert detect_visual_template(user_input="讲一下勾股定理", analysis=ConceptAnalysis(), design=SceneDesign()) is None


def test_curve_template_uses_exact_expression_and_key_points() -> None:
    result = build_visual_template_code(
        user_input="画出 y=x^2-2x-3 的函数图像，标出顶点和零点",
        analysis=ConceptAnalysis(),
        design=_design(),
    )
    assert result is not None
    code, rationale = result
    assert "function-curve" in rationale
    report = validate_scene_source(code)
    assert report.valid, report.errors
    assert "SEGMENTS = [" in code
    assert "[1.0, -4.0," in code  # vertex of x^2-2x-3
    assert "[-1.0, 0.0," in code
    assert "[3.0, 0.0," in code


def test_tangent_template_prefers_request_point_over_step_roots() -> None:
    result = build_visual_template_code(
        user_input="求曲线 y=x^2 在 x=1 处的切线斜率",
        analysis=ConceptAnalysis(),
        design=_design(),
    )
    assert result is not None
    code, rationale = result
    assert "tangent-secant" in rationale
    assert "x=1" in rationale
    assert "X0 = 1.0" in code
    # The curve expression comes from the request (x^2), not the design's other example.
    assert "return x ** 2" in code
    assert "TANGENT_SLOPE = 2.0" in code
    assert validate_scene_source(code).valid


def test_pipeline_prefers_visual_template_over_formula_template() -> None:
    from deeptutor.agents.math_animator.pipeline import MathAnimatorPipeline
    from deeptutor.agents.math_animator.request_config import MathAnimatorRequestConfig

    pipeline = MathAnimatorPipeline(api_key=None, base_url=None, api_version=None)
    generated = asyncio.run(
        pipeline.run_code_generation(
            user_input="画出 y=x^2-2x-3 的函数图像，标出顶点和零点",
            request_config=MathAnimatorRequestConfig(),
            analysis=ConceptAnalysis(),
            design=_design(),
        )
    )
    assert generated.is_template is True
    assert "function-curve" in generated.rationale
    assert "CurveTemplateError" not in generated.code
    assert "KEY_POINTS" in generated.code


def test_circle_area_template_builds_sector_dissection() -> None:
    result = build_visual_template_code(
        user_input="把圆拆成若干扇形，再拼成近似长方形，推出圆面积公式",
        analysis=ConceptAnalysis(),
        design=SceneDesign(),
    )
    assert result is not None
    code, rationale = result
    assert "circle-area" in rationale
    assert "Sector(" in code and "Transform(a, b)" in code
    assert "S = πr²" in code
    report = validate_scene_source(code)
    assert report.valid, report.errors


@needs_manim
def test_circle_area_template_passes_layout_probe() -> None:
    from deeptutor.agents.math_animator.layout_probe import geometry_review

    code, _ = build_visual_template_code(
        user_input="把圆拆成若干扇形，再拼成近似长方形，推出圆面积公式",
        analysis=ConceptAnalysis(),
        design=SceneDesign(),
    )
    review = asyncio.run(geometry_review(code))
    assert review is not None, "probe did not run"
    assert review.passed, review.summary


def test_motion_template_uses_parsed_parameters() -> None:
    result = build_visual_template_code(
        user_input="一个物体以 v = 3 m/s 做匀速直线运动，t = 4 s，画 s-t 图像",
        analysis=ConceptAnalysis(),
        design=SceneDesign(),
    )
    assert result is not None
    code, rationale = result
    assert "motion template" in rationale
    assert "V0 = 3.0" in code and "ACC = 0.0" in code and "DURATION = 4.0" in code
    assert "always_redraw" in code and "ValueTracker" in code
    report = validate_scene_source(code)
    assert report.valid, report.errors


@needs_manim
def test_motion_template_passes_layout_probe() -> None:
    from deeptutor.agents.math_animator.layout_probe import geometry_review

    code, _ = build_visual_template_code(
        user_input="一个物体以 v = 3 m/s 做匀速直线运动，t = 4 s，画 s-t 图像",
        analysis=ConceptAnalysis(),
        design=SceneDesign(),
    )
    review = asyncio.run(geometry_review(code))
    assert review is not None, "probe did not run"
    assert review.passed, review.summary


def test_complete_square_template_formats_signs_and_area_model() -> None:
    result = build_visual_template_code(
        user_input="用配方法说明 x^2-2x-3 = (x-1)^2-4",
        analysis=ConceptAnalysis(),
        design=SceneDesign(),
    )
    assert result is not None
    code, rationale = result
    assert "complete-square" in rationale
    assert "DEFAULT_FORMULA = 'x² - 2x - 3 = (x - 1)² - 4'" in code
    assert "Rectangle(" in code and "small" in code
    report = validate_scene_source(code)
    assert report.valid, report.errors


@needs_manim
def test_complete_square_template_passes_layout_probe() -> None:
    from deeptutor.agents.math_animator.layout_probe import geometry_review

    code, _ = build_visual_template_code(
        user_input="用配方法说明 x^2+6x+5 = (x+3)^2-4",
        analysis=ConceptAnalysis(),
        design=SceneDesign(),
    )
    review = asyncio.run(geometry_review(code))
    assert review is not None, "probe did not run"
    assert review.passed, review.summary


@needs_manim
def test_curve_template_passes_layout_probe() -> None:
    from deeptutor.agents.math_animator.layout_probe import geometry_review

    code, _ = build_visual_template_code(
        user_input="画出 y=x^2-2x-3 的函数图像，标出顶点和零点",
        analysis=ConceptAnalysis(),
        design=_design(),
    )
    review = asyncio.run(geometry_review(code))
    assert review is not None, "probe did not run"
    assert review.passed, review.summary


@needs_manim
def test_tangent_template_passes_layout_probe() -> None:
    from deeptutor.agents.math_animator.layout_probe import geometry_review

    code, _ = build_visual_template_code(
        user_input="求曲线 y=x^2 在 x=1 处的切线斜率",
        analysis=ConceptAnalysis(),
        design=_design(),
    )
    review = asyncio.run(geometry_review(code))
    assert review is not None, "probe did not run"
    assert review.passed, review.summary
