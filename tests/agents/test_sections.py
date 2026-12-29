"""大题分节与分值识别：印刷标题行的解析、节内派发、单题分值覆盖。

三个来源的真实格式：
- 「一、选择题（本大题共 10 小题，每小题 3 分，共 30 分）」
- 「二、填空题（每题 2 分，共 16 分）」
- 「三、解答题（共 44 分）」——没写每题多少，也不写小题数：不给分值
"""

from __future__ import annotations

from deeptutor.agents.homework_reader.line_split import split_lines
from deeptutor.agents.homework_reader.sections import (
    apply_sections,
    group_problems,
    parse_section_header,
    question_points,
)


def _ln(text: str, x: int, y: int, w: int = 600, h: int = 40) -> dict:
    return {"text": text, "left": x, "top": y, "width": w, "height": h}


def test_parse_per_question_points():
    hit = parse_section_header("一、选择题（本大题共 10 小题，每小题 3 分，共 30 分）")
    assert hit is not None
    assert hit["section"] == "一、选择题"
    assert hit["kind"] == "choice"
    assert hit["per_points"] == 3.0
    assert hit["total_points"] == 30.0
    assert hit["count"] == 10


def test_parse_derives_per_points_from_total():
    """没写每题多少，但有「共 12 小题，满分 60 分」→ 5 分/题。"""
    hit = parse_section_header("二、填空题（本大题共 12 小题，满分 60 分）")
    assert hit is not None
    assert hit["per_points"] == 5.0


def test_parse_refuses_uneven_division():
    """30 / 8 = 3.75：除不尽说明串行了，宁可不给分值。"""
    hit = parse_section_header("三、解答题（本大题共 8 小题，共 30 分）")
    assert hit is not None
    assert hit["per_points"] is None
    assert hit["total_points"] == 30.0


def test_question_number_line_is_not_a_section():
    """「1. 下列代数式…」是最常见的误判陷阱：序号后没有题型词。"""
    assert parse_section_header("1.下列代数式书写规范的是") is None
    assert parse_section_header("12、计算：3+5=") is None


def test_english_and_chinese_paren_styles():
    assert parse_section_header("（一）计算题（每题 6 分，共 24 分）") is not None
    assert parse_section_header("Ⅳ. 实验题（共 20 分）") is not None


def test_question_points_from_stem():
    # 题号后直接标分值，是最常见的排版（「18.(12分)」）
    assert question_points("18.(12分)先化简，再求值") == 12.0
    assert question_points("18. 先化简，再求值（本题 12 分）") == 12.0
    assert question_points("19. 解方程（本小题满分 8 分）") == 8.0
    # 子题号不是分值
    assert question_points("20. 阅读材料，完成(1)(2)两问") is None
    # 「2 分钟」不是分值
    assert question_points("小明走了（2 分钟）后到达") is None


def test_split_lines_tags_sections_and_points():
    """行级切题：标题行切节，节内每题带 section 与 points，标题不进题干。"""
    lines = [
        _ln("八年级数学 期中卷", 200, 30),
        _ln("一、选择题（每题 3 分，共 6 分）", 60, 120),
        _ln("1.下列各数中最小的是", 60, 180),
        _ln("A. -2 B. 0", 60, 220),
        _ln("2.计算 2+3 的结果是", 60, 300),
        _ln("二、解答题（共 20 分）", 60, 400),
        _ln("3.解方程 x+1=3", 60, 460),
    ]
    res = split_lines(lines, 1200, 1600)
    probs = res["problems"]
    assert [p["question_text"].split("\n")[0][0] for p in probs] == ["1", "2", "3"]
    assert probs[0]["section"] == "一、选择题"
    assert probs[0]["section_kind"] == "choice"
    assert probs[0]["points"] == 3.0
    assert probs[1]["section"] == "一、选择题"
    assert probs[2]["section"] == "二、解答题"
    assert probs[2]["section_kind"] == "solve"
    # 「共 20 分」但没说几小题 → 不给分值，别瞎猜
    assert probs[2].get("points") is None
    # 标题行不能被并进第 1 题题干
    assert "选择题（每题" not in probs[0]["question_text"]
    assert len(res["sections"]) == 2


def test_split_lines_title_glued_to_question_one():
    """标题行与题 1 粘成一行时，题 1 不能被吃掉。"""
    lines = [
        _ln("一、选择题（每题 3 分，共 30 分）1.下列各数中最小的是", 60, 120),
        _ln("2.计算 2+3 的结果是", 60, 300),
    ]
    res = split_lines(lines, 1200, 1600)
    probs = res["problems"]
    assert len(probs) == 2
    assert probs[0]["question_text"].startswith("1.")
    assert probs[0]["section"] == "一、选择题"
    assert probs[0]["points"] == 3.0


def test_apply_sections_for_vision_channel():
    """视觉通道：标题被并进第 1 题题干，裁之前先把节信息记到题上。"""
    probs = [
        {"question_text": "一、选择题（每题 2 分，共 8 分）\n1.下列各数中最小的是"},
        {"question_text": "2.计算 2+3 的结果是"},
        {"question_text": "三、解答题（本题 10 分）"},
    ]
    apply_sections(probs)
    assert probs[0]["section"] == "一、选择题"
    assert probs[0]["points"] == 2.0
    assert probs[1]["section"] == "一、选择题"
    assert probs[1]["points"] == 2.0
    assert probs[2]["section"] == "三、解答题"
    assert probs[2]["points"] == 10.0


