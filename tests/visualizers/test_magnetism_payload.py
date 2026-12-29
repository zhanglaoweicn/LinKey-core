"""Structured magnetism / electromagnetic induction payload tests."""

from __future__ import annotations

import json

from deeptutor.visualizers.magnetism import validate_magnetism_payload


def _payload(**over):
    data = {
        "kind": "magnetism",
        "scene": "moving_rod",
        "B": 0.5,
        "length": 0.4,
        "speed": 1.2,
        "resistance": 2,
        "field_direction": "into",
        "velocity": "right",
        "checks": [{"kind": "emf", "equals": 0.24}, {"kind": "current", "equals": 0.12}],
    }
    data.update(over)
    return json.dumps(data, ensure_ascii=False)


def test_moving_rod_validator_computes_emf_and_current() -> None:
    ok, data, error = validate_magnetism_payload(_payload())
    assert ok, error
    assert data["computed"]["emf"] == 0.24
    assert data["computed"]["current"] == 0.12


def test_moving_rod_rejects_wrong_check() -> None:
    ok, data, error = validate_magnetism_payload(_payload(checks=[{"kind": "emf", "equals": 0.5}]))
    assert ok is False
    assert "emf" in error


def test_straight_wire_and_solenoid_validate() -> None:
    for scene in ("straight_wire", "bar_magnet", "solenoid"):
        data = {"kind": "magnetism", "scene": scene}
        if scene in ("straight_wire", "solenoid"):
            data.update({"current": 2, "turns": 10})
        ok, parsed, error = validate_magnetism_payload(json.dumps(data))
        assert ok, f"{scene}: {error}"
        assert parsed["scene"] == scene


def test_coil_validator_computes_faraday_law() -> None:
    raw = json.dumps({
        "kind": "magnetism",
        "scene": "coil",
        "area": 0.02,
        "turns": 20,
        "rate": 0.5,
        "resistance": 2,
        "checks": [{"kind": "emf", "equals": 0.2}],
    })
    ok, data, error = validate_magnetism_payload(raw)
    assert ok, error
    assert data["computed"]["emf"] == 0.2
    assert data["computed"]["current"] == 0.1


def test_probes_and_bad_scene_are_guarded() -> None:
    ok, _, error = validate_magnetism_payload(_payload(probes=[{"at": [2, 0], "label": "P"}]))
    assert ok is False
    assert "[-1.5, 1.5]" in error
    ok, _, error = validate_magnetism_payload(_payload(scene="unknown"))
    assert ok is False
    assert "scene must be" in error
