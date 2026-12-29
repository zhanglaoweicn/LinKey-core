"""单题框选：小问 (1)(2) 必须合并回同一条 problem。"""

from __future__ import annotations

from deeptutor.api.routers.homework import _merge_single_crop_problems


def _problem(text: str, bbox: list[float], confidence: float = 0.9) -> dict:
    return {"question_text": text, "bbox": bbox, "confidence": confidence}


def test_merges_sub_questions_of_one_problem():
    problems = [
        _problem("22.李叔叔买了一套新房，请解答下列问题:", [0.10, 0.64, 0.82, 0.22], 0.8),
        _problem("(1)用含x的式子表示这套新房的面积;", [0.11, 0.86, 0.67, 0.04], 0.4),
        _problem("(2)若每铺1m2地板砖的费用为120元，求总费用", [0.11, 0.89, 0.67, 0.03], 0.2),
    ]
    merged = _merge_single_crop_problems(problems)
    assert len(merged) == 1
    text = merged[0]["question_text"]
    assert "请解答下列问题" in text
    assert "(1)" in text and "(2)" in text
    # bbox 取并集，覆盖题干 + 两个小问
    assert merged[0]["bbox"] == [0.10, 0.64, 0.82, 0.28]
    # 置信度取最保守值
    assert merged[0]["confidence"] == 0.2


def test_keeps_two_distinct_main_questions():
    problems = [
        _problem("1.第一题", [0.1, 0.1, 0.5, 0.1]),
        _problem("2.第二题", [0.1, 0.3, 0.5, 0.1]),
    ]
    assert len(_merge_single_crop_problems(problems)) == 2


def test_single_problem_is_untouched():
    problem = _problem("1.只有一道题", [0.1, 0.1, 0.5, 0.1])
    assert _merge_single_crop_problems([problem]) == [problem]


def test_merges_dict_bboxes():
    problems = [
        {"question_text": "1.题干", "bbox": {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.1}},
        {"question_text": "(1)小问", "bbox": {"x": 0.1, "y": 0.25, "w": 0.4, "h": 0.1}},
    ]
    merged = _merge_single_crop_problems(problems)
    assert len(merged) == 1
    assert merged[0]["bbox"] == {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.25}
