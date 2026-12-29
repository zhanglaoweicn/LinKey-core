"""Cross-renderer regressions from the pre-beta lesson review."""
import json
import math

import pytest

from deeptutor.agents.video_lesson.lesson_spec import _normalize_plot_block
from deeptutor.agents.visualize.utils import validate_visualization
from deeptutor.agents.visualize.auto_route import analyze_question_route
from deeptutor.services.figure_math import align_geometry
from deeptutor.visualizers.diagrams import validate_plot_payload, validate_geometry_payload


def plot():
    return {"kind": "plot", "xRange": [-7, 7], "yRange": [-3, 7], "series": [
        {"label": "x²=8y", "expression": "x^2/8"},
        {"label": "直线", "expression": "3-x/2"},
        {"label": "准线", "expression": "-2", "dashed": True},
    ]}


def test_both_renderers_fit_both_real_intersections():
    ok, chat, error = validate_plot_payload(json.dumps(plot()))
    assert ok, error
    diagnostics = []
    video = _normalize_plot_block(plot(), "plot", diagnostics)
    assert not [d for d in diagnostics if d.severity == "error"]
    assert chat["crossings"] == video["crossings"]
    for result in (video, chat):
        assert result["chordLineIndex"] == 1
        for x, y in result["crossings"]:
            assert result["xRange"][0] < x < result["xRange"][1]
            assert result["yRange"][0] < y < result["yRange"][1]
            assert math.isclose(x*x, 8*y) and math.isclose(x+2*y, 6)
        first, second = result["crossings"]
        assert [(a+b)/2 for a,b in zip(first,second)] == pytest.approx([-2,4])
        assert result["series"][0]["points"][0][0] < first[0]


def test_no_invented_intersections_or_untrusted_points():
    data = plot()
    data["crossings"] = [[0,0], [1,1]]
    data["series"][1]["expression"] = "-10-x/2"
    ok, result, _ = validate_plot_payload(json.dumps(data))
    assert ok and "crossings" not in result


def test_wrong_curve_and_unverifiable_free_svg_rejected():
    data = plot()
    data["series"][0]["expression"] = "0"
    assert not validate_plot_payload(json.dumps(data))[0]
    svg = '<svg viewBox="0 0 400 300"><title>抛物线 x²=8y</title><path d="M0 0H20"/></svg>'
    ok, reason = validate_visualization(svg, "svg")
    assert not ok and "plot" in reason


def test_mirror_corrects_whole_construction_and_adjacent_subset_once():
    a = {"id":"A", "x":460, "y":380, "label":"A(2,-3)"}
    b = {"id":"B", "x":380, "y":60, "label":"B(0,5)"}
    m = {"id":"M", "x":420, "y":220, "label":"M(1,1)"}
    scenes = [{"blocks":[{"type":"geometry", "points":pts}]} for pts in
              ([a,b,m], [dict(a,label="A"),dict(b,label="B")])]
    assert len(align_geometry(scenes)) == 2
    for scene in scenes:
        p, q = scene["blocks"][0]["points"][:2]
        assert p["y"] < q["y"]
    assert not align_geometry(scenes)


def test_coordinate_mismatch_requires_repair():
    pts = [{"id":"A","at":[2,3],"label":"A(2,-3)"},{"id":"B","at":[0,-5],"label":"B(0,5)"}]
    assert not validate_geometry_payload(json.dumps({"kind":"geometry","points":pts}))[0]
    assert analyze_question_route("A(2,-3)，B(0,5)，求垂直平分线").visualizer == "geometry"
