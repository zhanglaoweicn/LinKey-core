"""Self-built diagram spec validators: geometry / force / plot / bar / venn."""

from __future__ import annotations

import json

import pytest

from deeptutor.visualizers.builtin import core_visualizers
from deeptutor.visualizers.diagrams import (
    validate_bar_payload,
    validate_force_payload,
    validate_geometry_payload,
    validate_plot_payload,
    validate_table_payload,
    validate_venn_payload,
)


def test_new_diagram_visualizers_are_registered() -> None:
    ids = {plugin.manifest.id for plugin in core_visualizers()}
    assert {"geometry", "force", "plot", "bar", "venn", "table"} <= ids


def test_table_validator_accepts_truth_table_and_rejects_malformed_grid() -> None:
    table = {
        "kind": "table",
        "headers": ["p", "q", "p→q"],
        "rows": [["真", "真", "真"], ["真", "假", "假"], ["假", "真", "真"]],
        "highlightCol": 2,
    }
    assert validate_table_payload(json.dumps(table))[0] is True
    bad_row = {**table, "rows": [["真", "真"], ["假", "真", "假"]]}
    assert validate_table_payload(json.dumps(bad_row))[0] is False
    bad_highlight = {**table, "highlightCol": 9}
    assert validate_table_payload(json.dumps(bad_highlight))[0] is False


def test_geometry_accepts_valid_checks_and_rejects_wrong_coordinates() -> None:
    valid = {
        "kind": "geometry",
        "points": [{"id": "A", "at": [0, 0]}, {"id": "B", "at": [3, 0]}, {"id": "C", "at": [0, 4]}],
        "segments": [{"from": "A", "to": "B"}, {"from": "A", "to": "C"}, {"from": "B", "to": "C"}],
        "angles": [{"vertex": "A", "from": "B", "to": "C", "right": True}],
        "checks": [
            {"kind": "perpendicular", "a": ["A", "B"], "b": ["A", "C"]},
            {"kind": "length", "edge": ["B", "C"], "equals": 5},
        ],
    }
    ok, data, error = validate_geometry_payload(json.dumps(valid))
    assert ok is True, error
    assert data["points"][0]["id"] == "A"

    wrong = {**valid, "points": [{"id": "A", "at": [0, 0]}, {"id": "B", "at": [3, 0]}, {"id": "C", "at": [1, 4]}]}
    ok, _, error = validate_geometry_payload(json.dumps(wrong))
    assert ok is False
    assert "perpendicular" in error or "length" in error


def test_force_accepts_balanced_incline_and_rejects_bad_equilibrium() -> None:
    valid = {
        "kind": "force",
        "surface": {"type": "incline", "angle": 30},
        "body": {"shape": "block", "label": "m"},
        "forces": [
            {"id": "G", "dir": "down", "mag": 10},
            {"id": "N", "dir": "normal", "mag": 8.66, "origin": "contact"},
            {"id": "f", "dir": "alongUp", "mag": 5},
        ],
        "checks": [
            {"kind": "equilibrium"},
            {"kind": "angle", "a": "N", "b": "f", "deg": 90},
        ],
    }
    ok, _, error = validate_force_payload(json.dumps(valid))
    assert ok is True, error

    wrong = {**valid, "forces": [{**f, "mag": 10 if f["id"] == "f" else f["mag"]} for f in valid["forces"]]}
    ok, _, error = validate_force_payload(json.dumps(wrong))
    assert ok is False
    assert "equilibrium" in error


def test_plot_bar_venn_validators() -> None:
    plot = {
        "kind": "plot",
        "xRange": [-2, 2],
        "series": [{"label": "y=x^2", "points": [[-2, 4], [-1, 1], [0, 0], [1, 1], [2, 4]]}],
    }
    assert validate_plot_payload(json.dumps(plot))[0] is True

    expr_plot = {
        "kind": "plot",
        "xRange": [-2, 2],
        "series": [{"label": "y=x^2", "expression": "x^2"}],
    }
    ok, data, error = validate_plot_payload(json.dumps(expr_plot))
    assert ok is True, error
    points = data["series"][0]["points"]
    assert len(points) >= 5
    assert points[0][0] == pytest.approx(-2)
    assert points[-1][0] == pytest.approx(2)
    assert all(y == pytest.approx(x * x, abs=1e-3) for x, y in points)

    bad_expr = {
        "kind": "plot",
        "xRange": [-2, 2],
        "series": [{"label": "y=?", "expression": "y+1"}],
    }
    ok, _data, error = validate_plot_payload(json.dumps(bad_expr))
    assert ok is False
    assert "expression is invalid" in error

    empty_expr = {
        "kind": "plot",
        "xRange": [-4, -1],
        "series": [{"label": "y=sqrt(x)", "expression": "sqrt(x)"}],
    }
    ok, _data, error = validate_plot_payload(json.dumps(empty_expr))
    assert ok is False
    assert "no real values" in error

    bar = {
        "kind": "bar",
        "rows": [
            {"label": "小明", "segments": [{"count": 1}]},
            {"label": "小刚", "segments": [{"count": 3}], "total": "?"},
        ],
        "braces": [{"from": 0, "to": 1, "label": "3 倍"}],
    }
    assert validate_bar_payload(json.dumps(bar))[0] is True
    bad_bar = {**bar, "braces": [{"from": 0, "to": 9, "label": "3 倍"}]}
    assert validate_bar_payload(json.dumps(bad_bar))[0] is False

    venn = {"kind": "venn", "circles": ["A", "B"], "regions": {"a": "1,3", "b": "2", "ab": "0"}}
    assert validate_venn_payload(json.dumps(venn))[0] is True
    assert validate_venn_payload(json.dumps({**venn, "regions": {"abc": "x"}}))[0] is False
