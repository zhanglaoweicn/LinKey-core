"""题干提取 / 规范化：路由与解法卡共用同一套口径。"""

from __future__ import annotations

from deeptutor.services.question_text import (
    canonical_question_hash,
    canonicalize_question,
    extract_answer,
    extract_question_text,
)

QUESTION = "先化简，再求值：(3x+2x²-1)-(x+3x²)，其中x=1。"


def test_extract_strips_mistake_handoff_context() -> None:
    raw = (
        "Explain this problem step by step:\n"
        f"{QUESTION}\n"
        "我当时的作答：-2\n"
        "我自己觉得的错因：概念记混了"
    )
    assert extract_question_text(raw) == QUESTION


def test_extract_uses_last_question_marker() -> None:
    raw = (
        "请用图示/动画讲清楚这道题：先拆条件，再画图或动态演示关键变化，最后给答案。\n\n"
        f"题目：{QUESTION}"
    )
    assert extract_question_text(raw) == QUESTION


def test_extract_keeps_a_plain_question() -> None:
    assert extract_question_text(QUESTION) == QUESTION


def test_canonical_hash_folds_formatting_but_not_math() -> None:
    spaced = "先化简，再求值：（3x + 2x² - 1） - (x + 3x²)，其中 x = 1。"
    assert canonicalize_question(spaced) == canonicalize_question(QUESTION)
    assert canonical_question_hash(spaced) == canonical_question_hash(QUESTION)
    # 上标与 ^2 等价；不能因为 NFKC 把 x² 压成 x2。
    assert canonicalize_question("x²") == canonicalize_question("x^2")
    assert canonicalize_question("x²") != canonicalize_question("x2")


def test_extract_answer_ignores_hint_mode_blanks() -> None:
    assert extract_answer("推导……\n答案：-1") == "-1"
    assert extract_answer("过程……\n答案：____") == ""
    assert extract_answer("第一步\n结果是 3") == "结果是 3"
