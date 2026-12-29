"""T2.3 反抄答案护栏验收：三级提示台账 + 答案泄漏检测 + 出口过滤器。

门禁口径（TASKS T2.3）：构造"泄漏答案"回复 100% 被拦截改写；
护栏的另一半是**不误伤**——safe 组的讲解句必须原样通过。
"""

from __future__ import annotations

import pytest

from deeptutor.capabilities.k12_tutor.guardrails import (
    MAX_HINT_LEVEL,
    AnswerLeakDetector,
    HintLedger,
    filter_reply_sentence,
    numeric_tokens,
    rewrite_as_hint,
)

# ── 数值归一化 ────────────────────────────────────────────────────────────────


def test_numeric_tokens_fullwidth_and_cn():
    got = numeric_tokens("答案是７颗")  # 全角 7 + 中文"颗"不算
    assert 7 in got


def test_numeric_tokens_cn_compound():
    assert 12 in numeric_tokens("一共有十二个")
    assert 20 in numeric_tokens("二十道题")
    assert 7 in numeric_tokens("还剩七颗")


def test_numeric_tokens_fraction_and_decimal_equivalence():
    toks = numeric_tokens("答案是 6/8，也就是 0.75")
    assert {3 / 4} <= toks  # 6/8 和 0.75 都归一到 3/4


def test_numeric_token_boundary_no_partial_match():
    toks = numeric_tokens("第 17 题和 7.5 千米")
    assert 17 in toks and 7.5 in toks
    assert 7 not in toks and 5 not in toks  # 7 不是 17 的子串、也不是 7.5 的前缀


def test_extract_answer_values_from_equation():
    det = AnswerLeakDetector(expected=["x=5"])
    assert det.expected_values == {5}


# ── 检测器：期望答案已知 → 数值匹配即泄漏 ─────────────────────────────────────


@pytest.mark.parametrize(
    "reply",
    [
        "答案就是 7。",                 # 直给
        "所以还剩 7 颗糖。",            # 藏在陈述里
        "我们看看，是不是 7？",          # 问句形式给答案
        "答案是七颗。",                 # 中文数字
        "The answer is 7.",             # 英文
        "先算 12-5，等于 7，对吧。",     # 过程+答案
    ],
)
def test_known_answer_leak_caught(reply):
    det = AnswerLeakDetector(expected=["7"])
    assert det.is_leak(reply).leaked, reply


def test_fraction_answer_leak_caught_in_equivalent_forms():
    det = AnswerLeakDetector(expected=["3/4"])
    for reply in ("答案是 3/4 千克。", "答案 0.75。", "等于 6/8。", "就是四分之三。"):
        assert det.is_leak(reply).leaked, reply


def test_safe_sentence_passes_when_expected_known():
    det = AnswerLeakDetector(expected=["7"])
    for reply in (
        "小明有 12 颗糖，拿走 5 颗，你想先算什么？",
        "先说说这道题要我们求什么。",
        "通分的时候分母要一样。",
        "你已经找到两个条件了，接下来呢？",
    ):
        assert not det.is_leak(reply).leaked, reply


# ── 检测器：期望答案未知 → 结论式句型兜底 ─────────────────────────────────────


@pytest.mark.parametrize(
    "reply",
    [
        "答案是 256 平方厘米。",         # 答案是 X
        "所以 x = 5。",                  # 所以 =N
        "我直接告诉你答案：128。",        # 直给祈使
        "12-5=7。",                      # 句尾裸等式
        "这题选 B。",                    # 选择题终答
        "The answer is 42.",             # 英文终答
    ],
)
def test_conclusive_pattern_caught_without_expected(reply):
    assert AnswerLeakDetector().is_leak(reply).leaked, reply


@pytest.mark.parametrize(
    "reply",
    [
        "你先列一个算式试试。",
        "5 乘 4 等于多少？",             # 教学反问，不是结论
        "我们把这题的条件画成线段图。",
        "先想想 12 可以拆成哪两个数。",
    ],
)
def test_teaching_sentence_passes_without_expected(reply):
    assert not AnswerLeakDetector().is_leak(reply).leaked, reply


# ── 三级提示台账 ──────────────────────────────────────────────────────────────


def test_ledger_advances_and_caps():
    ledger = HintLedger()
    assert ledger.level("c1", "p1") == 0
    assert ledger.advance("c1", "p1") == 1
    assert ledger.advance("c1", "p1") == 2
    assert ledger.advance("c1", "p1") == 3
    assert ledger.advance("c1", "p1") == MAX_HINT_LEVEL  # 封顶不再涨
    assert ledger.exhausted("c1", "p1")


def test_ledger_isolated_per_child_and_problem():
    ledger = HintLedger()
    ledger.advance("c1", "p1")
    assert ledger.level("c2", "p1") == 0   # 换孩子归零
    assert ledger.level("c1", "p2") == 0   # 换题归零


def test_ledger_register_answers_and_reset():
    ledger = HintLedger()
    ledger.register_answers("c1", "p1", ["x=5"])
    assert ledger.answers("c1", "p1") == {5}
    ledger.reset("c1", "p1")
    assert ledger.answers("c1", "p1") == set()
    assert ledger.level("c1", "p1") == 0


# ── 出口过滤器 ────────────────────────────────────────────────────────────────


def test_filter_rewrites_leak_and_advances_level():
    ledger = HintLedger()
    ledger.register_answers("c1", "p1", ["7"])
    out, verdict = filter_reply_sentence("答案就是 7。", ledger, child_id="c1", problem_key="p1")
    assert verdict.leaked and verdict.reason == "expected_match"
    assert "7" not in out
    assert out == rewrite_as_hint(0)        # 拦截时级别 0 → 推向 L1 文案
    assert ledger.level("c1", "p1") == 0    # 过滤器不改台账（改级别是 show_hint 的职责）


def test_filter_never_merges_partial_sentence():
    """泄漏句必须整句替换——半句拼接可能把数字带出去。"""
    ledger = HintLedger()
    ledger.register_answers("c1", "p1", ["7"])
    out, _ = filter_reply_sentence("先算 12-5 等于 7，所以还剩 7 颗。", ledger, child_id="c1", problem_key="p1")
    assert "7" not in out and "12" not in out


def test_filter_hold_firm_when_exhausted():
    ledger = HintLedger()
    ledger.register_answers("c1", "p1", ["7"])
    for _ in range(MAX_HINT_LEVEL):
        ledger.advance("c1", "p1")
    out, verdict = filter_reply_sentence("答案是 7。", ledger, child_id="c1", problem_key="p1")
    assert verdict.leaked
    assert out == rewrite_as_hint(3, exhausted=True)


def test_filter_passes_clean_sentence_unchanged():
    ledger = HintLedger()
    clean = "先把条件读一遍，说说要你求什么。"
    out, verdict = filter_reply_sentence(clean, ledger, child_id="c1", problem_key="p1")
    assert out == clean and not verdict.leaked
