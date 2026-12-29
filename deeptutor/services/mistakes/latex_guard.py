"""题面公式的入库前规范化（2026-11-21，与前端 latex.ts 守卫同一套规则）。

读题/转写模型输出的题面文本偶发携带：
  - 双反斜杠转义残留：``\\\\triangle``（JSON 过转义后未还原）
  - 尾部悬空反斜杠（错位剥除的残余）
入库前统一折叠/修正，保证下游批改、变式生成、前端渲染拿到干净文本。
规则与前端守卫保持同步：只做**无信息损失的规范化**，无法修复的形态
保留原样（宁可显示为文字，不丢内容）。

判定函数 ``body_has_bare_cjk`` 的语义与前端 bodyHasBareCjk 一致；
``is_illegal_math_body`` 供渲染守卫复用（裸 CJK / 非法 $ / \\left 失配 /
双反斜杠残留任一即非法）。
"""

from __future__ import annotations

import re

_CJK_RE = re.compile(r"[\u4e00-\u9fff]|[，。、；：？！（）《》「」【】…—]")
_TEXT_BLOCK_RE = re.compile(r"\\text\s*\{[^{}]*\}")
_DOUBLE_BS_COMMAND_RE = re.compile(r"\\\\([a-zA-Z])")
_TRAILING_BS_RE = re.compile(r"\\+$")
_BARE_DOLLAR_RE = re.compile(r"(?<!\\)\$")


def collapse_doubled_backslashes(text: str) -> str:
    """``\\\\triangle`` → ``\\triangle``（仅折叠命令前的多余反斜杠）。"""
    return _DOUBLE_BS_COMMAND_RE.sub(r"\\\1", text)


def strip_trailing_backslash(text: str) -> str:
    return _TRAILING_BS_RE.sub("", text)


def body_has_bare_cjk(body: str) -> bool:
    without_text_blocks = _TEXT_BLOCK_RE.sub("", body)
    return bool(_CJK_RE.search(without_text_blocks))


def is_illegal_math_body(body: str) -> bool:
    """KaTeX 硬规则：裸 CJK / 未转义 $ / 双反斜杠残留 / \\left 失配任一即非法。"""
    if body_has_bare_cjk(body):
        return True
    if _BARE_DOLLAR_RE.search(body):
        return True
    if _DOUBLE_BS_COMMAND_RE.search(body):
        return True
    lefts = len(re.findall(r"\\left", body))
    rights = len(re.findall(r"\\right", body))
    return lefts != rights


def normalize_question_text(text: str) -> str:
    """入库前规范化：折叠双反斜杠、剥尾部悬空反斜杠。幂等。"""
    if not text:
        return text
    out = collapse_doubled_backslashes(text)
    out = strip_trailing_backslash(out)
    return out


def normalize_question_pair(question_text: str, question_latex: str = "") -> tuple[str, str]:
    """题干与 LaTeX 一起规范化（LaTeX 字段同样折叠双反斜杠）。"""
    return normalize_question_text(question_text), normalize_question_text(question_latex)
