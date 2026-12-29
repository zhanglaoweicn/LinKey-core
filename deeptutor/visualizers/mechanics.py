"""Deterministic mechanics / projectile motion payload validation."""

from __future__ import annotations

import json
import math
from typing import Any

MAX_STR = 200
_SCENES = ("projectile",)
_CHECKS = ("range", "max_height", "time_of_flight", "impact_speed")


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _number(value: Any, default: float) -> float:
    return float(value) if _finite(value) else default


def _text(value: Any, limit: int = MAX_STR) -> str:
    return str(value or "").strip()[:limit]


def validate_mechanics_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "mechanics":
        return False, None, 'payload.kind must be "mechanics"'

    scene = str(data.get("scene") or "projectile").strip().lower()
    if scene not in _SCENES:
        return False, None, 'scene must be "projectile"'

    v0 = _number(data.get("v0"), 20.0)
    angle = _number(data.get("angle"), 45.0)
    height = _number(data.get("height"), 0.0)
    gravity = _number(data.get("gravity"), 9.8)
    if not (0.0 <= v0 <= 300.0):
        return False, None, "v0 must be in [0, 300] m/s"
    if not (0.0 <= angle <= 90.0):
        return False, None, "angle must be in [0, 90] degrees"
    if not (0.0 <= height <= 1000.0):
        return False, None, "height must be in [0, 1000] m"
    if not (0.1 <= gravity <= 50.0):
        return False, None, "gravity must be in [0.1, 50] m/s²"

    theta = math.radians(angle)
    vx = v0 * math.cos(theta)
    vy = v0 * math.sin(theta)
    flight_time = (vy + math.sqrt(max(0.0, vy * vy + 2.0 * gravity * height))) / gravity
    if flight_time <= 1e-9:
        return False, None, "configuration has no positive flight time"
    range_m = vx * flight_time
    max_height = height + (vy * vy) / (2.0 * gravity)
    vy_land = vy - gravity * flight_time
    impact_speed = math.sqrt(vx * vx + vy_land * vy_land)
    computed = {
        "vx": round(vx, 6),
        "vy": round(vy, 6),
        "flight_time": round(flight_time, 6),
        "range": round(range_m, 6),
        "max_height": round(max_height, 6),
        "impact_speed": round(impact_speed, 6),
    }
    result: dict[str, Any] = {
        "kind": "mechanics",
        "scene": scene,
        "title": _text(data.get("title")),
        "caption": _text(data.get("caption")),
        "v0": float(v0),
        "angle": float(angle),
        "height": float(height),
        "gravity": float(gravity),
        "computed": computed,
    }

    checks = data.get("checks")
    if checks is not None:
        if not isinstance(checks, list) or len(checks) > 8:
            return False, None, "checks must be an array of at most 8 items"
        for index, check in enumerate(checks):
            if not isinstance(check, dict):
                return False, None, f"checks[{index}] must be an object"
            kind = str(check.get("kind") or "").strip().lower()
            if kind not in _CHECKS:
                return False, None, f"checks[{index}].kind must be one of {', '.join(_CHECKS)}"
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


__all__ = ["validate_mechanics_payload"]
