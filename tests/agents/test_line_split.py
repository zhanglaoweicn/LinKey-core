"""行级切题：题号单调递增、吞位修复、块文本归属。

这些规则都是从两张真卷上反推出来的，每条都对应一次实际切错：
- 不做单调递增 → 手写过程里的「1. 2. 3.」全被当成新题
- 吞位修复泛化成 n + 10k → 手写「4.」在 21 之后被抬成 24
- 用「块落在哪个题的框里」归属 → 上一题的框吃掉下一题的块
- 用「距离最近」兜底归属无题号块 → 第 18 题的 (2) 小问被塞进第 19 题
"""

from __future__ import annotations

from deeptutor.agents.homework_reader.line_split import (
    merge_skeleton_with_blocks,
    missing_numbers,
    needs_fallback,
    question_numbers,
    split_lines,
)


def _ln(text: str, x: int, y: int, w: int = 600, h: int = 40) -> dict:
    return {"text": text, "left": x, "top": y, "width": w, "height": h}


def _two_column_page() -> list[dict]:
    """左栏 1/2/3，右栏 4/5；坐标 1200×1600。"""
    return [
        _ln("第 2 章 整式及其加减", 60, 40),
        _ln("1.下列代数式书写规范的是", 60, 200),
        _ln("A. a×3 B. 2n", 60, 240),
        _ln("2.表示 a 与 b 的和的 2 倍", 60, 400),
        _ln("3.代数式 2ab 中单项式有", 60, 600),
        _ln("4.单项式 -ab2 的系数是", 640, 200),
        _ln("5.不能合并的是", 640, 400),
    ]


def test_two_column_page_reads_left_before_right():
    """两栏卷按「左栏从上到下，再右栏」排，不能按 y 混排。"""
    res = split_lines(_two_column_page(), 1200, 1600)
    assert question_numbers(res["problems"]) == [1, 2, 3, 4, 5]
    assert res["problems"][0]["question_text"].startswith("1.")


def test_page_starting_at_18_does_not_invent_1_to_17():
    """从 18 起头的页（整卷的第 2 页）不能被当成「缺 1–17」。"""
    lines = [
        _ln("18.(12分)先化简，再求值", 60, 100),
        _ln("19.(8分)在求代数式的值", 60, 400),
        _ln("20.(10分)一块三角尺", 640, 100),
        _ln("21.(12分)阅读理解", 640, 400),
    ]
    res = split_lines(lines, 1200, 1600)
    assert question_numbers(res["problems"]) == [18, 19, 20, 21]
    assert missing_numbers(res["problems"]) == []


def test_handwritten_ordinals_do_not_open_questions():
    """手写解题过程里的「1.」「2.」不能开新题（真卷 zuo01 有 6 处）。"""
    lines = [
        _ln("18.(12分)先化简", 60, 100),
        _ln("1.原式 = 4a+3a2", 60, 150),
        _ln("2.合并同类项", 60, 200),
        _ln("3.代入得 -2", 60, 250),
        _ln("19.(8分)第二题", 60, 400),
    ]
    res = split_lines(lines, 1200, 1600)
    assert question_numbers(res["problems"]) == [18, 19]
    assert len(res["dropped"]) == 3
    assert "1.原式" in res["problems"][0]["question_text"]


def test_swallowed_leading_digit_is_repaired_and_text_follows():
    """「10.」被切掉首位成「0.」：题号补成 10，**题干也要跟着改**。

    只改内部字段的话，下游（缺号重读/题卡/溯源）从题干读题号会得到 0 号题。
    """
    lines = [
        _ln("9.前一题", 60, 100),
        _ln("0.若 x-2y=-3，则代数式 5-x+2y 的值是", 60, 300),
        _ln("12.后一题（跳号）", 640, 100),
        _ln("13.再后一题", 640, 300),
    ]
    res = split_lines(lines, 1200, 1600)
    nums = question_numbers(res["problems"])
    assert nums == [9, 10, 12, 13], nums
    assert res["problems"][1]["question_text"].startswith("10."), res["problems"][1]["question_text"][:20]


def test_swallowed_fix_does_not_promote_small_handwritten_numbers():
    """吞位修复只认 0；手写「4.」在 21 之后不能变成 24。"""
    lines = [
        _ln("21.阅读理解", 60, 100),
        _ln("4.所以 m+n=7", 60, 150),
        _ln("22.文具店", 60, 400),
    ]
    res = split_lines(lines, 1200, 1600)
    assert question_numbers(res["problems"]) == [21, 22]


