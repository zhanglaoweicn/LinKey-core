"""chat_gate 出口闸门行为回归（2026-11-15 接线的保护网）。

覆盖：武装状态机（arm/disarm 残态）、泄漏句拦截与台账推进、
代码块/JSON 豁免、空文本直通。跑法：
    .venv/Scripts/python.exe -m pytest tests/k12/test_chat_gate.py -q
"""

from __future__ import annotations

from deeptutor.capabilities.k12_tutor import chat_gate
from deeptutor.capabilities.k12_tutor.guardrails import shared_ledger

CHILD = "gate-test-child"


def _reset() -> None:
    chat_gate.disarm()
    shared_ledger().reset(CHILD, "current")


def test_unarmed_passthrough() -> None:
    _reset()
    assert chat_gate.filter_segment("答案是 7。") == "答案是 7。"


def test_armed_intercepts_conclusive_answer() -> None:
    _reset()
    chat_gate.arm(CHILD)
    out = chat_gate.filter_segment("答案是 7。")
    assert "7" not in out, out


def test_safe_sentence_passthrough() -> None:
    _reset()
    chat_gate.arm(CHILD)
    assert chat_gate.filter_segment("先把题目里的条件用自己的话说一遍。") == "先把题目里的条件用自己的话说一遍。"


def test_json_and_code_fence_exempt() -> None:
    _reset()
    chat_gate.arm(CHILD)
    assert chat_gate.filter_segment('{"so": 5}') == '{"so": 5}'
    assert chat_gate.filter_segment("```svg\n<text>答案是 7</text>\n```") == "```svg\n<text>答案是 7</text>\n```"


def test_ledger_escalates_to_hold_firm() -> None:
    _reset()
    chat_gate.arm(CHILD)
    outs = [chat_gate.filter_segment("答案是 7。") for _ in range(5)]
    assert all("7" not in o for o in outs)
    assert outs[-1] == "答案我真的不能直接给你。我们把已经算出来的这一步再一起检查一遍，好吗？"


def test_disarm_clears_state() -> None:
    _reset()
    chat_gate.arm(CHILD)
    chat_gate.disarm()
    assert chat_gate.filter_segment("答案是 7。") == "答案是 7。"


def test_empty_text_passthrough() -> None:
    chat_gate.arm(CHILD)
    assert chat_gate.filter_segment("") == ""
    chat_gate.disarm()
