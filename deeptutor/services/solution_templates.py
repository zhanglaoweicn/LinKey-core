"""同结构题型模板：本地确定性重算一元一次方程解答。

云端只提供“已验证同结构例题”（题型签名、知识点、验证方法等元数据）；
新题的数字与本地的数字无关，解法过程与答案由本地 sympy 重新解析、求解并
代回验算，绝不复用旧题的答案或含旧数字的步骤。解析失败或校验不通过返回
None，调用方回退正常解题链路（宁缺毋滥）。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from deeptutor.services.question_text import (
    canonicalize_question,
    extract_question_text,
    question_template_key,
)

logger = logging.getLogger(__name__)

_FALLBACK_FORMULA_CHARS_RE = re.compile(r"[0-9A-Za-z()\s+\-*/.=]+")


def template_key_for_question(question_text: str) -> str:
    return question_template_key(extract_question_text(question_text))


def _extract_equation_chunks(question: str) -> list[str]:
    """Use video_lesson's shared extractor when available, else small fallback."""
    try:
        from deeptutor.agents.video_lesson.content_check import _equation_chunks

        return list(_equation_chunks(question))
    except Exception:  # noqa: BLE001 — optional module absent
        normalized = str(question or "").translate(
            {
                ord("＝"): "=",
                ord("＋"): "+",
                ord("－"): "-",
                ord("−"): "-",
                ord("×"): "*",
                ord("÷"): "/",
            }
        )
        if normalized.count("=") != 1:
            return []
        chunks: list[str] = []
        for match in _FALLBACK_FORMULA_CHARS_RE.findall(normalized):
            chunk = match.strip()
            if chunk.count("=") != 1:
                continue
            lhs, rhs = (part.strip() for part in chunk.split("=", 1))
            if not lhs or not rhs:
                continue
            if not re.search(r"[A-Za-z]", lhs + rhs) or not re.search(r"\d", lhs + rhs):
                continue
            chunks.append(chunk)
        return chunks


def _fmt_rational(expr: Any) -> str:
    if getattr(expr, "is_Integer", False):
        return str(expr)
    if getattr(expr, "is_Rational", False):
        numerator, denominator = int(expr.p), int(expr.q)
        return str(numerator) if denominator == 1 else f"{numerator}/{denominator}"
    return str(expr)


def _linear_term(coef: Any, symbol: str) -> str:
    if coef == 1:
        return symbol
    if coef == -1:
        return f"-{symbol}"
    coef_s = _fmt_rational(coef)
    if getattr(coef, "is_Integer", False):
        return f"{coef_s}{symbol}"
    return f"({coef_s}){symbol}"


def _solve_exact(equation: str) -> dict[str, Any] | None:
    try:
        import sympy as sp
        from sympy.parsing.sympy_parser import (
            implicit_multiplication_application,
            parse_expr,
            rationalize,
            standard_transformations,
        )
    except Exception:  # noqa: BLE001 — sympy unavailable, fail open
        return None
    if equation.count("=") != 1:
        return None
    lhs_s, rhs_s = equation.split("=", 1)
    variables = set(re.findall(r"[A-Za-z]", lhs_s + rhs_s))
    if len(variables) != 1:
        return None
    local = {name: sp.Symbol(name) for name in variables}
    transformations = standard_transformations + (
        rationalize,
        implicit_multiplication_application,
    )
    try:
        lhs = parse_expr(
            lhs_s, local_dict=local, transformations=transformations, evaluate=True
        )
        rhs = parse_expr(
            rhs_s, local_dict=local, transformations=transformations, evaluate=True
        )
        difference = sp.expand(lhs - rhs)
        symbols = difference.free_symbols
        if len(symbols) != 1:
            return None
        symbol = next(iter(symbols))
        poly = sp.Poly(difference, symbol)
        if int(poly.degree()) != 1:
            return None
        coef = sp.simplify(poly.coeff_monomial(symbol))
        constant = sp.simplify(poly.coeff_monomial(1))
        if coef == 0:
            return None
        solution = sp.simplify(-constant / coef)
        if getattr(solution, "is_Float", False):
            solution = sp.Rational(str(solution))
        if not getattr(solution, "is_Rational", False):
            return None
        left_value = sp.simplify(lhs.subs(symbol, solution))
        right_value = sp.simplify(rhs.subs(symbol, solution))
        if sp.simplify(left_value - right_value) != 0:
            return None
        return {
            "symbol": symbol.name.lower(),
            "coef": coef,
            "rhs": sp.simplify(-constant),
            "solution": solution,
            "left_value": left_value,
            "right_value": right_value,
        }
    except Exception:  # noqa: BLE001 — unparseable equation is skipped
        return None