def test_single_column_page_is_not_split_in_half():
    """单栏竖版卷（行都从左边起）不能因为「右半边也有字」就判成双栏。"""
    lines = [_ln(f"{n}.题目 {n} 很长很长很长很长很长很长很长很长", 60, 100 * n) for n in range(1, 6)]
    res = split_lines(lines, 1200, 1600)
    assert question_numbers(res["problems"]) == [1, 2, 3, 4, 5]


def test_merge_uses_block_number_not_position():
    """块文本按自带题号配对：第 2 题的块不能因为坐标重叠被塞给第 1 题。"""
    lines = [
        _ln("1.第一题", 60, 100),
        _ln("2.第二题", 60, 300),
    ]
    skeleton = split_lines(lines, 1200, 1600)["problems"]
    blocks = [
        # 坐标故意与第 1 题重叠，但文本是第 2 题
        {"question_text": "2.第二题干净文本 A.1 B.2", "bbox": [0.05, 0.07, 0.5, 0.05], "options": {"A": "1"}},
    ]
    merged = merge_skeleton_with_blocks(skeleton, blocks)
    assert merged[0]["question_text"].startswith("1."), merged[0]["question_text"]
    assert "干净文本" in merged[1]["question_text"]
    assert "2." not in merged[1]["question_text"].split("干净文本")[0].replace("2.第二题", "")


def test_merge_skips_blocks_without_number():
    """无题号的块不做兜底归属——错配会把别的题的题干安到这题上。"""
    lines = [_ln("18.第 18 题", 60, 100), _ln("19.第 19 题", 60, 400)]
    skeleton = split_lines(lines, 1200, 1600)["problems"]
    blocks = [{"question_text": "（2）-xy+(10xy-3x2)", "bbox": [0.05, 0.08, 0.5, 0.04]}]
    merged = merge_skeleton_with_blocks(skeleton, blocks)
    assert "10xy" not in merged[1]["question_text"]
    assert merged[1]["question_text"].startswith("19.")


def test_merge_assigns_ids_from_question_number():
    """骨架题必须自带 id，否则归档后点开报「找不到题目」。"""
    lines = [_ln("7.第七题", 60, 100)]
    merged = merge_skeleton_with_blocks(split_lines(lines, 1200, 1600)["problems"], [])
    assert merged[0]["id"] == "q7"
    assert "_head_y" not in merged[0]


def test_gate_flags_two_missing_numbers():
    """缺 2 个以上题号 → 判定切题不可信，交给视觉通道兜底。"""
    problems = [{"question_text": f"{n}.题", "_qno": n} for n in (1, 2, 5)]
    need, why = needs_fallback(problems)
    assert need is True
    assert "缺 2 个" in why


def test_gate_accepts_single_missing_number():
    """缺 1 个可以接受——由缺号重读闭环补，不必整页重走视觉模型。"""
    problems = [{"question_text": f"{n}.题", "_qno": n} for n in (1, 2, 3, 5)]
    need, why = needs_fallback(problems)
    assert need is False, why


def test_gate_rejects_empty_and_duplicated():
    """没有任何题号 / 题号重复（同题切两块）都要兜底。"""
    assert needs_fallback([])[0] is True
    dup = [{"question_text": "3.题", "_qno": 3}, {"question_text": "3.题", "_qno": 3}]
    assert needs_fallback(dup)[0] is True


def test_real_paper_zuo02_splits_16_of_17():
    """回归钉住：真实卷（第 2 章基础卷）行级能切出 1–17 中的 16 个。"""
    import json
    from pathlib import Path

    from PIL import Image

    fixture = Path("D:/linktutor/.tmp-e2e/lines-zuo02-accurate.json")
    if not fixture.exists():
        import pytest

        pytest.skip("真卷行级 fixture 不在（一次性探测产物）")
    lines = json.loads(fixture.read_text(encoding="utf-8"))["lines"]
    width, height = Image.open("D:/linktutor/zuo02.jpg").size
    res = split_lines(lines, width, height)
    nums = question_numbers(res["problems"])
    assert len(nums) == 16, nums
    assert nums[:10] == list(range(1, 11))
    assert missing_numbers(res["problems"]) == [11]
