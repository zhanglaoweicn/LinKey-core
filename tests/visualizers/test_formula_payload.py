"""Formula visualizer: single formula and multi-step derivation payloads."""

from __future__ import annotations

import json

from deeptutor.visualizers.formula import validate_formula_payload


def _ok(payload: dict) -> bool:
    valid, data, error = validate_formula_payload(json.dumps(payload, ensure_ascii=False))
    assert valid, error
    assert data is not None
    return valid


def test_single_formula_is_still_valid() -> None:
    _ok({"kind": "formula", "latex": r"x=\frac{-b\pm\sqrt{b^2-4ac}}{2a}"})


def test_multi_step_derivation_is_valid() -> None:
    valid, data, error = validate_formula_payload(
        json.dumps(
            {
                "kind": "formula",
                "title": "先化简，再求值",
                "steps": [
                    {"latex": "3x+2x^2-1-x-3x^2", "note": "去括号"},
                    {"latex": "-x^2+2x-1", "note": "合并同类项"},
                    {"latex": "-1", "note": "代入 x=1"},
                ],
            },
            ensure_ascii=False,
        )
    )
    assert valid, error
    assert len(data["steps"]) == 3
    assert data["steps"][1]["note"] == "合并同类项"


def test_requires_latex_or_steps() -> None:
    valid, _, error = validate_formula_payload('{"kind":"formula"}')
    assert not valid
    assert "latex or a non-empty steps" in error


def test_steps_need_at_least_two_items() -> None:
    valid, _, _ = validate_formula_payload(
        '{"kind":"formula","steps":[{"latex":"x=1"}]}'
    )
    assert not valid


def test_step_rejects_dollar_delimiters_and_long_notes() -> None:
    valid, _, error = validate_formula_payload(
        '{"kind":"formula","steps":[{"latex":"$x=1$"},{"latex":"x=2"}]}'
    )
    assert not valid
    assert "$" in error

    long_note = "长" * 200
    valid, _, error = validate_formula_payload(
        json.dumps(
            {
                "kind": "formula",
                "steps": [
                    {"latex": "x=1", "note": long_note},
                    {"latex": "x=2"},
                ],
            },
            ensure_ascii=False,
        )
    )
    assert not valid
    assert "note" in error
