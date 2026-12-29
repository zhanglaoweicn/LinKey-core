"""Deterministic content checks for scene-spec video lessons."""

from __future__ import annotations

from deeptutor.agents.video_lesson.content_check import (
    check_card_examples,
    check_content,
    derive_think_scene_answers,
)
from deeptutor.agents.video_lesson.leak_check import (
    card_example_answer,
    card_example_question,
    check_answer_leak,
    check_equation_leak,
)


def _spec(blocks: list[dict], *, narration: str = "先看这道题。") -> dict:
    return {
        "title": "测试课",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": narration}],
        "scenes": [
            {
                "voice": "s1",
                "frames": 180,
                "blocks": blocks,
                "beats": [{"say": narration, "reveal": [0]}],
            }
        ],
    }


def _codes(diagnostics: list[dict]) -> list[str]:
    return [item["code"] for item in diagnostics]


def test_clean_formula_and_correct_solution_pass() -> None:
    spec = _spec([
        {"type": "formula", "latex": "3x + 7 = 32 - 2x"},
        {"type": "formula", "latex": "x = 5"},
    ])
    assert check_content(spec) == []


def test_latex_backslash_in_formula_is_rejected() -> None:
    spec = _spec([{"type": "formula", "latex": r"\frac{1}{2} x = 5"}])
    diagnostics = check_content(spec)
    assert _codes(diagnostics) == ["formula-syntax"]
    assert "LaTeX" in diagnostics[0]["message"]


def test_plain_text_latex_is_rejected() -> None:
    spec = _spec(
        [{"type": "text", "text": r"把 \frac{1}{2} 移到右边"}],
        narration=r"用 \frac 来算",
    )
    diagnostics = check_content(spec)
    assert diagnostics
    assert all(item["code"] == "raw-latex" for item in diagnostics)
    # narration and beat say repeat the same sentence; one repair item is enough.
    assert len(diagnostics) == 1


def test_unbalanced_brackets_and_dangling_script_are_rejected() -> None:
    assert _codes(check_content(_spec([
        {"type": "formula", "latex": "3x + (7 = 32"},
    ]))) == ["formula-syntax"]
    assert _codes(check_content(_spec([
        {"type": "formula", "latex": "x^"},
    ]))) == ["formula-syntax"]


def test_wrong_solution_beside_equation_is_flagged() -> None:
    spec = _spec([
        {"type": "formula", "latex": "3x + 7 = 32 - 2x"},
        {"type": "formula", "latex": "x = 6"},
    ])
    diagnostics = check_content(spec)
    assert _codes(diagnostics) == ["math-inconsistent"]
    assert "x = 6" in diagnostics[0]["message"]
    assert "x = 5" in diagnostics[0]["message"]


def test_equivalent_steps_with_correct_answer_pass() -> None:
    spec = _spec([
        {"type": "formula", "latex": "3x + 7 = 32 - 2x"},
        {"type": "formula", "latex": "5x = 25"},
        {"type": "text", "text": "两边同除以 5，得到 x = 5。"},
    ])
    assert check_content(spec) == []


def test_ambiguous_multiple_examples_or_assignments_are_skipped() -> None:
    # Two different equations in one scene: cannot unambiguously pair the answer.
    spec = _spec([
        {"type": "formula", "latex": "2x = 8"},
        {"type": "formula", "latex": "3x = 9"},
        {"type": "formula", "latex": "x = 4"},
    ])
    assert check_content(spec) == []
    # Two conflicting assignments: also ambiguous, stay silent.
    spec = _spec(
        [{"type": "formula", "latex": "2x = 8"}],
        narration="先得到 x = 4，又得到 x = 5。",
    )
    assert check_content(spec) == []


def test_unparseable_or_non_linear_math_is_skipped() -> None:
    spec = _spec([
        {"type": "formula", "latex": "面积 = 长 × 宽"},
        {"type": "formula", "latex": "x^2 = 4"},
        {"type": "formula", "latex": "x = 2"},
    ])
    assert check_content(spec) == []


