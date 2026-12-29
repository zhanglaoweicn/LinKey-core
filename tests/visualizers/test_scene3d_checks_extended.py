"""Extended Scene3D checks: parallel / perpendicular / coplanar."""

from __future__ import annotations

import json

from deeptutor.visualizers.scene3d import validate_scene3d_payload


def _spec(checks: list[dict]) -> dict:
    return {
        "kind": "scene3d",
        "points": [
            {"id": "A", "at": [0, 0, 0]},
            {"id": "B", "at": [1, 0, 0]},
            {"id": "C", "at": [1, 1, 0]},
            {"id": "D", "at": [0, 1, 0]},
            {"id": "E", "at": [0, 0, 1]},
            {"id": "M", "at": [0.5, 0, 0]},
            {"id": "Q", "at": [0.25, 0, 0]},
        ],
        "edges": [
            {"from": "A", "to": "B"},
            {"from": "B", "to": "C"},
            {"from": "C", "to": "D"},
            {"from": "D", "to": "A"},
            {"from": "A", "to": "E"},
        ],
        "checks": checks,
    }


def _ok(checks: list[dict]) -> tuple[bool, str]:
    ok, _, error = validate_scene3d_payload(json.dumps(_spec(checks)))
    return ok, error


def test_parallel_perpendicular_and_coplanar_pass_for_a_square_base() -> None:
    ok, error = _ok(
        [
            {"kind": "parallel", "a": ["A", "B"], "b": ["D", "C"]},
            {"kind": "perpendicular", "a": ["A", "B"], "b": ["A", "D"]},
            {"kind": "coplanar", "points": ["A", "B", "C", "D"]},
        ]
    )
    assert ok, error


def test_parallel_rejects_crossing_directions() -> None:
    ok, error = _ok([{"kind": "parallel", "a": ["A", "B"], "b": ["B", "C"]}])
    assert not ok
    assert "parallel" in error


def test_perpendicular_rejects_oblique_lines() -> None:
    ok, error = _ok([{"kind": "perpendicular", "a": ["A", "B"], "b": ["A", "C"]}])
    assert not ok
    assert "perpendicular" in error


def test_coplanar_rejects_a_point_above_the_plane() -> None:
    ok, error = _ok([{"kind": "coplanar", "points": ["A", "B", "C", "E"]}])
    assert not ok
    assert "coplanar" in error


def test_extended_checks_require_valid_references() -> None:
    ok, error = _ok([{"kind": "parallel", "a": ["A", "Z"], "b": ["D", "C"]}])
    assert not ok and "missing point" in error
    ok, error = _ok([{"kind": "coplanar", "points": ["A", "B", "C"]}])
    assert not ok and "coplanar needs" in error


def test_cross_section_validates_plane_points() -> None:
    spec = _spec([])
    spec["crossSection"] = {"plane": ["A", "B", "C"], "label": "截面"}
    ok, data, error = validate_scene3d_payload(json.dumps(spec))
    assert ok, error
    assert data["crossSection"]["label"] == "截面"

    spec["crossSection"] = {"plane": ["A", "A", "C"]}
    ok, _, error = validate_scene3d_payload(json.dumps(spec))
    assert not ok and "distinct" in error

    spec["crossSection"] = {"plane": ["A", "B", "Z"]}
    ok, _, error = validate_scene3d_payload(json.dumps(spec))
    assert not ok and "existing" in error

    # A, B and a collinear point M (midpoint of AB) cannot define a plane.
    spec["crossSection"] = {"plane": ["A", "B", "M"]}
    ok, _, error = validate_scene3d_payload(json.dumps(spec))
    assert not ok and "collinear" in error


def test_midpoint_and_on_segment_checks() -> None:
    ok, error = _ok(
        [
            {"kind": "midpoint", "point": "M", "edge": ["A", "B"]},
            {"kind": "on_segment", "point": "Q", "edge": ["A", "B"], "ratio": 0.25},
        ]
    )
    assert ok, error


def test_midpoint_and_on_segment_reject_wrong_points() -> None:
    ok, error = _ok([{"kind": "midpoint", "point": "Q", "edge": ["A", "B"]}])
    assert not ok and "midpoint" in error
    ok, error = _ok(
        [{"kind": "on_segment", "point": "E", "edge": ["A", "B"], "ratio": 0.5}]
    )
    assert not ok and "on_segment" in error
    ok, error = _ok(
        [{"kind": "on_segment", "point": "Q", "edge": ["A", "B"], "ratio": 2}]
    )
    assert not ok and "between 0 and 1" in error
