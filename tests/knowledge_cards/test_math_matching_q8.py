"""Q8 刍甍外接球 matching regression: math subject lock + hybrid fallback."""

from __future__ import annotations

from deeptutor.services.knowledge_cards.match import (
    detect_subject,
    match_question,
    match_question_detailed,
)
from deeptutor.services.knowledge_cards.runtime_context import card_for_question


Q8 = (
    "《九章算术》是我国古代著名的数学著作，书中记载有几何体“刍甍”。现有一个刍甍如图所示，"
    "底面ABCD为正方形，EF∥平面ABCD，四边形ABFE，CDEF为两个全等的等腰梯形，"
    "EF=1/2 AB=2，且AE=√6，则此刍甍的外接球的表面积为 "
    "A. 60π B. 64π C. 68π D. 72π"
)
DEEP = (
    "请一步一步讲这道题：\n读图要求：若题中有图，先用一句话说明图中关键角、线段和介质的定义；"
    "几何关系写完后用选项或常识回代检查。\n题目：" + Q8
)
VIDEO = "请把这道题做成一段简短讲解视频/课件：先提示思路，再分步讲解，最后总结方法。\n\n题目：" + Q8


def test_q8_detected_as_math_not_chemistry_formula() -> None:
    assert detect_subject(Q8) == "math"
    assert detect_subject("ABCD是正方形，EF平行平面ABCD，求外接球表面积") == "math"


def test_q8_matches_external_sphere_card_in_all_handoffs() -> None:
    for text in (Q8, DEEP, VIDEO):
        hits = match_question(text, top_k=3)
        assert hits and hits[0][0]["id"] == "math-s073", [(c["id"], s) for c, s in hits]
        card = card_for_question(text)
        assert card and card["id"] == "math-s073"


def test_q8_detailed_returns_option_matches() -> None:
    detail = match_question_detailed(Q8, top_k=3)
    assert detail["matches"][0][0]["id"] == "math-s073"
    assert set(detail["option_matches"]) == {"A", "B", "C", "D"}


def test_noise_queries_still_refused() -> None:
    assert match_question("计算 -7+3-(-5)", top_k=3) == []
    assert match_question("今天天气真不错啊朋友们", top_k=3) == []
    assert match_question("好的", top_k=3) == []
