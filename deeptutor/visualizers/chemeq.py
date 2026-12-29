"""Chemical equation payload validation (animation line, 2026-11-24).

The renderer handles subscripts, charges, plus signs and the arrow; the model
only supplies the formulas and conditions.
"""

from __future__ import annotations

import json
from typing import Any

MAX_TERMS = 8
MAX_FORMULA = 40
MAX_CONDITION = 24
MAX_STR = 200


def _terms(raw: Any, field: str) -> tuple[bool, list[str], str]:
    if not isinstance(raw, list) or not (1 <= len(raw) <= MAX_TERMS):
        return False, [], f"{field} must be an array of 1..{MAX_TERMS} formula strings"
    clean: list[str] = []
    for index, term in enumerate(raw):
        if not isinstance(term, str):
            return False, [], f"{field}[{index}] must be a string"
        text = term.strip()
        if not text or len(text) > MAX_FORMULA:
            return False, [], f"{field}[{index}] must be a non-empty formula of at most {MAX_FORMULA} characters"
        if "\n" in text or "\r" in text:
            return False, [], f"{field}[{index}] must be one line"
        clean.append(text)
    return True, clean, ""


def validate_chemeq_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "chem-eq":
        return False, None, 'payload.kind must be "chem-eq"'

    ok, left, error = _terms(data.get("left"), "left")
    if not ok:
        return False, None, error
    ok, right, error = _terms(data.get("right"), "right")
    if not ok:
        return False, None, error

    result = dict(data)
    result["left"] = left
    result["right"] = right
    for field in ("above", "below"):
        value = data.get(field)
        if value is not None:
            if not isinstance(value, str) or len(value) > MAX_CONDITION:
                return False, None, f"{field} must be a string of at most {MAX_CONDITION} characters"
            result[field] = value.strip()
    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"
    return True, result, ""


__all__ = ["validate_chemeq_payload"]
