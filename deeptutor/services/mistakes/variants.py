"""变式题服务层（WP4 T4.4）—— 生成 + 沙箱复核 + 缓存进错题。

复核：算术类变式用受限 AST 求值核对 answer（复用 grading 的验证器思想）；
答案对不上的变式直接丢弃（生成-验证分离）。生成的变式缓存在
Mistake.variants，供复习闯关 UI 拉取。
"""

from __future__ import annotations

import re
from typing import Any

from deeptutor.agents.variant_generator import VariantGeneratorAgent
from deeptutor.services.mistakes import Mistake, MistakeStore

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _safe_eval_arith(expr: str) -> float | None:
    import ast

    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
               ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.UAdd)
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except (SyntaxError, ValueError):
        return None
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            return None
    try:
        value = eval(compile(tree, "<arith>", "eval"), {"__builtins__": {}}, {})  # noqa: S307
    except Exception:  # noqa: BLE001
        return None
    return float(value)


def verify_variant_answer(variant: dict[str, Any]) -> bool | None:
    """算术类变式的答案自洽性验证。None = 不适用（非可计算算式）。"""
    text = str(variant.get("text") or "")
    m = re.search(
        r"(-?\d+(?:\.\d+)?(?:\s*(?:[+\-*×÷/])\s*-?\d+(?:\.\d+)?)+)\s*=",
        text.replace("×", "*").replace("÷", "/"),
    )
    if not m:
        return None
    expected = _safe_eval_arith(m.group(1))
    if expected is None:
        return None
    nums = _NUM_RE.findall(str(variant.get("answer") or ""))
    if not nums:
        return False
    return abs(float(nums[-1]) - expected) < 1e-6



_OPTION_RE = re.compile(r"(?<![A-Za-z])([A-H])[.．、]\s*")
_ANSWER_LETTER_RE = re.compile(r"(?<![A-Za-z])([A-H])(?![A-Za-z])")


def verify_variant_choice(variant: dict[str, Any]) -> bool | None:
    """选择题答案字母必须落在题面真实选项里（防 D、E 这类不存在选项）。

    None = 不是选择题/答案不是字母，交给原流程。
    """
    text = str(variant.get("text") or "")
    options = set(_OPTION_RE.findall(text))
    if len(options) < 2:
        return None
    answer = str(variant.get("answer") or "").upper()
    chosen = set(_ANSWER_LETTER_RE.findall(answer))
    if not chosen:
        return None
    return chosen <= options


def offline_equations(mistake: Mistake, count: int) -> list[dict[str, Any]]:
    """Only substitute a verified exercise for an unambiguous integer equation."""
    if mistake.subject != "math":
        return []
    question = re.sub(r"\s+", "", mistake.question_text)
    match = re.fullmatch(
        r"(?:(?:求解|解)?方程[:：]?)?([1-9][0-9]?)?[xX]([+-])([0-9]{1,3})[=＝](-?[0-9]{1,4})[。？?]?",
        question,
    )
    if not match:
        return []
    coefficient = int(match[1] or "1")
    shift = int(match[2] + match[3])
    result = []
    for root in range(2, 6):
        right = coefficient * root + shift
        if right == int(match[4]):
            continue
        result.append({
            "text": f"解方程：{coefficient if coefficient != 1 else ''}x{shift:+d} = {right}",
            "answer": str(root), "difficulty": "same",
            "explanation": f"等式两边同时减去 ({shift})，再除以 {coefficient}，得到 x = {root}。",
            "needs_diagram": False, "diagram_hint": "", "source": "offline_equation",
        })
    return result[:max(0, min(count, 3))]


async def generate_variants(
    store: MistakeStore,
    mistake: Mistake,
    *,
    count: int = 3,
    regenerate: bool = False,
) -> list[dict[str, Any]]:
    """为一道错题生成变式（沙箱过滤后缓存）。重复调用默认返回缓存。"""
    from deeptutor.services import teaching_context
    try:
        prepared = await teaching_context.practice(mistake)
    except Exception:
        prepared = teaching_context.Teaching()
    revision = prepared.revision
    if mistake.variants and not regenerate and all(
            item.get("teaching_revision", "") == revision for item in mistake.variants):
        cached = [
            v for v in mistake.variants
            if verify_variant_answer(v) is not False and verify_variant_choice(v) is not False
        ]
        if len(cached) == len(mistake.variants):
            return cached
        # 旧缓存里混过“D、E”这种不存在的选项：过滤掉，避免继续显示坏题。
        mistake.variants = cached
        store.update(mistake)
        return cached

    agent = VariantGeneratorAgent()
    payload = mistake.model_dump(mode="json")
    if prepared.block:
        payload["_teaching_context"] = prepared.block
    try:
        raw = await agent.process(payload, count=count)
    except ValueError as exc:
        if "Model not configured" not in str(exc):
            raise
        # Keep local practice separate from generated content and its citations.
        local = offline_equations(mistake, count)
        if not local:
            raise
        return local

    verified: list[dict[str, Any]] = []
    for v in raw:
        if verify_variant_answer(v) is False:
            continue  # 算术自洽性不过 → 丢弃（生成-验证分离）
        if verify_variant_choice(v) is False:
            continue  # 选择题答案引用了不存在的选项（如 D、E）
        if revision:
            v["teaching_revision"] = revision
            v["teaching_sources"] = [
                {"title": r["title"], "locator": r["locator"]} for r in prepared.sources
            ]
        verified.append(v)

    mistake.variants = verified
    store.update(mistake)
    return verified
