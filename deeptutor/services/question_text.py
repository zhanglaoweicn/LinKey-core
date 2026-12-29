"""题干提取与规范化（可视化路由 / 解法卡共用）。

两个消费者必须用同一套口径，否则“路由认为这是同一道题、解法卡却认为
不是”会变成两套事实：

* 可视化自动路由只应该看**题面**，不能把“我当时的作答 / 错因：概念记混了”
  这类交接上下文当成题型关键词（一个“概念”标签就会把整式题拐到 Mermaid）。
* 解法复用按规范化题干做精确 hash；OCR 的全半角、空格、标点差异必须折叠，
  但数字、运算符、条件不能丢。

这里只做确定性的文本处理，不调用模型、不读数据库。
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

#: 交接指令的首行；这些行不是题面。
_INSTRUCTION_PREFIXES = (
    "请用图示",
    "请用动画",
    "请用图示/动画",
    "请把这道题",
    "请给出这道题",
    "请一步一步",
    "请逐步讲解",
    "请讲解",
    "请解这道题",
    "请用中文讲解",
    "【学习模式",
    "我想自己把这道题讲一遍",
    "explain this problem",
    "explain this",
    "please explain",
    "solve this",
)

#: 错题卡交接时附带的上下文行；这些行不是题面。
_CONTEXT_PREFIXES = (
    "我当时的作答",
    "我当时卡在",
    "我自己觉得的错因",
    "我的作答",
    "当时写的",
    "错因：",
    "错因:",
    "my answer",
    "my mistake",
    "explanation:",
)

#: 题目标记：取最后一个标记之后的内容（前面通常是指令/上下文）。
_MARKER_RE = re.compile(
    r"(?:^|\n)\s*(?:题目|问题|Question|Problem)\s*[:：]\s*",
    re.IGNORECASE,
)

#: 上标字符在 NFKC 里会被压成普通数字（x² → x2），先显式还原成 ^2。
_SUPERSCRIPT = {
    "⁰": "^0",
    "¹": "^1",
    "²": "^2",
    "³": "^3",
    "⁴": "^4",
    "⁵": "^5",
    "⁶": "^6",
    "⁷": "^7",
    "⁸": "^8",
    "⁹": "^9",
}

_OPERATOR_MAP = {
    "×": "*",
    "·": "*",
    "÷": "/",
    "−": "-",
    "–": "-",
    "—": "-",
    "＋": "+",
    "－": "-",
    "＝": "=",
}

#: 规范化时去掉的标点：保留 . , 等数学里有意义的字符。
_DROP_PUNCT = "，。；：、！？\"'“”‘’"


def _starts_with(line: str, prefixes: tuple[str, ...]) -> bool:
    lowered = line.strip().lower()
    return any(lowered.startswith(prefix) for prefix in prefixes)


def extract_question_text(raw: str) -> str:
    """从一轮用户消息里取出真正的题面。

    规则按优先级：
    1. 有 ``题目：`` / ``Question:`` 标记时，取最后一个标记之后的内容。
    2. 否则丢掉首部的交接指令行（“请用动画讲…”）与错题上下文行
       （“我当时的作答…/错因：…”）。
    3. 如果全被丢掉，退回原文——宁可多带一点上下文，也不要返回空串。
    """
    text = str(raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return ""

    markers = list(_MARKER_RE.finditer(text))
    if markers:
        text = text[markers[-1].end() :].strip()

    kept: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if not kept and _starts_with(stripped, _INSTRUCTION_PREFIXES):
            # 指令行里如果直接跟了题面（少见），只保留冒号后的部分。
            tail = re.split(r"[:：]", stripped, maxsplit=1)
            if len(tail) == 2 and tail[1].strip():
                kept.append(tail[1].strip())
            continue
        if _starts_with(stripped, _CONTEXT_PREFIXES):
            continue
        kept.append(stripped)

    result = "\n".join(kept).strip()
    return result or text


def canonicalize_question(text: str) -> str:
    """把题干折成稳定的比较键：折叠全半角/空格/引号，保留数字与运算符。"""
    raw = extract_question_text(text)
    for superscript, replacement in _SUPERSCRIPT.items():
        raw = raw.replace(superscript, replacement)
    raw = unicodedata.normalize("NFKC", raw)
    for source, target in _OPERATOR_MAP.items():
        raw = raw.replace(source, target)
    # LaTeX 定界符与不影响语义的排版命令。
    raw = raw.replace("\\left", "").replace("\\right", "")
    raw = re.sub(r"\\(?:times|cdot)\b", "*", raw)
    raw = re.sub(r"\\div\b", "/", raw)
    raw = re.sub(r"\$|\\\(|\\\)|\\\[|\\\]", " ", raw)
    raw = re.sub(r"\s+", "", raw)
    raw = raw.lower()
    raw = raw.translate({ord(char): None for char in _DROP_PUNCT})
    return raw.strip()


def canonical_question_hash(text: str) -> str:
    """规范化题干的稳定 hash（32 hex）。"""
    normalized = canonicalize_question(text)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]


def question_template_key(text: str) -> str:
    """同结构题型签名：规范化题干后把所有数字折叠成 ``#``。

    用于同型题检索（例如 3x+7=32-2x 与 5x+4=2x+19 都是 ``#x+#=#-#x``）。
    只作为候选筛选：命中的旧题解答不会直接复用，答案由本地重新求解并验算。
    """
    normalized = canonicalize_question(text)
    key = re.sub(r"\d+(?:\.\d+)?", "#", normalized)
    return key.strip()


def _strip_markdown(value: str) -> str:
    text = str(value or "").strip()
    text = re.sub(r"`+", "", text)
    text = re.sub(r"^\s*[-*+]\s+", "", text)
    text = text.replace("**", "").replace("__", "")
    return text.strip()


def extract_answer(solution_text: str) -> str:
    """从一段讲解里抽一句答案，供“上次讲解”卡片的摘要行使用。

    过程模式/提示模式的讲解刻意留空（``答案：____``），这种不能当答案缓存。
    """
    text = str(solution_text or "")
    if "____" in text or "答案：____" in text:
        return ""
    matches = list(
        re.finditer(r"(?:最终答案|答案|Answer)\s*[:：]\s*", text, re.IGNORECASE)
    )
    if matches:
        tail = text[matches[-1].end() :].strip()
        first_line = tail.splitlines()[0].strip() if tail else ""
        answer = _strip_markdown(first_line)
        if answer and answer not in {"____", "（略）", "(略)"}:
            return answer[:500]
    for line in reversed([line for line in text.splitlines() if line.strip()]):
        candidate = _strip_markdown(line)
        if candidate and not candidate.startswith(("#", "|", "```")):
            return candidate[:300]
    return ""


__all__ = [
    "canonical_question_hash",
    "canonicalize_question",
    "extract_answer",
    "extract_question_text",
    "question_template_key",
]
