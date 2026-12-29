"""Column arithmetic (竖式/数位表) payload validation — primary-school math.

Payload contract::

    {"kind": "column-arithmetic", "operator": "+", "a": "56", "b": "78",
     "result": "134", "caption": "..."}

The operands and result are non-negative integer strings (operands up to 6
digits for +/-, up to 4 digits for ×).  The validator recomputes the exact
result and rejects any mismatch; carry/borrow marks and multiplication partials
are derived deterministically here so the visualize renderer and the video
lesson block share one contract and never invent marks on the client.
"""

from __future__ import annotations

import json
import re
from typing import Any

MAX_DIGITS_ADD_SUB = 6
MAX_DIGITS_MUL = 4
MAX_RESULT_DIGITS = 8
MAX_STR = 200

_DIGITS_RE = re.compile(r"^\d{1,8}$")
_OPERATORS = {"+": "+", "-": "-", "×": "×", "x": "×", "X": "×", "*": "×"}


def _clean_int(value: Any, *, field: str, max_digits: int) -> tuple[bool, str, str]:
    if isinstance(value, bool):
        return False, "", f"{field} must be a non-negative integer"
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        return False, "", f"{field} must be a non-negative integer"
    if not _DIGITS_RE.match(text):
        return False, "", f"{field} must contain only digits (max 8 digits)"
    text = text.lstrip("0") or "0"
    if len(text) > max_digits:
        return False, "", f"{field} has too many digits (max {max_digits})"
    return True, text, ""


def _carries_for_add(a: str, b: str) -> list[int]:
    width = max(len(a), len(b))
    da = [int(c) for c in reversed(a.zfill(width))]
    db = [int(c) for c in reversed(b.zfill(width))]
    carries: list[int] = []
    carry = 0
    for i in range(width):
        total = da[i] + db[i] + carry
        carry = 1 if total >= 10 else 0
        carries.append(carry)
    return carries


def _borrows_for_sub(a: str, b: str) -> list[int]:
    width = max(len(a), len(b))
    da = [int(c) for c in reversed(a.zfill(width))]
    db = [int(c) for c in reversed(b.zfill(width))]
    borrows: list[int] = []
    borrow = 0
    for i in range(width):
        top = da[i] - borrow
        if top < db[i]:
            borrow = 1
        else:
            borrow = 0
        borrows.append(borrow)
    return borrows


def _partials_for_mul(a: str, b: str) -> list[dict[str, Any]]:
    partials: list[dict[str, Any]] = []
    ai = int(a)
    for place, char in enumerate(reversed(b)):
        digit = int(char)
        if digit == 0 and len(b) > 1:
            continue
        partials.append(
            {"digit": digit, "place": place, "value": str(ai * digit * (10 ** place))}
        )
    return partials


def normalize_column_arithmetic(data: dict[str, Any]) -> tuple[bool, Any, str]:
    """Validate a decoded payload object and attach derived marks."""
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "column-arithmetic":
        return False, None, 'payload.kind must be "column-arithmetic"'
    operator = _OPERATORS.get(str(data.get("operator") or "").strip())
    if operator is None:
        return False, None, "operator must be one of + - ×"
    max_operand = MAX_DIGITS_MUL if operator == "×" else MAX_DIGITS_ADD_SUB
    ok, a, err = _clean_int(data.get("a"), field="a", max_digits=max_operand)
    if not ok:
        return False, None, err
    ok, b, err = _clean_int(data.get("b"), field="b", max_digits=max_operand)
    if not ok:
        return False, None, err
    ok, result, err = _clean_int(
        data.get("result"), field="result", max_digits=MAX_RESULT_DIGITS
    )
    if not ok:
        return False, None, err
    ai, bi = int(a), int(b)
    if operator == "+":
        expected = ai + bi
    elif operator == "-":
        if ai < bi:
            return False, None, "subtraction requires a >= b (column layout has no negatives)"
        expected = ai - bi
    else:
        expected = ai * bi
    if int(result) != expected:
        return (
            False,
            None,
            f"{a} {operator} {b} = {expected}, but payload.result is {result}",
        )
    if len(str(expected)) > MAX_RESULT_DIGITS:
        return False, None, f"result has too many digits (max {MAX_RESULT_DIGITS})"

    clean: dict[str, Any] = {
        "kind": "column-arithmetic",
        "operator": operator,
        "a": a,
        "b": b,
        "result": str(expected),
    }
    if operator == "+":
        clean["carries"] = _carries_for_add(a, b)
    elif operator == "-":
        clean["borrows"] = _borrows_for_sub(a, b)
    else:
        clean["partials"] = _partials_for_mul(a, b)
    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None:
            if not isinstance(value, str) or len(value) > MAX_STR:
                return False, None, f"{field} must be a string of at most {MAX_STR} characters"
            clean[field] = value
    return True, clean, ""


def validate_column_arithmetic_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    return normalize_column_arithmetic(data)


__all__ = [
    "normalize_column_arithmetic",
    "validate_column_arithmetic_payload",
]
