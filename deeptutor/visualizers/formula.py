"""Formula / derivation (KaTeX) payload validation (animation line).

Two shapes share one visualizer:

* single formula — ``{"kind":"formula","latex":"..."}``
* multi-step derivation — ``{"kind":"formula","steps":[{"latex":"...","note":"..."}]}``

The second shape is what algebra problems (化简/求值/解方程/因式分解) need:
the answer is the sequence of transformations, not one static formula.
"""

from __future__ import annotations

import json
from typing import Any

MAX_LATEX = 600
MAX_STR = 200
MAX_STEPS = 8
MAX_NOTE = 160


def _check_latex(value: Any, field: str) -> tuple[str | None, str]:
    if not isinstance(value, str) or not value.strip():
        return None, f"{field} must be a non-empty string"
    latex = value.strip()
    if len(latex) > MAX_LATEX:
        return None, f"{field} must be at most {MAX_LATEX} characters"
    if "$" in latex:
        return None, f"{field} must not contain $ delimiters; pass the bare KaTeX source"
    return latex, ""


def validate_formula_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "formula":
        return False, None, 'payload.kind must be "formula"'

    result = dict(data)
    has_latex = "latex" in data and data.get("latex") not in (None, "")
    has_steps = "steps" in data and data.get("steps") not in (None, [])

    if not has_latex and not has_steps:
        return False, None, "provide either latex or a non-empty steps array"

    if has_latex:
        latex, error = _check_latex(data.get("latex"), "latex")
        if error:
            return False, None, error
        result["latex"] = latex

    if has_steps:
        raw_steps = data.get("steps")
        if not isinstance(raw_steps, list):
            return False, None, "steps must be an array"
        if not 2 <= len(raw_steps) <= MAX_STEPS:
            return False, None, f"steps must contain 2 to {MAX_STEPS} items"
        steps: list[dict[str, str]] = []
        for index, item in enumerate(raw_steps):
            if not isinstance(item, dict):
                return False, None, f"steps[{index}] must be an object"
            latex, error = _check_latex(item.get("latex"), f"steps[{index}].latex")
            if error:
                return False, None, error
            step: dict[str, str] = {"latex": latex or ""}
            note = item.get("note")
            if note is not None:
                if not isinstance(note, str) or len(note) > MAX_NOTE:
                    return False, None, (
                        f"steps[{index}].note must be a string of at most "
                        f"{MAX_NOTE} characters"
                    )
                if note.strip():
                    step["note"] = note.strip()
            steps.append(step)
        result["steps"] = steps

    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"
    return True, result, ""


__all__ = ["validate_formula_payload"]
