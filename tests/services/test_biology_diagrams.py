"""Regression tests for the scanned biology exercise path."""
from deeptutor.services.biology_diagrams import counts, practice, render, topic
from deeptutor.visualizers.registry import get_visualizer_registry


def test_diagram_controls_and_svg_attributes():
    plugin = get_visualizer_registry().get("html")
    for question in ("水通道与水的自由扩散", "6n=42 有丝分裂后期"):
        html = render(question)[0]
        ok, _, error = plugin.validate_payload(html)
        assert ok, error
        assert 'id="reset"' in html


def test_counts_from_scan_and_guardrails():
    assert counts("6n＝42 有丝分裂后期") == (6, 42)
    assert not counts("6n=41 有丝分裂后期")
    assert not counts("2n=12 减数分裂后期")
    assert not topic("植物吸收水")


def test_missing_checkpoint_only():
    scenes = [{}, {}, {}]
    practice("6n=42 有丝分裂后期", scenes)
    check = scenes[1]["checkpoint"]
    assert check["options"][check["answer"]] == "84"
    practice("水通道与水的自由扩散", scenes)
    assert scenes[1]["checkpoint"] == check