def recompute_linear_solution(question_text: str) -> dict[str, Any] | None:
    """Parse one linear equation from a question, solve exact, and build steps.

    Returns ``{answer, solution_text, steps, verification_evidence, equation}``
    or ``None`` when the question is not a single unambiguous linear equation.
    """
    question = extract_question_text(question_text)
    if not question:
        return None
    chunks = _extract_equation_chunks(question)
    if len(chunks) != 1:
        return None
    equation = chunks[0]
    solved = _solve_exact(equation)
    if solved is None:
        return None
    symbol = str(solved["symbol"])
    coef = solved["coef"]
    rhs_value = solved["rhs"]
    solution = solved["solution"]
    left_value = solved["left_value"]
    right_value = solved["right_value"]
    answer_value = _fmt_rational(solution)
    answer = f"{symbol} = {answer_value}"
    left_s = _fmt_rational(left_value)
    right_s = _fmt_rational(right_value)
    evidence = (
        f"代入验算：左=右={left_s}"
        if left_s == right_s
        else f"代入验算：左={left_s}，右={right_s}"
    )
    step_1 = f"原方程：{equation}"
    step_2 = (
        f"移项并合并同类项，整理得 {_linear_term(coef, symbol)} = {_fmt_rational(rhs_value)}"
    )
    if coef == 1:
        step_3 = f"整理后得到 {symbol} = {answer_value}"
    else:
        step_3 = (
            f"两边同除以 {_fmt_rational(coef)}（系数化为 1），得 {symbol} = {answer_value}"
        )
    step_4 = (
        f"检验：把 {symbol} = {answer_value} 代回原方程，"
        f"左边 = {left_s}，右边 = {right_s}，左右相等。"
    )
    steps = [step_1, step_2, step_3, step_4]
    solution_text = (
        "\n".join(f"{index}. {step}" for index, step in enumerate(steps, 1))
        + f"\n验算：{evidence}\n答案：{answer}"
    )
    return {
        "equation": equation,
        "template_key": question_template_key(question),
        "answer": answer,
        "steps": steps,
        "solution_text": solution_text,
        "verification_evidence": evidence,
    }


def build_template_card(
    question_text: str,
    template: dict[str, Any],
    *,
    fallback_kp_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    """Combine local recomputation with cloud template metadata into a card."""
    question = extract_question_text(question_text)
    if not question:
        return None
    key = question_template_key(question)
    if str(template.get("status") or "").strip().lower() != "verified":
        return None
    template_key = str(template.get("template_key") or "").strip()
    if template_key and template_key != key:
        return None
    recomputed = recompute_linear_solution(question)
    if recomputed is None:
        return None
    from deeptutor.services.question_text import canonical_question_hash

    digest = canonical_question_hash(question)
    if not digest:
        return None
    kp_ids = template.get("kp_ids")
    if not isinstance(kp_ids, list):
        kp_ids = []
    kp_ids = [str(x).strip() for x in kp_ids if str(x or "").strip()][:10]
    if not kp_ids and fallback_kp_ids:
        kp_ids = [str(x).strip() for x in fallback_kp_ids if str(x or "").strip()][:10]
    template_id = str(template.get("id") or "").strip()
    return {
        "id": f"tmpl_{digest[:12]}",
        "canonical_hash": digest,
        "question_text": question,
        "answer": recomputed["answer"],
        "answer_normalized": re.sub(r"\s+", "", recomputed["answer"].lower()),
        "solution_text": recomputed["solution_text"],
        "steps": recomputed["steps"],
        "kp_ids": kp_ids,
        "subject": str(template.get("subject") or ""),
        "grade_band": str(template.get("grade_band") or ""),
        "verification_method": "local_sympy_linear_recompute+cloud_template",
        "verification_evidence": recomputed["verification_evidence"],
        "status": "verified",
        "version": 1,
        "source": "cloud_template",
        "model": "",
        "match": "template",
        "similarity": 1.0,
        "created_at": 0.0,
        "updated_at": 0.0,
        "last_used_at": 0.0,
        "hit_count": 0,
        "verified_at": float(template.get("verified_at") or 0.0),
        "kernel": "linear_equation_template",
        "template_reference": {
            "id": template_id,
            "question_text": str(template.get("question_text") or ""),
            "canonical_hash": str(template.get("canonical_hash") or ""),
            "verification_method": str(template.get("verification_method") or ""),
            "kp_ids": kp_ids,
        },
    }


def template_supports_question(question_text: str) -> bool:
    """Quick local precheck: is this a solvable linear equation?"""
    return recompute_linear_solution(question_text) is not None


__all__ = [
    "build_template_card",
    "recompute_linear_solution",
    "template_key_for_question",
    "template_supports_question",
]
