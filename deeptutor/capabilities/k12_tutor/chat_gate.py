"""K12 聊天出口闸门（guardrails 三合一的落地点，2026-11-15）。

k12_tutor 纪律块（block.py）是"提示层"——模型大概率守纪律，但没有硬保证；
本闸门是"出口层"：引导式聊天（无独占能力）的每个可见文本段先过
AnswerLeakDetector，结论式泄答句（"答案是 7""所以 x=5""这题选 B"）整句
替换为提示话术——绝不与原句拼接（拼接可能把数字带出去），跨轮提示级别
记在 shared_ledger（跟孩子跟题，不跟 turn）。

期望答案未知 → 结论式句型兜底（偏置多拦：误拦的代价只是孩子多听一句
苏格拉底式追问，漏放的代价是答案直接到手）。deep_solve/visualize 等独占
能力不受闸门影响——那些能力本来就以"给出完整解/生成图"为契约。

武装/解除由 pipeline._capability_system_blocks 按回合驱动：
k12 纪律块在且无独占能力 → arm；否则 disarm。threading.local 隔离线程，
同线程跨回合由成对 arm/disarm 保证不留残态。
"""

from __future__ import annotations

import re
import threading

from deeptutor.capabilities.k12_tutor.guardrails import (
    AnswerLeakDetector,
    rewrite_as_hint,
    shared_ledger,
)

_state = threading.local()

#: 句子终结符：只有在这里结算才做泄漏判定。
#: 流式 delta 会把一句话切成任意片段，若逐片段判定，"答案是"（半句）也会
#: 被替换成提示，导致"只看方程 x^2-5" + 提示 + "，想一件事" 这样的拼接乱码。
_SENTENCE_END = re.compile(r"[。！？!?\n]")


def arm(child_id: str = "default") -> None:
    _state.armed = True
    _state.child_id = child_id or "default"
    _state.detector = AnswerLeakDetector()
    _state.buffer = ""


def disarm() -> None:
    _state.armed = False
    _state.detector = None
    _state.buffer = ""


def filter_segment(text: str) -> str:
    """出口过滤：武装回合的每个可见文本段过一遍泄漏判定。

    未武装/空文本原样返回；代码块与 JSON 段不拦（可视化 spec 里的数字
    不是"答案"）；泄漏句整句替换为下一级提示并推进台账。
    """
    detector = getattr(_state, "detector", None)
    if not getattr(_state, "armed", False) or detector is None:
        return text
    if not text or not text.strip():
        return text
    stripped = text.lstrip()
    if stripped.startswith(("{", "[", "```", "<")):
        return text
    verdict = detector.is_leak(text)
    if not verdict.leaked:
        return text
    child_id = getattr(_state, "child_id", "default")
    ledger = shared_ledger()
    level = ledger.advance(child_id, "current")
    return rewrite_as_hint(level, exhausted=ledger.exhausted(child_id, "current"))


def feed_visible(text: str) -> str:
    """流式增量入口：攒到句子边界再判定，返回现在可以安全发出的文本。

    未武装时零开销直通（不缓冲，保持原有逐 delta 输出）。武装时只把
    **完整句子**（以。！？!?或换行结尾）交给 :func:`filter_segment`，
    不完整的尾巴留在 buffer 里等下一块——这样替换永远发生在整句上，
    不会把提示话术插进半句话中间。
    """
    if not getattr(_state, "armed", False):
        return text
    if not text:
        return text
    buffer = (getattr(_state, "buffer", "") or "") + text
    out: list[str] = []
    while True:
        match = _SENTENCE_END.search(buffer)
        if not match:
            break
        sentence, buffer = buffer[: match.end()], buffer[match.end() :]
        out.append(filter_segment(sentence))
    _state.buffer = buffer
    return "".join(out)


def flush_visible() -> str:
    """收尾：把缓冲里最后一段（可能没有终结符）判定后返回。"""
    buffer = getattr(_state, "buffer", "") or ""
    _state.buffer = ""
    if not buffer:
        return ""
    return filter_segment(buffer)


def reset_buffer() -> None:
    """重试/新回合前丢弃上一轮残留的半句。"""
    _state.buffer = ""
