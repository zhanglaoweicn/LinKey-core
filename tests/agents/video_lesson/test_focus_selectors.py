"""Element-level focus selectors for solid / plot / force / circuit blocks."""

from __future__ import annotations

from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec

_SAY = "先看这个图里的关键元素。"


def _normalized(block: dict, element: str):
    spec = {
        "title": "测试课",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": _SAY}],
        "scenes": [
            {
                "voice": "s1",
                "frames": 180,
                "blocks": [block],
                "beats": [
                    {
                        "say": _SAY,
                        "reveal": [0],
                        "focus": {"block": 0, "element": element},
                    }
                ],
            }
        ],
    }
    normalized = normalize_lesson_spec(spec)
    assert normalized.spec is not None, [item.message for item in normalized.diagnostics]
    return normalized


def _focus_element(block: dict, element: str) -> str | None:
    normalized = _normalized(block, element)
    return normalized.spec["scenes"][0]["beats"][0].get("focusElement")


_SOLID = {
    "type": "solid",
    "points": [
        {"id": "A", "at": [0, 0, 0]},
        {"id": "B", "at": [2, 0, 0]},
        {"id": "C", "at": [0, 2, 0]},
        {"id": "D", "at": [0, 0, 2]},
    ],
    "edges": [
        {"from": "A", "to": "B"},
        {"from": "B", "to": "C"},
        {"from": "A", "to": "D"},
    ],
    "faces": [{"ids": ["A", "B", "C"]}],
    "targets": [{"from": "A", "to": "D", "label": "AD"}],
}

_PLOT = {
    "type": "plot",
    "xRange": [-2, 2],
    "series": [
        {"label": "y=x^2", "expression": "x^2"},
        {"label": "y=2x", "expression": "2x", "dashed": True},
    ],
}

_FORCE = {
    "type": "force",
    "surface": {"type": "incline", "angle": 30},
    "body": {"shape": "block", "label": "m"},
    "forces": [
        {"id": "G", "dir": "down", "mag": 10},
        {"id": "N", "dir": "normal", "mag": 8.66},
    ],
}

_CIRCUIT = {
    "type": "circuit",
    "parts": [
        {"kind": "battery", "id": "E", "voltage": 6, "x": 100, "y": 200},
        {"kind": "resistor", "label": "R1", "resistance": 2, "x": 300, "y": 200},
        {"kind": "wire", "points": [[126, 200], [274, 200]]},
    ],
}


def test_solid_element_selectors() -> None:
    assert _focus_element(_SOLID, "point:A") == "point:A"
    assert _focus_element(_SOLID, "edge:B-A") == "edge:A-B"
    assert _focus_element(_SOLID, "target:0") == "target:0"
    assert _focus_element(_SOLID, "face:0") == "face:0"
    assert _focus_element(_SOLID, "point:Z") is None
    assert _focus_element(_SOLID, "edge:A-C") is None


def test_plot_curve_selector() -> None:
    assert _focus_element(_PLOT, "curve:0") == "curve:0"
    assert _focus_element(_PLOT, "series:1") == "curve:1"
    assert _focus_element(_PLOT, "curve:5") is None


def test_force_selectors() -> None:
    assert _focus_element(_FORCE, "force:N") == "force:N"
    assert _focus_element(_FORCE, "body") == "body"
    assert _focus_element(_FORCE, "surface") == "surface"
    assert _focus_element(_FORCE, "force:X") is None


def test_circuit_selectors_match_id_or_unique_label() -> None:
    assert _focus_element(_CIRCUIT, "part:E") == "part:E"
    assert _focus_element(_CIRCUIT, "part:R1") == "part:R1"
    assert _focus_element(_CIRCUIT, "part:X") is None


def _draw_window(block: dict, element: str) -> list:
    from deeptutor.agents.video_lesson.beats import stamp_beats
    from deeptutor.agents.video_lesson.narration import Clip

    normalized = _normalized(block, element)
    spec = normalized.spec
    stamp_beats(
        spec,
        {"s1": Clip(text=_SAY, frames=180, captions=[], marks=[])},
    )
    target = spec["scenes"][0]["blocks"][0]
    assert isinstance(target.get("drawWindow"), list)
    assert target["drawWindow"][1] > target["drawWindow"][0]
    return target["drawWindow"]


def test_figure_blocks_get_draw_windows_for_staged_build() -> None:
    """solid / force / circuit are drawable: beats give each a drawWindow."""
    _draw_window(_SOLID, "edge:A-B")
    _draw_window(_FORCE, "force:N")
    # Circuit focus selector needs a valid element string for the beat.
    normalized = _normalized(_CIRCUIT, "part:E")
    from deeptutor.agents.video_lesson.beats import stamp_beats
    from deeptutor.agents.video_lesson.narration import Clip

    spec = normalized.spec
    stamp_beats(spec, {"s1": Clip(text=_SAY, frames=180, captions=[], marks=[])})
    window = spec["scenes"][0]["blocks"][0].get("drawWindow")
    assert isinstance(window, list)
    assert window[1] > window[0]
