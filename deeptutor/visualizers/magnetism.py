"""Magnetism / electromagnetic induction payload validation.

The visualizer owns field-line geometry and induction readouts; the model only
supplies physical givens (current, B, length, speed, turns, area, rate). This
keeps right-hand-rule directions, EMF and current deterministic instead of
letting a model free-hand magnetic field lines.
"""

from __future__ import annotations

import json
import math
from typing import Any

MAX_STR = 200
_SCENES = ("straight_wire", "bar_magnet", "solenoid", "moving_rod", "coil")


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _positive(value: Any, *, limit: float = 1_000_000.0) -> float | None:
    if not _finite(value):
        return None
    number = float(value)
    if number <= 0 or number > limit:
        return None
    return number


def _text(value: Any, limit: int = MAX_STR) -> str:
    return str(value or "").strip()[:limit]


def validate_magnetism_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "magnetism":
        return False, None, 'payload.kind must be "magnetism"'

    scene = str(data.get("scene") or "").strip().lower()
    if scene not in _SCENES:
        return False, None, (
            'scene must be one of "straight_wire", "bar_magnet", "solenoid", '
            '"moving_rod" or "coil"'
        )
    result: dict[str, Any] = {
        "kind": "magnetism",
        "scene": scene,
        "title": _text(data.get("title")),
        "caption": _text(data.get("caption")),
    }

    if scene == "straight_wire":
        current = _positive(data.get("current"), limit=100.0) or 2.0
        direction = str(data.get("wire_direction") or "up").strip().lower()
        if direction not in ("up", "down"):
            return False, None, 'wire_direction must be "up" or "down"'
        result.update({"current": current, "wire_direction": direction})

    elif scene == "bar_magnet":
        # Fixed deterministic bar magnet; optional invert flips N/S.
        result["invert"] = bool(data.get("invert"))

    elif scene == "solenoid":
        current = _positive(data.get("current"), limit=100.0) or 2.0
        turns_raw = data.get("turns", 12)
        if not _finite(turns_raw) or not (1 <= int(turns_raw) <= 500):
            return False, None, "turns must be an integer between 1 and 500"
        direction = str(data.get("coil_direction") or "ccw").strip().lower()
        if direction not in ("cw", "ccw"):
            return False, None, 'coil_direction must be "cw" or "ccw"'
        result.update({
            "current": current,
            "turns": int(turns_raw),
            "coil_direction": direction,
        })

    elif scene == "moving_rod":
        B = _positive(data.get("B"), limit=100.0)
        length = _positive(data.get("length"), limit=100.0)
        speed = _positive(data.get("speed"), limit=1000.0)
        resistance = _positive(data.get("resistance"), limit=10000.0) or 2.0
        if B is None or length is None or speed is None:
            return False, None, "moving_rod needs positive B, length and speed"
        field_direction = str(data.get("field_direction") or "into").strip().lower()
        if field_direction not in ("into", "out"):
            return False, None, 'field_direction must be "into" or "out"'
        velocity = str(data.get("velocity") or "right").strip().lower()
        if velocity not in ("left", "right"):
            return False, None, 'velocity must be "left" or "right"'
        result.update({
            "B": B,
            "length": length,
            "speed": speed,
            "resistance": resistance,
            "field_direction": field_direction,
            "velocity": velocity,
        })
        emf = B * length * speed
        current = emf / resistance
        result["computed"] = {
            "emf": round(emf, 6),
            "current": round(current, 6),
            "force": round(B * current * length, 6),
        }

    elif scene == "coil":
        B = _positive(data.get("B"), limit=100.0) or 1.0
        area = _positive(data.get("area"), limit=1000.0) or 0.02
        rate = _positive(data.get("rate"), limit=1000.0) or 0.5
        resistance = _positive(data.get("resistance"), limit=10000.0) or 2.0
        turns_raw = data.get("turns", 20)
        if not _finite(turns_raw) or not (1 <= int(turns_raw) <= 1000):
            return False, None, "turns must be an integer between 1 and 1000"
        trend = str(data.get("trend") or "increase").strip().lower()
        if trend not in ("increase", "decrease"):
            return False, None, 'trend must be "increase" or "decrease"'
        result.update({
            "B": B,
            "area": area,
            "rate": rate,
            "resistance": resistance,
            "turns": int(turns_raw),
            "trend": trend,
        })
        emf = int(turns_raw) * area * rate
        current = emf / resistance
        result["computed"] = {
            "emf": round(emf, 6),
            "current": round(current, 6),
        }

    probes = data.get("probes")
    if probes is not None:
        if not isinstance(probes, list) or len(probes) > 4:
            return False, None, "probes must be an array of at most 4 points"
        clean_probes: list[dict[str, Any]] = []
        for index, probe in enumerate(probes):
            if not isinstance(probe, dict):
                return False, None, f"probes[{index}] must be an object"
            at = probe.get("at")
            if (
                not isinstance(at, list)
                or len(at) != 2
                or not all(_finite(value) for value in at)
            ):
                return False, None, f"probes[{index}].at must be [x, y] numbers"
            x, y = float(at[0]), float(at[1])
            if abs(x) > 1.5 or abs(y) > 1.5:
                return False, None, f"probes[{index}].at must stay in [-1.5, 1.5]"
            clean_probes.append({
                "at": [x, y],
                "label": _text(probe.get("label"), 16),
            })
        result["probes"] = clean_probes

    checks = data.get("checks")
    if checks is not None:
        if not isinstance(checks, list) or len(checks) > 8:
            return False, None, "checks must be an array of at most 8 items"
        computed = result.get("computed") or {}
        for index, check in enumerate(checks):
            if not isinstance(check, dict):
                return False, None, f"checks[{index}] must be an object"
            kind = str(check.get("kind") or "").strip().lower()
            if kind not in ("emf", "current", "force"):
                return False, None, f"checks[{index}].kind must be emf, current or force"
            if kind not in computed:
                return False, None, f"checks[{index}].kind={kind} is not available for scene {scene}"
            equals = check.get("equals")
            if not _finite(equals) or float(equals) < 0:
                return False, None, f"checks[{index}].equals must be a non-negative number"
            actual = float(computed[kind])
            limit = 2e-6 + abs(float(equals)) * 0.02
            if abs(actual - float(equals)) > limit:
                return False, None, (
                    f"checks[{index}] ({kind}) failed: actual {actual:g}, expected {float(equals):g}"
                )
        result["checks"] = checks

    return True, result, ""


__all__ = ["validate_magnetism_payload"]
