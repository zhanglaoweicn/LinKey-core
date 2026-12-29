"""Optics (light-path / lens) visualizer payload validation (animation line).

The payload is a handful of *physical facts* — focal length, object distance,
height, refractive indices, incidence angle — never coordinates and never ray
paths. Image position and the three principal rays are derived by the
renderer with the thin-lens law and Snell's law, so a wrong picture can only
come from a wrong given, not from a model's free-hand geometry.
"""

from __future__ import annotations

import json
import math
from typing import Any

MAX_STR = 200
MAX_LENGTH = 1_000_000.0


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _positive(value: Any, *, limit: float = MAX_LENGTH) -> float | None:
    if not _finite(value):
        return None
    number = float(value)
    if number <= 0 or number > limit:
        return None
    return number


def validate_optics_payload(raw: str) -> tuple[bool, Any, str]:
    """PayloadValidator signature: (raw) -> (ok, parsed, error)."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "optics":
        return False, None, 'payload.kind must be "optics"'

    scene = str(data.get("scene") or "").strip().lower()
    if scene not in ("lens", "mirror", "refraction", "eye", "layers", "two-lens"):
        return False, None, (
            'scene must be "lens", "mirror", "refraction", "eye", "layers" or "two-lens"'
        )

    result = dict(data)
    result["scene"] = scene

    if scene == "lens":
        lens = str(data.get("lens") or "convex").strip().lower()
        if lens not in ("convex", "concave"):
            return False, None, 'lens must be "convex" or "concave"'
        focal = _positive(data.get("focal"))
        if focal is None:
            return False, None, "lens scene needs a positive focal length (same unit as objectDistance)"
        distance = _positive(data.get("objectDistance"))
        if distance is None:
            return False, None, "lens scene needs a positive objectDistance"
        height = _positive(data.get("objectHeight"))
        if height is None:
            return False, None, "lens scene needs a positive objectHeight"
        result.update(
            {"lens": lens, "focal": focal, "objectDistance": distance, "objectHeight": height}
        )

    elif scene == "mirror":
        mirror_kind = str(data.get("mirror") or "plane").strip().lower()
        if mirror_kind not in ("plane", "concave", "convex"):
            return False, None, 'mirror must be "plane", "concave" or "convex"'
        distance = _positive(data.get("objectDistance"))
        if distance is None:
            return False, None, "mirror scene needs a positive objectDistance"
        height = _positive(data.get("objectHeight"))
        if height is None:
            return False, None, "mirror scene needs a positive objectHeight"
        result.update({"mirror": mirror_kind, "objectDistance": distance, "objectHeight": height})
        if mirror_kind != "plane":
            focal = _positive(data.get("focal"))
            if focal is None:
                return False, None, "concave/convex mirror scene needs a positive focal length"
            result["focal"] = focal
        if data.get("mirrorHeight") is not None:
            mirror_height = _positive(data.get("mirrorHeight"))
            if mirror_height is None:
                return False, None, "mirrorHeight must be a positive number when given"
            result["mirrorHeight"] = mirror_height

    elif scene == "eye":
        condition = str(data.get("condition") or "normal").strip().lower()
        if condition not in ("normal", "myopia", "hyperopia"):
            return False, None, 'condition must be "normal", "myopia" or "hyperopia"'
        result.update({"condition": condition, "correction": data.get("correction") is True})
        for key in ("objectDistance", "objectHeight"):
            if data.get(key) is not None:
                value = _positive(data.get(key))
                if value is None:
                    return False, None, f"{key} must be a positive number when given"
                result[key] = value

    elif scene == "layers":
        layers = data.get("layers")
        if (
            not isinstance(layers, list)
            or not (2 <= len(layers) <= 4)
            or any(_positive(value, limit=10.0) is None for value in layers)
        ):
            return False, None, "layers must be an array of 2..4 positive refractive indices"
        incidence = data.get("incidence")
        if not _finite(incidence) or not (0 <= float(incidence) < 90):
            return False, None, "layers scene needs incidence in [0, 90) degrees from the normal"
        result["layers"] = [float(value) for value in layers]
        result["incidence"] = float(incidence)

    elif scene == "two-lens":
        mode = str(data.get("mode") or "telescope").strip().lower()
        if mode not in ("telescope", "microscope"):
            return False, None, 'mode must be "telescope" or "microscope"'
        f1 = _positive(data.get("focal1"))
        f2 = _positive(data.get("focal2"))
        if f1 is None or f2 is None:
            return False, None, "two-lens scene needs positive focal1 and focal2"
        result.update({"mode": mode, "focal1": f1, "focal2": f2})
        for key in ("separation", "objectDistance", "objectHeight"):
            if data.get(key) is not None:
                value = _positive(data.get(key))
                if value is None:
                    return False, None, f"{key} must be a positive number when given"
                result[key] = value

    elif scene == "refraction":
        n1 = _positive(data.get("n1"), limit=10.0)
        n2 = _positive(data.get("n2"), limit=10.0)
        if n1 is None or n2 is None:
            return False, None, "refraction scene needs positive n1 and n2 (refractive indices)"
        incidence = data.get("incidence")
        if not _finite(incidence) or not (0 <= float(incidence) < 90):
            return False, None, "refraction scene needs incidence in [0, 90) degrees from the normal"
        result.update({"n1": n1, "n2": n2, "incidence": float(incidence)})

    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"

    return True, result, ""


__all__ = ["validate_optics_payload"]
