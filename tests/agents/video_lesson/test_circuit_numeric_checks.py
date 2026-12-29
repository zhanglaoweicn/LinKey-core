"""Circuit numerical checks: series/parallel Ohm's law via nodal analysis."""

from __future__ import annotations

import json

from deeptutor.agents.video_lesson.content_check import check_content
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.visualizers.circuit import validate_circuit_payload


def _spec(block: dict) -> dict:
    return {
        "title": "电路数值检查",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": "第一句。第二句。"}],
        "scenes": [
            {"voice": "s1", "frames": 240, "heading": "电路", "blocks": [block]}
        ],
    }


def _series(checks: list[dict] | None = None, **extra: object) -> dict:
    block = {
        "type": "circuit",
        "parts": [
            {"kind": "battery", "id": "E", "voltage": 6, "x": 100, "y": 200},
            {"kind": "resistor", "id": "R1", "resistance": 2, "x": 300, "y": 200},
            {"kind": "resistor", "id": "R2", "resistance": 4, "x": 500, "y": 200},
            {"kind": "wire", "points": [[126, 200], [274, 200]]},
            {"kind": "wire", "points": [[326, 200], [474, 200]]},
            {"kind": "wire", "points": [[526, 200], [526, 300], [74, 300], [74, 200]]},
        ],
    }
    if checks is not None:
        block["checks"] = checks
    block.update(extra)
    return block


def _parallel(checks: list[dict] | None = None) -> dict:
    block = {
        "type": "circuit",
        "parts": [
            {"kind": "battery", "id": "E", "voltage": 6, "x": 80, "y": 210, "rot": 90},
            {"kind": "resistor", "id": "R1", "resistance": 2, "x": 300, "y": 210, "rot": 90},
            {"kind": "resistor", "id": "R2", "resistance": 3, "x": 460, "y": 210, "rot": 90},
            {"kind": "wire", "points": [[80, 184], [300, 184], [460, 184]]},
            {"kind": "wire", "points": [[80, 236], [300, 236], [460, 236]]},
        ],
    }
    if checks is not None:
        block["checks"] = checks
    return block


def _codes(block: dict) -> list[str]:
    spec = normalize_lesson_spec(_spec(block)).spec
    assert spec is not None
    return [item["code"] for item in check_content(spec)]


def test_normalize_preserves_circuit_values_and_checks():
    block = _series(
        [
            {"kind": "total_current", "value": 1},
            {"kind": "voltage", "target": "R1", "value": 2},
        ]
    )
    normalized = normalize_lesson_spec(_spec(block))
    assert normalized.spec is not None
    out = normalized.spec["scenes"][0]["blocks"][0]
    assert out["parts"][0]["id"] == "E"
    assert out["parts"][0]["voltage"] == 6
    assert out["parts"][1]["resistance"] == 2
    assert out["checks"][0] == {"kind": "current", "value": 1}
    assert out["checks"][1] == {"kind": "voltage", "target": "R1", "value": 2}


def test_series_circuit_checks_pass():
    checks = [
        {"kind": "total_resistance", "value": 6},
        {"kind": "current", "value": 1},
        {"kind": "branch_current", "target": "R1", "value": 1},
        {"kind": "branch_current", "target": "R2", "value": 1},
        {"kind": "voltage", "target": "R1", "value": 2},
        {"kind": "voltage", "target": "R2", "value": 4},
        {"kind": "voltage", "target": "E", "value": 6},
    ]
    assert _codes(_series(checks)) == []


def test_parallel_circuit_checks_pass():
    checks = [
        {"kind": "total_resistance", "value": 1.2},
        {"kind": "current", "value": 5},
        {"kind": "branch_current", "target": "R1", "value": 3},
        {"kind": "branch_current", "target": "R2", "value": 2},
        {"kind": "voltage", "target": "R1", "value": 6},
        {"kind": "voltage", "target": "R2", "value": 6},
    ]
    assert _codes(_parallel(checks)) == []


def test_wrong_circuit_check_is_rejected_with_actual_value():
    block = _series([{"kind": "current", "value": 0.5}])
    spec = normalize_lesson_spec(_spec(block)).spec
    assert spec is not None
    diagnostics = check_content(spec)
    assert [item["code"] for item in diagnostics] == ["circuit-invalid"]
    message = diagnostics[0]["message"]
    assert "circuit gives 1 A" in message and "expected 0.5 A" in message


def test_circuit_check_requires_component_values():
    block = _series([{"kind": "current", "value": 1}])
    block["parts"][1].pop("resistance")
    spec = normalize_lesson_spec(_spec(block)).spec
    assert spec is not None
    diagnostics = check_content(spec)
    assert [item["code"] for item in diagnostics] == ["circuit-invalid"]
    assert "resistance" in diagnostics[0]["message"]


def test_meter_targets_and_tolerance():
    # Insert an ammeter in series and a voltmeter across R1.
    parts = [
        {"kind": "battery", "id": "E", "voltage": 6, "x": 100, "y": 200},
        {"kind": "meter", "id": "A1", "meter": "A", "x": 300, "y": 200},
        {"kind": "resistor", "id": "R1", "resistance": 3, "x": 500, "y": 200},
        {"kind": "meter", "id": "V1", "meter": "V", "x": 500, "y": 100},
        {"kind": "wire", "points": [[126, 200], [274, 200]]},
        {"kind": "wire", "points": [[326, 200], [474, 200]]},
        {"kind": "wire", "points": [[526, 200], [526, 300], [74, 300], [74, 200]]},
        # voltmeter leads land on R1's terminals
        {"kind": "wire", "points": [[474, 100], [474, 200]]},
        {"kind": "wire", "points": [[526, 100], [526, 200]]},
    ]
    # Rotate V1 so its terminals are horizontal at 474 and 526.
    parts[3]["x"] = 500
    parts[3]["y"] = 100
    block = {
        "type": "circuit",
        "parts": parts,
        "checks": [
            {"kind": "branch_current", "target": "A1", "value": 2},
            {"kind": "voltage", "target": "V1", "value": 6},
            {"kind": "total_resistance", "value": 3},
        ],
    }
    # A horizontal meter spans x±26; its terminals are at 474/526 on y=100.
    normalized = normalize_lesson_spec(_spec(block))
    assert normalized.spec is not None
    normalized_checks = normalized.spec["scenes"][0]["blocks"][0].get("checks", [])
    check_payload = {
        "kind": "circuit",
        "parts": normalized.spec["scenes"][0]["blocks"][0]["parts"],
        "checks": normalized_checks,
    }
    ok, _data, error = validate_circuit_payload(json.dumps(check_payload))
    assert ok, error


def test_invalid_component_numeric_value_rejected():
    payload = {
        "kind": "circuit",
        "parts": _series()["parts"][:3],
    }
    payload["parts"][0]["voltage"] = -3
    ok, _data, error = validate_circuit_payload(json.dumps(payload))
    assert not ok and "voltage" in error
    payload["parts"][0]["voltage"] = 6
    payload["parts"][1]["resistance"] = 0
    ok, _data, error = validate_circuit_payload(json.dumps(payload))
    assert not ok and "resistance" in error
