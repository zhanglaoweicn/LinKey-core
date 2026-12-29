"""scene3d visualizer payload validation — the geometry trust gate."""

from __future__ import annotations

import json

from deeptutor.visualizers.builtin import core_visualizers
from deeptutor.visualizers.scene3d import validate_scene3d_payload


def _cube_spec() -> dict:
    """Unit cube with corner A at origin; AC is the face diagonal (√2)."""
    return {
        "kind": "scene3d",
        "title": "Unit cube",
        "points": [
            {"id": "A", "at": [0, 0, 0]},
            {"id": "B", "at": [1, 0, 0]},
            {"id": "C", "at": [1, 1, 0]},
            {"id": "D", "at": [0, 1, 0]},
            {"id": "A1", "at": [0, 0, 1]},
            {"id": "B1", "at": [1, 0, 1]},
            {"id": "C1", "at": [1, 1, 1]},
            {"id": "D1", "at": [0, 1, 1]},
        ],
        "edges": [
            {"from": "A", "to": "B"},
            {"from": "B", "to": "C"},
            {"from": "C", "to": "D"},
            {"from": "D", "to": "A"},
            {"from": "A1", "to": "B1"},
            {"from": "B1", "to": "C1"},
            {"from": "C1", "to": "D1"},
            {"from": "D1", "to": "A1"},
            {"from": "A", "to": "A1"},
            {"from": "B", "to": "B1"},
            {"from": "C", "to": "C1"},
            {"from": "D", "to": "D1"},
            {"from": "C", "to": "C1", "style": "dashed"},
        ],
        "faces": [
            {"ids": ["A", "B", "C", "D"], "opacity": 0.16},
            {"ids": ["A1", "B1", "C1", "D1"]},
        ],
        "targets": [{"from": "A", "to": "C1", "label": "AC1 = ?"}],
        "view": {"yaw": -32, "pitch": 18, "zoom": 1},
        "checks": [
            {"kind": "length", "edge": ["A", "B"], "equals": 1},
            {"kind": "length", "edge": ["A", "C1"], "equals": 1.732},
            {"kind": "ratio", "path": ["A", "B"], "of": ["A", "D"], "ratio": 1},
            {"kind": "angle", "vertex": "A", "from": "B", "to": "D", "deg": 90},
            {"kind": "dot", "a": ["A", "B"], "b": ["B", "C"], "equals": 0},
        ],
        "caption": "A unit cube with the space diagonal highlighted.",
    }


def test_scene3d_validator_accepts_a_consistent_spec() -> None:
    ok, data, error = validate_scene3d_payload(json.dumps(_cube_spec()))
    assert ok, error
    assert data["kind"] == "scene3d"
    assert data["points"][0]["id"] == "A"


def test_scene3d_validator_is_registered_as_core() -> None:
    ids = {plugin.manifest.id for plugin in core_visualizers()}
    assert "scene3d" in ids


def test_scene3d_validator_rejects_coordinates_that_fail_their_own_checks() -> None:
    spec = _cube_spec()
    # Claim AB = 1 but place B at 2 units away — the classic confident wrong figure.
    spec["points"][1]["at"] = [2, 0, 0]
    ok, _, error = validate_scene3d_payload(json.dumps(spec))
    assert not ok
    assert "recompute" in error or "check[0]" in error


def test_scene3d_validator_rejects_angle_lies() -> None:
    spec = _cube_spec()
    spec["checks"] = [{"kind": "angle", "vertex": "A", "from": "B", "to": "C", "deg": 90}]
    ok, _, error = validate_scene3d_payload(json.dumps(spec))
    assert not ok  # ∠ABC... vertex A with B,C: 45°, claimed 90°


def test_scene3d_validator_requires_scene3d_kind_and_strict_json() -> None:
    ok, _, _ = validate_scene3d_payload("not json")
    assert not ok
    ok, _, error = validate_scene3d_payload(json.dumps({"kind": "bar", "points": []}))
    assert not ok and "scene3d" in error


def test_scene3d_validator_rejects_dangling_edge_references() -> None:
    spec = _cube_spec()
    spec["edges"] = [{"from": "A", "to": "Z"}]
    ok, _, error = validate_scene3d_payload(json.dumps(spec))
    assert not ok and "does not exist" in error


def test_scene3d_validator_accepts_name_alias_for_points() -> None:
    spec = _cube_spec()
    for point in spec["points"]:
        point["name"] = point.pop("id")
    spec["edges"] = [{"from": "A", "to": "B"}]
    spec["faces"] = []
    spec["targets"] = []
    spec["checks"] = [{"kind": "length", "edge": ["A", "B"], "equals": 1}]
    ok, data, error = validate_scene3d_payload(json.dumps(spec))
    assert ok, error
    assert data["points"][0]["name"] == "A"