def test_unit_ratios_intervals_and_geometry_are_not_false_positives() -> None:
    # Mass ratio: `g` is grams, not a variable. Half-open intervals are valid.
    assert check_content(_spec([
        {"type": "formula", "latex": "12 : 32 : 44 = 4.8 g : x : y"},
        {"type": "formula", "latex": "[75,85)   [85,95)   [95,105)"},
    ])) == []
    # Geometry notation / log functions are not plain one-variable linear equations.
    assert check_card_examples({
        "example_problems": [
            {
                "question": "直线a、b被直线c所截，∠1=(3x−10)°，∠2=(2x+20)°。当x取何值时，a∥b？",
                "answer": "x=34",
            },
            {
                "question": "解方程 log_2(x-1)=3。",
                "answer": "x=9",
            },
        ]
    }) == []


def test_card_example_arithmetic_check() -> None:
    good = {
        "example_problems": [{
            "question": "解方程：3x + 7 = 32 - 2x",
            "answer": "x = 5",
        }, {
            "question": "解方程 (2x-1)/3 - (x+2)/4 = 2。",
            "answer": "x=34/5",
        }]
    }
    assert check_card_examples(good) == []

    bad = {
        "example_problems": [{
            "question": "解方程：3x + 7 = 32 - 2x",
            "answer": "x = 6",
        }]
    }
    diagnostics = check_card_examples(bad)
    assert _codes(diagnostics) == ["card-example-mismatch"]
    assert "x = 5" in diagnostics[0]["message"]


def test_derive_think_scene_answers_and_leak_check() -> None:
    spec = _spec([{"type": "formula", "latex": "9x = 18"}])
    spec["scenes"][0]["beats"] = [{"say": "x 是多少，你先算算", "think": 45}]
    assert derive_think_scene_answers(spec) == ["x=2"]

    # Same equation with its answer already on screen before the pause is a leak.
    spec["scenes"][0]["blocks"].append({"type": "text", "text": "所以 x = 2。"})
    assert check_equation_leak(spec, "x=2")
    # `x=2` inside a rearrangement like `2x - x = 2 + 3` is not a leak.
    spec["scenes"][0]["blocks"][-1] = {"type": "formula", "latex": "2x - x = 2 + 3"}
    assert check_equation_leak(spec, "x=2") == []


def test_card_example_helpers_and_knowledge_micro_leak() -> None:
    card = {
        "example_problems": [{
            "question": "解方程：3x + 7 = 32 - 2x",
            "answer": "x = 5",
        }]
    }
    assert card_example_answer(card) == "x = 5"
    assert card_example_question(card) == "解方程：3x + 7 = 32 - 2x"
    assert card_example_answer(None) == ""

    spec = _spec(
        [{"type": "text", "text": "所以答案是 x = 5。"}],
        narration="所以答案是 x = 5。",
    )
    spec["scenes"][0]["beats"] = [{"say": "你先算一遍", "think": 30}]
    leaks = check_answer_leak(
        spec,
        card_example_answer(card),
        card_example_question(card),
    )
    assert leaks and all(item["code"] == "answer-leak" for item in leaks)


def _multi_scene_spec(scene_blocks: list[list[dict]]) -> dict:
    return {
        "title": "测试课",
        "summary": "一句话",
        "narration": [
            {"id": f"s{i + 1}", "text": "这一句旁白用来演示。"}
            for i in range(len(scene_blocks))
        ],
        "scenes": [
            {
                "voice": f"s{i + 1}",
                "frames": 300,
                "blocks": blocks,
                "beats": [{"say": "这一句旁白用来演示。", "reveal": [0]}],
            }
            for i, blocks in enumerate(scene_blocks)
        ],
    }


