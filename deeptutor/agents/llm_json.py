"""LLM JSON 提取共享工具（从 vision_solver 提取，homework_reader/grading 共用）。"""

from __future__ import annotations

import json
import re
from typing import Any


def _rescue_balanced_json(text: str) -> dict[str, Any] | None:
    """括号配平扫描：从文本中找出最长的**括号配平**的 {...} 块并解析。
    跳过字符串字面量内部（引号内的 { } 不计数）；截断处即放弃。
    救不出来返回 None——调用方决定报错。"""
    best: dict[str, Any] | None = None
    depth = 0
    start = -1
    in_str = False
    esc = False
    for i, ch in enumerate(text):
        if esc:
            esc = False
            continue
        if ch == "\\":
            if in_str:
                esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start >= 0:
                    candidate = text[start : i + 1]
                    try:
                        best = json.loads(candidate)
                    except json.JSONDecodeError:
                        # 宽松重试：去尾逗号
                        try:
                            best = json.loads(re.sub(r",\s*([}\]])", r"\1", candidate))
                        except json.JSONDecodeError:
                            pass
                    start = -1
    return best


def extract_json(response: str) -> dict[str, Any]:
    """Pull the JSON object out of an LLM response.

    Handles the shapes real models produce:
      * a ```json fenced block (possibly after a ``<think>`` preamble);
      * bare JSON in the tail of a reasoning-model answer (``<think>``
        blocks are stripped first — e.g. Qwen3-VL-*-Thinking emits a long
        thinking preamble before the final JSON object);
      * an **unclosed** ``<think>`` preamble (真机 2026-11-02：视觉模型输出
        ``<think>…`` 后忘了收尾或被截断，思考文本没成对，成对剥离正则失配，
        整段思考被当正文找 JSON —— 必须把"开头就是 <think> 且再无闭合"的
        情况整段剥掉);
      * prose appended after the object (start at the first object brace
        and drop everything after the final closing brace);
      * inline comments and trailing commas, common model slips.
    """
    text = re.sub(r"<think>[\s\S]*?</think>", "", response)
    # 未闭合的 <think>：先尝试**从全文抢救完整的 JSON**——模型在思考里把
    # JSON 写完了但被截断（真机 2026-11-02 高二卷：三轮全败全因截断）。
    # 括号配平扫描（跳过字符串）找到最深的完整对象；找到就不再报错。
    if re.match(r"\s*<think>", text) and "</think>" not in text:
        rescued = _rescue_balanced_json(text)
        if rescued is not None:
            return rescued
        raise ValueError("unclosed <think> block: reasoning model emitted no final answer")
    matches = re.findall(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    json_str = matches[-1] if matches else text
    json_str = re.sub(r"//.*?$", "", json_str, flags=re.MULTILINE)
    json_str = re.sub(r"/\*.*?\*/", "", json_str, flags=re.DOTALL)
    start = json_str.find("{")
    if start > 0:
        json_str = json_str[start:]
    end = json_str.rfind("}")
    if end >= 0 and end < len(json_str) - 1:
        json_str = json_str[: end + 1]
    try:
        return json.loads(json_str)
    except json.JSONDecodeError:
        # Last resort: strip trailing commas, a common model slip.
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", json_str))
        except json.JSONDecodeError:
            # 括号配平兜底：模型在 JSON 前后夹了说明、或最外层对象被截断时，
            # 尽量从文本里捞出最后一个完整对象。宁可拿到部分结构，也别让
            # 独立解题整轮作废、再白请一次仲裁模型。
            rescued = _rescue_balanced_json(text)
            if rescued is not None:
                return rescued
            raise
