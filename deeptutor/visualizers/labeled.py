"""Labeled structural diagram payload validation (animation line, 2026-11-24).

Body shape + anchor points with labels. The renderer owns label sides and
leader lines; this gate only keeps coordinates and text bounded.
"""

from __future__ import annotations

import json
import math
from typing import Any

MAX_PARTS = 24
MAX_COORD = 20_000
MAX_STR = 200


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_labeled_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "labeled":
        return False, None, 'payload.kind must be "labeled"'

    body = data.get("body")
    if not isinstance(body, dict):
        return False, None, "body must be an object"
    shape = str(body.get("shape") or "ellipse")
    if shape not in ("ellipse", "rect", "roundRect"):
        return False, None, 'body.shape must be "ellipse", "rect" or "roundRect"'
    for key in ("x", "y", "w", "h"):
        value = body.get(key)
        if not _finite(value) or abs(float(value)) > MAX_COORD:
            return False, None, f"body.{key} must be a finite number"
    if float(body["w"]) <= 0 or float(body["h"]) <= 0:
        return False, None, "body.w and body.h must be positive"
    clean_body = {
        "shape": shape,
        "x": float(body["x"]),
        "y": float(body["y"]),
        "w": float(body["w"]),
        "h": float(body["h"]),
    }
    if body.get("label") is not None:
        if not isinstance(body["label"], str) or len(body["label"]) > 30:
            return False, None, "body.label must be a string of at most 30 characters"
        clean_body["label"] = body["label"]

    parts = data.get("parts")
    if not isinstance(parts, list) or not (1 <= len(parts) <= MAX_PARTS):
        return False, None, f"parts must be an array of 1..{MAX_PARTS} items"
    clean_parts = []
    for index, part in enumerate(parts):
        if not isinstance(part, dict):
            return False, None, f"parts[{index}] must be an object"
        at = part.get("at")
        if not (isinstance(at, list) and len(at) == 2 and all(_finite(v) for v in at)):
            return False, None, f"parts[{index}].at must be [x, y] numbers"
        if max(abs(float(v)) for v in at) > MAX_COORD:
            return False, None, f"parts[{index}].at is unreasonably large"
        label = str(part.get("label") or "").strip()
        if not label or len(label) > 30:
            return False, None, f"parts[{index}].label must be a non-empty string of at most 30 characters"
        item: dict[str, Any] = {"at": [float(at[0]), float(at[1])], "label": label}
        side = part.get("side")
        if side is not None:
            if side not in ("left", "right"):
                return False, None, f"parts[{index}].side must be left or right"
            item["side"] = side
        clean_parts.append(item)

    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"

    result = dict(data)
    result["body"] = clean_body
    result["parts"] = clean_parts
    return True, result, ""


__all__ = ["validate_labeled_payload"]
