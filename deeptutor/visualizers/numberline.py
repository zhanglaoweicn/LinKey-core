"""Number-line payload validation (animation line, 2026-11-24)."""

from __future__ import annotations

import json
import math
from typing import Any

MAX_POINTS = 30
MAX_INTERVALS = 6
MAX_STR = 200


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_numberline_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "number-line":
        return False, None, 'payload.kind must be "number-line"'

    lo, hi = data.get("min"), data.get("max")
    if not _finite(lo) or not _finite(hi):
        return False, None, "min and max must be finite numbers"
    if float(hi) <= float(lo):
        return False, None, "max must be greater than min"
    result = dict(data)
    result["min"], result["max"] = float(lo), float(hi)
    step = data.get("step")
    if step is not None:
        if not _finite(step) or float(step) <= 0:
            return False, None, "step must be a positive number"
        result["step"] = float(step)

    points = data.get("points")
    if points is not None and not isinstance(points, list):
        return False, None, "points must be an array"
    clean_points = []
    for index, point in enumerate(points or []):
        if index >= MAX_POINTS:
            return False, None, f"points must contain at most {MAX_POINTS} items"
        if not isinstance(point, dict) or not _finite(point.get("value")):
            return False, None, f"points[{index}].value must be a finite number"
        value = float(point["value"])
        if value < result["min"] - 1e-9 or value > result["max"] + 1e-9:
            return False, None, f"points[{index}].value is outside [min, max]"
        item: dict[str, Any] = {"value": value}
        if point.get("label") is not None:
            if not isinstance(point["label"], str) or len(point["label"]) > 20:
                return False, None, f"points[{index}].label must be a string of at most 20 characters"
            item["label"] = point["label"]
        if point.get("open") is True:
            item["open"] = True
        if point.get("color") is not None:
            if not isinstance(point["color"], str) or len(point["color"]) > 20:
                return False, None, f"points[{index}].color must be a short string"
            item["color"] = point["color"]
        clean_points.append(item)

    intervals = data.get("intervals")
    if intervals is not None and not isinstance(intervals, list):
        return False, None, "intervals must be an array"
    clean_intervals = []
    for index, interval in enumerate(intervals or []):
        if index >= MAX_INTERVALS:
            return False, None, f"intervals must contain at most {MAX_INTERVALS} items"
        if not isinstance(interval, dict) or not _finite(interval.get("from")) or not _finite(interval.get("to")):
            return False, None, f"intervals[{index}] needs finite from/to"
        a, b = float(interval["from"]), float(interval["to"])
        if a < result["min"] - 1e-9 or b > result["max"] + 1e-9:
            return False, None, f"intervals[{index}] is outside [min, max]"
        item: dict[str, Any] = {"from": min(a, b), "to": max(a, b)}
        if interval.get("label") is not None:
            if not isinstance(interval["label"], str) or len(interval["label"]) > 20:
                return False, None, f"intervals[{index}].label must be a string of at most 20 characters"
            item["label"] = interval["label"]
        if interval.get("side") not in (None, "above", "below"):
            return False, None, f"intervals[{index}].side must be above or below"
        if interval.get("side"):
            item["side"] = interval["side"]
        clean_intervals.append(item)

    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"

    result["points"] = clean_points
    result["intervals"] = clean_intervals
    return True, result, ""


__all__ = ["validate_numberline_payload"]
