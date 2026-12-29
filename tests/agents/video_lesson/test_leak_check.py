"""The answer-leak audit — the machine check behind the「先算一遍」pause.

OpenMAIC's POE skill guards the same boundary with prose instructions to an
agent ("check page titles, other questions, options, narration, cover
thumbnails for leaks"); we hold it in code. These tests protect the three
properties that make the check trustworthy:

1. *It actually catches leaks* — the answer value, the option letter and the
   key conclusion word each count, in block text and in narration alike.
2. *It does not cry wolf* — a number the question itself contains is given
   data, not a leaked answer, and a letter the question uses as a figure label
   ("点A") is not an option letter. Every false positive costs a full repair
   round of generation budget, so ambiguity resolves toward "not a leak".
3. *It fails open* — no think beat (no established pause) or no answer
   available (board solve failed) means the audit passes, never blocks.
"""

from __future__ import annotations

from deeptutor.agents.video_lesson.leak_check import (
    answer_entities,
    check_answer_leak,
    extract_answer,
)


def _spec(scenes: list[dict]) -> dict:
    return {"scenes": scenes}


def _scene(blocks: list[dict], beats: list[dict] | None = None) -> dict:
    scene: dict = {"blocks": blocks}
    if beats is not None:
        scene["beats"] = beats
    return scene


# ─────────────────────────── 答案抽取 ───────────────────────────


def test_extracts_the_answer_line_from_board_markdown():
    board = "**答案：A（拉瓦锡）**\n\n1. 先看题干条件……"
    assert extract_answer(board) == "A（拉瓦锡）"


def test_extracts_equation_answers_without_bold_markers():
    assert extract_answer("**答案：x = 7**\n1. ……") == "x = 7"


def test_a_missing_marker_or_a_blank_answer_skips_the_audit():
    assert extract_answer("1. 没有结论行\n2. ……") == ""
    assert extract_answer("**答案：____**") == ""


def test_entities_cover_letter_content_and_equation_forms():
    assert "A" in answer_entities("A（拉瓦锡）")
    assert "拉瓦锡" in answer_entities("A（拉瓦锡）")
    assert "x=7" in answer_entities("x = 7")
    assert "34" in answer_entities("34人")
    # 单个数字不作为裸实体——误报成本高于漏报（见模块 docstring）。
    assert "7" not in answer_entities("x = 7")


# ─────────────────────────── 泄露判定 ───────────────────────────


def test_block_text_before_the_pause_is_a_leak():
    spec = _spec(
        [
            _scene([{"type": "text", "text": "已知条件……"}]),
            _scene([{"type": "card", "title": "结论", "text": "所以答案是 34 人"}]),
            _scene(
                [{"type": "text", "text": "完整解答……"}],
                beats=[{"say": "你自己先算一遍", "think": 45}],
            ),
            _scene([{"type": "text", "text": "解得 34 人，符合题意"}]),
        ]
    )
    leaks = check_answer_leak(spec, "34人", "某班共有若干人……")
    assert len(leaks) == 1
    assert leaks[0]["code"] == "answer-leak"
    assert "scenes[1]" in leaks[0]["path"]


def test_narration_leaks_are_caught_too():
    spec = _spec(
        [
            _scene([], beats=[{"say": "我们直接算出答案是 9.8"}]),
            _scene([], beats=[{"say": "你自己先算一遍", "think": 30}]),
        ]
    )
    leaks = check_answer_leak(spec, "9.8", "重力加速度是多少？")
    assert len(leaks) == 1
    assert "beats[0].say" in leaks[0]["path"]


def test_a_given_number_in_the_question_is_not_a_leak():
    """答案恰好等于题面已知数时，暂停前的 34 是条件，不是泄底。"""
    spec = _spec(
        [
            _scene([{"type": "text", "text": "题目给了 34 个苹果……"}]),
            _scene([], beats=[{"say": "先算一遍", "think": 30}]),
        ]
    )
    assert check_answer_leak(spec, "34", "小明有 34 个苹果，吃掉几个？") == []


def test_an_answer_after_the_pause_is_fine():
    spec = _spec(
        [
            _scene([{"type": "text", "text": "方法讲完了"}]),
            _scene([], beats=[{"say": "你自己先算一遍", "think": 30}]),
            _scene([{"type": "text", "text": "解得 x=7"}]),
        ]
    )
    assert check_answer_leak(spec, "x=7", "解方程") == []


def test_no_think_beat_means_no_boundary_and_no_audit():
    spec = _spec([_scene([{"type": "text", "text": "答案是 34"}])])
    assert check_answer_leak(spec, "34", "解方程") == []


def test_a_figure_label_letter_in_the_question_is_not_an_option_leak():
    """题面用「点A」作顶点标签时，字母 A 是图形记号——带图选择题不能因此白烧一轮。"""
    spec = _spec(
        [
            _scene([{"type": "text", "text": "连接点A和点B，观察三角形"}]),
            _scene([], beats=[{"say": "选哪个？先自己算一遍", "think": 30}]),
        ]
    )
    assert check_answer_leak(spec, "A", "如图，点A、点B在圆上……选哪个？") == []


def test_the_option_letter_still_fires_without_a_figure_label():
    spec = _spec(
        [
            _scene([{"type": "text", "text": "本题应选A"}]),
            _scene([], beats=[{"say": "你自己先判断一下", "think": 30}]),
        ]
    )
    leaks = check_answer_leak(spec, "A（拉瓦锡）", "拉瓦锡得出了什么结论？")
    assert len(leaks) == 1


def test_multiple_hits_in_one_text_collapse_to_one_diagnostic():
    spec = _spec(
        [
            _scene([{"type": "text", "text": "所以 x=7，即 7"}]),
            _scene([], beats=[{"say": "先算一遍", "think": 30}]),
        ]
    )
    leaks = check_answer_leak(spec, "x=7", "解方程")
    assert len(leaks) == 1


def test_board_failure_fails_open():
    """板书失败 → extract_answer 为空 → 调用方跳过审计，课件照常出。"""
    assert extract_answer("") == ""
    # check_answer_leak 对空答案同样返回空（无实体可查）。
    assert check_answer_leak(_spec([_scene([], beats=[{"say": "s", "think": 30}])]), "", "q") == []


# ─────────────────────────── 提示词契约 ───────────────────────────


def test_both_prompts_carry_the_leak_red_line_and_the_variant_ending():
    """机器审计之外，红线和变式收尾也要写进提示词——审计只兜底，预防靠提示词。"""
    prompts = (
        __file__.split("tests")[0].replace("\\", "/") + "deeptutor/agents/video_lesson/prompts"
    )
    from pathlib import Path

    base = Path(prompts)
    zh = (base / "zh" / "scene_spec.md").read_text(encoding="utf-8")
    en = (base / "en" / "scene_spec.md").read_text(encoding="utf-8")
    assert "泄露红线" in zh and "变式练习" in zh
    assert "machine-audited" in en and "variant exercise" in en


def test_the_tutor_discipline_carries_the_zpd_fading_rules():
    from deeptutor.capabilities.k12_tutor.prompts import DISCIPLINE

    assert "同构不同数" in DISCIPLINE
    assert "已看解答" in DISCIPLINE
    # 支持选择表四档位齐备
    assert "没注意到关键条件" in DISCIPLINE
    assert "必要知识缺失" in DISCIPLINE
