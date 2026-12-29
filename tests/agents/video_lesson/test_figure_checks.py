"""Deterministic checks for geometry / solid / plot lesson figures."""

from __future__ import annotations

import pytest

from deeptutor.agents.video_lesson.content_check import check_content
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.science_check import (
    check_geometry_blocks,
    check_plot_blocks,
    check_solid_blocks,
)
from deeptutor.services.math_expr import (
    ExpressionError,
    evaluate_expression,
    sample_curve,
)


def _spec(block: dict) -> dict:
    return {
        "title": "测试课",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": "先看这个图。"}],
        "scenes": [
            {
                "voice": "s1",
                "frames": 180,
                "blocks": [block],
                "beats": [{"say": "先看这个图。", "reveal": [0]}],
            }
        ],
    }


def _normalized(block: dict) -> tuple[dict, object]:
    normalized = normalize_lesson_spec(_spec(block))
    assert normalized.spec is not None
    return normalized.spec, normalized


def _codes(spec: dict) -> list[str]:
    return [item["code"] for item in check_content(spec)]


# ───────────────────────────────────────────── expression evaluator


def test_expression_evaluator_handles_school_notation() -> None:
    assert evaluate_expression("x^2-2x-3", 3) == pytest.approx(0.0)
    assert evaluate_expression("2(x+1)", 2) == pytest.approx(6.0)
    assert evaluate_expression("2sin(pi/2)", 0) == pytest.approx(2.0)
    assert evaluate_expression("x² - 1", 3) == pytest.approx(8.0)
    assert evaluate_expression("sqrt(x)", 9) == pytest.approx(3.0)
    assert evaluate_expression("x + 1e-3", 0) == pytest.approx(0.001)


def test_expression_evaluator_rejects_unsafe_input() -> None:
    with pytest.raises(ExpressionError):
        evaluate_expression("__import__('os').system('echo hi')", 0)
    with pytest.raises(ExpressionError):
        evaluate_expression("y + 1", 0)
    with pytest.raises(ExpressionError):
        evaluate_expression("x ** 999", 2)


def test_sample_curve_splits_undefined_points_and_asymptotes() -> None:
    segments = sample_curve("1/x", -2, 2, samples=81)
    assert len(segments) == 2
    assert all(all(point[0] < 0 for point in segment) for segment in segments[:1])
    assert all(all(point[0] > 0 for point in segment) for segment in segments[1:])
    # Even sample counts skip x=0 exactly; the asymptote must still split.
    even_segments = sample_curve("1/x", -1, 1, samples=60)
    assert len(even_segments) == 2
    assert all(all(point[0] < 0 for point in segment) for segment in even_segments[:1])
    assert all(all(point[0] > 0 for point in segment) for segment in even_segments[1:])
    root_segments = sample_curve("sqrt(x)", -1, 4, samples=41)
    assert len(root_segments) == 1
    assert all(point[0] >= 0 for point in root_segments[0])
    assert all(point[1] >= 0 for point in root_segments[0])


# ───────────────────────────────────────────── geometry block


_GEOMETRY_OK = {
    "type": "geometry",
    "points": [
        {"id": "A", "x": 100, "y": 300},
        {"id": "B", "x": 400, "y": 300},
        {"id": "C", "x": 100, "y": 100},
    ],
    "segments": [
        {"from": "A", "to": "B"},
        {"from": "A", "to": "C"},
        {"from": "B", "to": "C"},
    ],
    "checks": [
        {"kind": "length", "edge": ["A", "B"], "equals": 300},
        {"kind": "perpendicular", "a": ["A", "B"], "b": ["A", "C"]},
    ],
}


def test_geometry_checks_are_preserved_and_verified() -> None:
    spec, _ = _normalized(_GEOMETRY_OK)
    block = spec["scenes"][0]["blocks"][0]
    assert block["type"] == "geometry"
    assert block["checks"] == _GEOMETRY_OK["checks"]
    assert _codes(spec) == []
    assert check_geometry_blocks(spec) == []


def test_geometry_contradiction_is_flagged_with_actual_value() -> None:
    bad = {
        **_GEOMETRY_OK,
        "checks": [{"kind": "length", "edge": ["A", "B"], "equals": 400}],
    }
    spec, _ = _normalized(bad)
    diagnostics = check_geometry_blocks(spec)
    assert [item["code"] for item in diagnostics] == ["geometry-invalid"]
    assert "expected 400" in diagnostics[0]["message"]


# ───────────────────────────────────────────── solid block


_SOLID_OK = {
    "type": "solid",
    "points": [
        {"id": "A", "at": [0, 0, 0]},
        {"id": "B", "at": [2, 0, 0]},
        {"id": "C", "at": [0, 2, 0]},
        {"id": "D", "at": [0, 0, 2]},
    ],
    "edges": [
        {"from": "A", "to": "B"},
        {"from": "A", "to": "C"},
        {"from": "A", "to": "D"},
    ],
    "checks": [
        {"kind": "length", "edge": ["A", "B"], "equals": 2},
        {"kind": "perpendicular", "a": ["A", "B"], "b": ["A", "C"]},
        {"kind": "dot", "a": ["A", "B"], "b": ["A", "D"], "equals": 0},
    ],
}


def test_solid_checks_are_preserved_and_verified() -> None:
    spec, _ = _normalized(_SOLID_OK)
    block = spec["scenes"][0]["blocks"][0]
    assert block["type"] == "solid"
    assert block["checks"] == _SOLID_OK["checks"]
    assert _codes(spec) == []
    assert check_solid_blocks(spec) == []


