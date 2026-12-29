"""Interactive function-parameter lab payload validation.

The model supplies a whitelisted expression plus slider parameters. The backend
substitutes the default parameter values and samples the curve through the same
safe math_expr whitelist used by ``plot``; the frontend re-evaluates the same
expression with a small safe parser while the learner drags sliders.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

from deeptutor.services.math_expr import ExpressionError, sample_curve

MAX_STR = 240
_PARAM_RE = re.compile(r"^[A-Za-z]$")
_RESERVED = {"x", "e"}
_PARAM_REPLACE_RE = re.compile(r"\b([A-Za-z])\b")


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _text(value: Any, limit: int = MAX_STR) -> str:
    return str(value or "").strip()[:limit]


def _bind_expression(expression: str, params: dict[str, float]) -> str:
    def repl(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in params:
            return f"({params[name]:.12g})"
        return name

    return _PARAM_REPLACE_RE.sub(repl, expression)


def validate_function_lab_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "function-lab":
        return False, None, 'payload.kind must be "function-lab"'

    expression = _text(data.get("expression"), 240)
    if not expression:
        return False, None, "expression is required (use explicit * for multiplication)"

    x_range = data.get("xRange", [-6, 6])
    if (
        not isinstance(x_range, list)
        or len(x_range) != 2
        or not all(_finite(v) for v in x_range)
    ):
        return False, None, "xRange must be [min, max] numbers"
    x_min, x_max = float(x_range[0]), float(x_range[1])
    if x_min >= x_max or x_max - x_min > 500:
        return False, None, "xRange must be increasing and at most 500 units wide"

    y_range = data.get("yRange")
    if y_range is not None:
        if (
            not isinstance(y_range, list)
            or len(y_range) != 2
            or not all(_finite(v) for v in y_range)
        ):
            return False, None, "yRange must be [min, max] numbers"
        if float(y_range[0]) >= float(y_range[1]):
            return False, None, "yRange min must be smaller than max"

    raw_params = data.get("parameters") or []
    if not isinstance(raw_params, list) or len(raw_params) > 4:
        return False, None, "parameters must be an array of at most 4 sliders"
    parameters: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw_params):
        if not isinstance(item, dict):
            return False, None, f"parameters[{index}] must be an object"
        name = _text(item.get("name"), 4)
        if not _PARAM_RE.fullmatch(name) or name in _RESERVED:
            return False, None, (
                f"parameters[{index}].name must be one letter (not x or e), e.g. a, b, k"
            )
        if name in seen:
            return False, None, f"parameters[{index}].name duplicates {name!r}"
        seen.add(name)
        value = item.get("value")
        minimum = item.get("min")
        maximum = item.get("max")
        step = item.get("step", 0.1)
        if not all(_finite(v) for v in (value, minimum, maximum, step)):
            return False, None, f"parameters[{index}] needs numeric value, min, max and step"
        value_f, min_f, max_f, step_f = float(value), float(minimum), float(maximum), float(step)
        if min_f >= max_f or step_f <= 0 or not (min_f <= value_f <= max_f):
            return False, None, f"parameters[{index}] must satisfy min <= value <= max and step > 0"
        # Align the initial value to the slider's step grid so the HTML range
        # input and the displayed value agree (e.g. min=-3.14 step=0.1 value=0).
        snapped = min_f + round((value_f - min_f) / step_f) * step_f
        snapped = round(min(max_f, max(min_f, snapped)), 10)
        parameters.append({
            "name": name,
            "symbol": _text(item.get("symbol"), 16) or name,
            "value": snapped,
            "min": min_f,
            "max": max_f,
            "step": step_f,
            "description": _text(item.get("description"), 120),
        })

    defaults = {item["name"]: float(item["value"]) for item in parameters}
    bound = _bind_expression(expression, defaults)
    try:
        segments = sample_curve(bound, x_min, x_max, samples=161)
    except ExpressionError as exc:
        return False, None, f"expression is invalid: {exc}"
    if not segments:
        return False, None, "expression has no real values over xRange"

    # Evaluate a few default points for TeachingScene/check consumers.
    from deeptutor.services.math_expr import sample_value

    probes: list[dict[str, Any]] = []
    for x in (x_min, (x_min + x_max) / 2, x_max):
        y = sample_value(bound, x)
        if y is not None and abs(y) <= 1e7:
            probes.append({"x": round(x, 4), "y": round(y, 4)})

    result = {
        "kind": "function-lab",
        "title": _text(data.get("title"), 160),
        "caption": _text(data.get("caption")),
        "expression": expression,
        "xRange": [x_min, x_max],
        "yRange": [float(y_range[0]), float(y_range[1])] if y_range is not None else None,
        "xLabel": _text(data.get("xLabel"), 40) or "x",
        "yLabel": _text(data.get("yLabel"), 40) or "y",
        "parameters": parameters,
        "computed": {
            "default_segments": len(segments),
            "probes": probes,
            "parameter_count": len(parameters),
        },
    }
    return True, result, ""


__all__ = ["validate_function_lab_payload"]
