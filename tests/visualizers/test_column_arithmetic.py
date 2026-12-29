"""Primary-school column arithmetic: validator, routing and video block contract."""

from __future__ import annotations

import json
from types import SimpleNamespace

from deeptutor.agents.visualize.auto_route import analyze_question_route
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.services.column_arithmetic import (
    normalize_column_arithmetic,
    validate_column_arithmetic_payload,
)
from deeptutor.visualizers.registry import VisualizerRegistry


def _payload(**overrides):
    data = {
        "kind": "column-arithmetic",
        "operator": "+",
        "a": "56",
        "b": "78",
        "result": "134",
        "caption": "个位 6+8=14，写 4 进 1；十位 5+7+1=13。",
    }
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


def test_addition_with_carry_validates_and_derives_marks() -> None:
    ok, clean, error = validate_column_arithmetic_payload(_payload())
    assert ok, error
    assert clean["a"] == "56" and clean["b"] == "78" and clean["result"] == "134"
    assert clean["carries"] == [1, 1]


def test_wrong_result_and_illegal_operator_are_rejected() -> None:
    ok, _, error = validate_column_arithmetic_payload(_payload(result="135"))
    assert not ok and "56 + 78 = 134" in error
    ok, _, error = validate_column_arithmetic_payload(_payload(operator="÷"))
    assert not ok and "operator" in error
    ok, _, error = validate_column_arithmetic_payload(_payload(a="5a"))
    assert not ok and "digits" in error
    ok, _, error = validate_column_arithmetic_payload(_payload(a="56", b="78", result="-22"))
    assert not ok


def test_subtraction_borrow_and_multiplication_partials() -> None:
    ok, clean, error = validate_column_arithmetic_payload(
        _payload(operator="-", a="52", b="38", result="14")
    )
    assert ok, error
    assert clean["borrows"] == [1, 0]

    ok, clean, error = validate_column_arithmetic_payload(
        _payload(operator="×", a="56", b="78", result="4368")
    )
    assert ok, error
    assert [p["value"] for p in clean["partials"]] == ["448", "3920"]
    # Subtraction with a < b has no non-negative column layout.
    bad = normalize_column_arithmetic(
        {"kind": "column-arithmetic", "operator": "-", "a": "3", "b": "8", "result": "5"}
    )
    assert not bad[0]


def test_primary_math_routes_to_column_arithmetic_only_in_primary_bands() -> None:
    primary_low = analyze_question_route(
        "计算：56+78", subject="math", grade_band="primary_low"
    )
    assert primary_low.visualizer == "column-arithmetic"
    assert primary_low.confidence == "high"
    assert primary_low.candidates[0] == "column-arithmetic"

    primary_high = analyze_question_route(
        "计算：56+78", subject="math", grade_band="primary_high"
    )
    assert primary_high.visualizer == "column-arithmetic"

    for band in ("junior", "senior_high"):
        route = analyze_question_route("计算：56+78", subject="math", grade_band=band)
        assert route.visualizer == "formula"

    # Word problems keep the bar/word handling and never force column layout.
    word = analyze_question_route(
        "小明有56元，又得到78元，一共多少元", subject="math", grade_band="primary_low"
    )
    assert word.visualizer != "column-arithmetic"
    # Geometry still wins over the generic formula rule.
    geometry = analyze_question_route(
        "计算三角形的面积，底6厘米，高8厘米", subject="math", grade_band="primary_high"
    )
    assert geometry.visualizer != "column-arithmetic"


def test_visualizer_subject_preference_is_stable_without_subject() -> None:
    plugins = [
        SimpleNamespace(manifest=SimpleNamespace(id="svg", subjects=["general"])),
        SimpleNamespace(manifest=SimpleNamespace(id="chem-eq", subjects=["chemistry"])),
        SimpleNamespace(manifest=SimpleNamespace(id="column-arithmetic", subjects=["mathematics"])),
    ]
    ordered = [p.manifest.id for p in VisualizerRegistry._prefer_subject(plugins, "math")]
    assert ordered[0] == "column-arithmetic"
    assert ordered[1] == "svg"
    assert ordered[2] == "chem-eq"
    assert [p.manifest.id for p in VisualizerRegistry._prefer_subject(plugins, "")] == [
        "svg", "chem-eq", "column-arithmetic"
    ]


def test_video_lesson_normalizes_column_arithmetic_block() -> None:
    spec = {
        "title": "两位数进位加法",
        "summary": "56+78",
        "model_limits": [],
        "narration": [{"id": "s1", "text": "先算个位。"}],
        "scenes": [
            {
                "voice": "s1",
                "frames": 180,
                "heading": "竖式",
                "blocks": [
                    {
                        "type": "column-arithmetic",
                        "operator": "+",
                        "a": "56",
                        "b": "78",
                        "result": "134",
                    }
                ],
            }
        ],
    }
    result = normalize_lesson_spec(spec)
    blocks = result.spec["scenes"][0]["blocks"]
    assert blocks[0]["type"] == "column-arithmetic"
    assert blocks[0]["carries"] == [1, 1]
    assert blocks[0]["result"] == "134"

    bad = dict(spec)
    bad["scenes"] = [
        {
            "voice": "s1",
            "frames": 180,
            "heading": "竖式",
            "blocks": [
                {
                    "type": "column-arithmetic",
                    "operator": "+",
                    "a": "56",
                    "b": "78",
                    "result": "135",
                }
            ],
        }
    ]
    dropped = normalize_lesson_spec(bad)
    assert dropped.spec["scenes"][0]["blocks"] == []
    assert any(d.code == "invalid-block" for d in dropped.diagnostics)