def test_solid_contradiction_is_flagged() -> None:
    bad = {
        **_SOLID_OK,
        "checks": [{"kind": "length", "edge": ["A", "B"], "equals": 5}],
    }
    spec, _ = _normalized(bad)
    diagnostics = check_solid_blocks(spec)
    assert [item["code"] for item in diagnostics] == ["solid-invalid"]
    assert "expected 5" in diagnostics[0]["message"]


def test_solid_axes_is_preserved_and_verified() -> None:
    block = {**_SOLID_OK, "axes": {"origin": "A", "length": 3, "labels": ["x", "y", "z"], "ticks": 2}}
    spec, _ = _normalized(block)
    normalized = spec["scenes"][0]["blocks"][0]
    assert normalized["axes"] == {"origin": "A", "length": 3.0, "labels": ["x", "y", "z"], "ticks": 2}
    assert check_solid_blocks(spec) == []

    bad = {**_SOLID_OK, "axes": {"origin": "Z", "length": 3}}
    spec, normalized = _normalized(bad)
    assert "axes" not in spec["scenes"][0]["blocks"][0]
    assert "solid-axes-dropped" in [item.code for item in normalized.diagnostics]


def test_solid_auto_hidden_flag_is_preserved_only_when_true() -> None:
    spec, _ = _normalized({**_SOLID_OK, "autoHidden": True})
    assert spec["scenes"][0]["blocks"][0].get("autoHidden") is True
    spec, _ = _normalized({**_SOLID_OK, "autoHidden": False})
    assert "autoHidden" not in spec["scenes"][0]["blocks"][0]


def test_solid_cross_section_is_preserved_and_verified() -> None:
    block = {
        **_SOLID_OK,
        "faces": [
            {"ids": ["A", "B", "C"]},
            {"ids": ["A", "B", "D"]},
        ],
        "crossSection": {"plane": ["A", "B", "C"], "label": "截面"},
    }
    spec, _ = _normalized(block)
    normalized = spec["scenes"][0]["blocks"][0]
    assert normalized["crossSection"] == {"plane": ["A", "B", "C"], "label": "截面"}
    assert check_solid_blocks(spec) == []

    bad_plane = {
        **_SOLID_OK,
        "crossSection": {"plane": ["A", "B", "Z"]},
    }
    spec, normalized = _normalized(bad_plane)
    assert "crossSection" not in spec["scenes"][0]["blocks"][0]
    assert "solid-cross-section-dropped" in [item.code for item in normalized.diagnostics]

    collinear = {
        "type": "solid",
        "points": [
            {"id": "A", "at": [0, 0, 0]},
            {"id": "B", "at": [1, 0, 0]},
            {"id": "C", "at": [2, 0, 0]},
        ],
        "edges": [{"from": "A", "to": "B"}, {"from": "B", "to": "C"}],
        "crossSection": {"plane": ["A", "B", "C"]},
    }
    spec, _ = _normalized(collinear)
    diagnostics = check_solid_blocks(spec)
    assert [item["code"] for item in diagnostics] == ["solid-invalid"]
    assert "collinear" in diagnostics[0]["message"]


# ───────────────────────────────────────────── plot block


def test_plot_expression_is_sampled_deterministically() -> None:
    spec, _ = _normalized(
        {
            "type": "plot",
            "title": "抛物线",
            "xRange": [-2, 4],
            "series": [{"label": "y=x²-2x-3", "expression": "x^2-2x-3"}],
        }
    )
    block = spec["scenes"][0]["blocks"][0]
    assert block["type"] == "plot"
    assert block["series"][0]["expression"] == "x^2-2x-3"
    points = block["series"][0]["points"]
    assert len(points) >= 2
    assert points[0][0] == pytest.approx(-2)
    assert points[-1][0] == pytest.approx(4)
    for x, y in points:
        assert y == pytest.approx(x * x - 2 * x - 3, abs=1e-3)
    assert _codes(spec) == []
    assert check_plot_blocks(spec) == []


def test_plot_expression_splits_asymptote_into_segments() -> None:
    spec, _ = _normalized(
        {
            "type": "plot",
            "title": "反比例",
            "xRange": [-2, 2],
            "series": [{"label": "y=1/x", "expression": "1/x"}],
        }
    )
    block = spec["scenes"][0]["blocks"][0]
    segments = block["series"]
    assert len(segments) == 2
    assert segments[0]["label"] == segments[1]["label"] == "y=1/x"
    assert all(point[0] < 0 for point in segments[0]["points"])
    assert all(point[0] > 0 for point in segments[1]["points"])
    assert check_plot_blocks(spec) == []


def test_plot_invalid_expression_reports_error() -> None:
    normalized = normalize_lesson_spec(
        _spec(
            {
                "type": "plot",
                "title": "坏曲线",
                "xRange": [-2, 2],
                "series": [{"label": "y=?", "expression": "y+1"}],
            }
        )
    )
    # Without usable points the block is dropped, but the normalizer records
    # the exact expression error for the repair feedback.
    assert normalized.spec is None
    codes = [item.code for item in normalized.diagnostics]
    assert "plot-expression-invalid" in codes
    assert any("could not be evaluated" in item.message for item in normalized.diagnostics)


def test_plot_points_mismatch_uses_expression_and_reports_error() -> None:
    spec, normalized = _normalized(
        {
            "type": "plot",
            "title": "抛物线",
            "xRange": [-2, 2],
            "series": [
                {
                    "label": "y=x²",
                    "expression": "x^2",
                    "points": [[-2, 999], [2, 999]],
                }
            ],
        }
    )
    block = spec["scenes"][0]["blocks"][0]
    for x, y in block["series"][0]["points"]:
        assert y == pytest.approx(x * x, abs=1e-3)
    assert "plot-points-mismatch" in [item.code for item in normalized.diagnostics]
    assert check_plot_blocks(spec) == []