def test_text_only_science_lesson_is_flagged_for_visual_repair() -> None:
    spec = _multi_scene_spec([
        [{"type": "text", "text": "先看题目。"}],
        [{"type": "formula", "latex": "I = U / R"}],
        [{"type": "card", "title": "公式", "text": "欧姆定律"}],
        [{"type": "bullets", "items": ["看条件", "代数据"]}],
        [{"type": "table", "headers": ["量"], "rows": [["电流"]]}],
        [{"type": "text", "text": "最后总结。"}],
    ])
    diagnostics = check_content(spec, question="欧姆定律：电流与电压、电阻的关系")
    assert _codes(diagnostics) == ["visual-too-sparse"]
    assert "图形" in diagnostics[0]["message"]


def test_visual_ratio_gate_accepts_enough_figure_scenes() -> None:
    # 7 scenes -> ceil(0.4 * 7) = 3 visual scenes; flow counts as a process figure.
    spec = _multi_scene_spec([
        [{"type": "circuit", "parts": []}],
        [{"type": "text", "text": "说明。"}],
        [{"type": "flow", "steps": [{"title": "第一步"}]}],
        [{"type": "formula", "latex": "R = U / I"}],
        [{"type": "numberline", "min": 0, "max": 5, "step": 1}],
        [{"type": "text", "text": "收束。"}],
        [{"type": "text", "text": "练习。"}],
    ])
    assert check_content(spec, question="探究电流与电压的关系") == []


def test_sparse_visuals_are_flagged_but_non_visual_topic_is_left_alone() -> None:
    sparse = _multi_scene_spec([
        [{"type": "chart", "chartType": "bar", "labels": ["a"], "values": [1]}],
        [{"type": "text", "text": "一。"}],
        [{"type": "text", "text": "二。"}],
        [{"type": "text", "text": "三。"}],
        [{"type": "text", "text": "四。"}],
    ])
    assert _codes(check_content(sparse, question="物理实验数据分析")) == [
        "visual-too-sparse"
    ]
    # Poetry appreciation has no meaningful visual relation: no forced figure.
    prose = _multi_scene_spec([
        [{"type": "text", "text": "一。"}],
        [{"type": "text", "text": "二。"}],
        [{"type": "text", "text": "三。"}],
        [{"type": "text", "text": "四。"}],
    ])
    assert check_content(prose, question="赏析古诗的意境与手法") == []


def test_visual_variety_gate_flags_single_template_lesson() -> None:
    from deeptutor.agents.video_lesson.content_check import check_visual_variety

    flow = {"type": "flow", "steps": [{"title": "一步"}]}
    spec = {
        "scenes": [
            {"blocks": [flow]},
            {"blocks": [flow]},
            {"blocks": [flow]},
            {"blocks": [flow]},
        ]
    }
    diagnostics = check_visual_variety(spec)
    assert [item["code"] for item in diagnostics] == ["visual-too-uniform"]


def test_visual_variety_gate_accepts_mixed_blocks() -> None:
    from deeptutor.agents.video_lesson.content_check import check_visual_variety

    spec = {
        "scenes": [
            {"blocks": [{"type": "flow", "steps": [{"title": "一步"}]}]},
            {"blocks": [{"type": "table", "headers": ["a"], "rows": [["b"]]}]},
            {"blocks": [{"type": "card", "title": "结论", "text": "x=2"}]},
            {"blocks": [{"type": "text", "text": "练习"}]},
        ]
    }
    assert check_visual_variety(spec) == []


def test_unit_conversion_diagnostic_and_deliberate_error():
    spec = _spec([{"type":"card", "title":"换算", "text":"2平方米=200平方厘米"}])
    assert "unit-conversion" in _codes(check_content(spec))
    spec["scenes"][0]["heading"] = "错解分析"
    assert "unit-conversion" not in _codes(check_content(spec))
    spec["scenes"][0]["heading"] = "验证"
    spec["scenes"][0]["blocks"][0]["text"] = "2平方米=20000平方厘米"
    assert "unit-conversion" not in _codes(check_content(spec))