def test_apply_sections_keeps_existing_section():
    """已有 section（OCR 通道）不能被文本猜测覆盖。"""
    probs = [
        {"question_text": "1.题一", "section": "二、填空题", "points": 2.0},
        {"question_text": "一、选择题（每题 5 分）"},
    ]
    apply_sections(probs)
    assert probs[0]["section"] == "二、填空题"
    assert probs[0]["points"] == 2.0


def test_group_problems_keeps_order_and_ungrouped():
    probs = [
        {"text": "1.题一", "section": "一、选择题", "points": 3},
        {"text": "2.题二", "section": "一、选择题", "points": 3},
        {"text": "3.题三", "section": "二、填空题", "points": 2},
        {"text": "4.题四"},
    ]
    groups = group_problems(probs)
    assert [g["section"] for g in groups] == ["一、选择题", "二、填空题", ""]
    assert [len(g["problems"]) for g in groups] == [2, 1, 1]
    assert groups[0]["kind"] == "choice"
    assert groups[1]["kind"] == "blank"


# ── 骨架覆盖闸门：只认出前半页时不能替换块 ────────────────────────────────


def _blocks(nums: list[int]) -> list[dict]:
    return [{"question_text": f"{n}.题干", "bbox": [0.1, 0.1, 0.5, 0.05]} for n in nums]


def test_skeleton_gate_rejects_half_page():
    """块到 22 题、骨架只到 6 题 → 不能用骨架（真机 zuo02 只回来 6 题）。"""
    from deeptutor.agents.homework_reader.line_split import skeleton_worth_replacing

    ok, why = skeleton_worth_replacing(_blocks([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 16]), _blocks([1, 2, 3, 4, 5, 6]))
    assert not ok
    assert "骨架只到第 6 题" in why


def test_skeleton_gate_allows_full_page():
    """骨架与块覆盖同一范围 → 可以用骨架（题号更准，块数会因选项拆块偏多）。"""
    from deeptutor.agents.homework_reader.line_split import skeleton_worth_replacing

    ok, _ = skeleton_worth_replacing(
        _blocks([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]),
        _blocks([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]),
    )
    assert ok


def test_skeleton_gate_rejects_tiny_skeleton():
    """首尾题号都一样、但中间大半没切出来 → 保守保留块。"""
    from deeptutor.agents.homework_reader.line_split import skeleton_worth_replacing

    ok, why = skeleton_worth_replacing(
        _blocks([1, 2, 3, 4, 5, 6, 7, 8, 9]),
        _blocks([1, 9]),
    )
    assert not ok
    assert "远少于" in why


def test_skeleton_gate_allows_small_page():
    """小题数（2 块 2 题）不该被「六成」规则误伤。"""
    from deeptutor.agents.homework_reader.line_split import skeleton_worth_replacing

    ok, _ = skeleton_worth_replacing(_blocks([1, 2]), _blocks([1, 2]))
    assert ok


# ── 位置归属：骨架不被采用时，用标题行给块补分节 ───────────────────────────


def test_assign_sections_by_layout_single_column():
    from deeptutor.agents.homework_reader.line_split import assign_sections_to_blocks

    sections = [
        {"section": "一、选择题", "section_no": "一", "kind": "choice", "per_points": 3, "top": 0.2, "col": 0},
        {"section": "二、填空题", "section_no": "二", "kind": "blank", "per_points": 2, "top": 0.6, "col": 0},
    ]
    blocks = [
        {"question_text": "1.题", "bbox": [0.05, 0.25, 0.5, 0.05]},
        {"question_text": "2.题", "bbox": [0.05, 0.35, 0.5, 0.05]},
        {"question_text": "13.题", "bbox": [0.05, 0.65, 0.5, 0.05]},
    ]
    assert assign_sections_to_blocks(blocks, sections) == 3
    assert blocks[0]["section"] == "一、选择题"
    assert blocks[1]["points"] == 3
    assert blocks[2]["section"] == "二、填空题"
    assert blocks[2]["points"] == 2


def test_assign_sections_respects_columns():
    """双栏页：左栏块归左栏标题，右栏块归右栏标题（两栏标题 y 相同）。"""
    from deeptutor.agents.homework_reader.line_split import assign_sections_to_blocks

    sections = [
        {"section": "一、选择题", "kind": "choice", "per_points": 3, "top": 0.18, "col": 0},
        {"section": "二、填空题", "kind": "blank", "per_points": 2, "top": 0.18, "col": 1},
    ]
    blocks = [
        {"question_text": "1.题", "bbox": [0.05, 0.30, 0.4, 0.05]},
        {"question_text": "13.题", "bbox": [0.55, 0.30, 0.4, 0.05]},
    ]
    assert assign_sections_to_blocks(blocks, sections, two_column=True) == 2
    assert blocks[0]["section"] == "一、选择题"
    assert blocks[1]["section"] == "二、填空题"


def test_assign_sections_before_first_header():
    """第一个大题标题之前的块（卷头残留）不归任何组。"""
    from deeptutor.agents.homework_reader.line_split import assign_sections_to_blocks

    sections = [{"section": "一、选择题", "kind": "choice", "per_points": 3, "top": 0.4, "col": 0}]
    blocks = [{"question_text": "1.题", "bbox": [0.05, 0.1, 0.5, 0.05]}]
    assert assign_sections_to_blocks(blocks, sections) == 0
    assert "section" not in blocks[0]
