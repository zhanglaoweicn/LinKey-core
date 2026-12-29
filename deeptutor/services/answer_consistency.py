"""Deterministic local checks on a proposed solution before/alongside model review.

Model-based verification (``/api/homework/verify-solution``) is expensive and can
miss simple internal contradictions: a solution that writes "答案：C" in one place
and "故选 D" in the conclusion, a chosen option that does not exist in the
question, or an arithmetic/algebra answer that fails a deterministic recompute.
These checks are cheap, auditable, and failure-open: when a check does not apply
it reports ``skip`` instead of guessing.
"""

from __future__ import annotations

import re
from typing import Any

_OPTION_RE = re.compile(r"(?:^|[\s，,;；。\n])([A-D])\s*[.．、:：)）]")
_CHOICE_PATTERNS = (
    re.compile(
        r"(?:最终答案|参考答案|正确答案|答案)\s*(?:是|为|选|应为|[:：])?\s*[*_`【\[]*\s*([A-D])(?![A-Za-z])",
        re.IGNORECASE,
    ),
    re.compile(r"(?:故选|应选|选择|选)\s*[*_`【\[]*\s*([A-D])(?![A-Za-z])", re.IGNORECASE),
    re.compile(r"\\boxed\{\s*([A-D])\s*\}", re.IGNORECASE),
)
_HYPOTHETICAL_PREFIX_RE = re.compile(
    r"(若|如果|假设|假如|误|错|排除|不是|不能选|不选|如果选|若是|倘若)", re.IGNORECASE
)
_ANSWER_LINE_RE = re.compile(
    r"(?:最终答案|参考答案|正确答案|答案|结论)\s*(?:是|为|选|应为|[:：])?\s*(.+)",
    re.IGNORECASE,
)


def _choice_assertions(text: str) -> list[tuple[str, str]]:
    """Return ``(letter, matched_context)`` for conclusion-like choice claims."""
    raw = str(text or "")
    # Focus on the final part where conclusions live; earlier parts often discuss
    # "若选 A 则…" while deriving. Keep enough tail for evidence.
    tail = raw[-1200:] if len(raw) > 1200 else raw
    found: list[tuple[str, str]] = []
    for pattern in _CHOICE_PATTERNS:
        for match in pattern.finditer(tail):
            prefix = tail[max(0, match.start() - 10) : match.start()]
            if _HYPOTHETICAL_PREFIX_RE.search(prefix):
                continue
            letter = match.group(1).upper()
            context = tail[max(0, match.start() - 12) : min(len(tail), match.end() + 12)].strip()
            found.append((letter, context))
    # Deduplicate by letter while preserving order; repeated "答案C，故选C" is fine.
    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for letter, context in found:
        if letter not in seen:
            seen.add(letter)
            unique.append((letter, context))
    return unique


def _option_letters(question_text: str) -> list[str]:
    raw = str(question_text or "")
    letters: list[str] = []
    for match in _OPTION_RE.finditer(raw):
        letter = match.group(1).upper()
        if letter not in letters:
            letters.append(letter)
    return letters


def _answer_candidate(solution_text: str) -> str:
    raw = str(solution_text or "")
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    for line in reversed(lines[-8:]):
        match = _ANSWER_LINE_RE.search(line)
        if match:
            return match.group(1).strip()
    return lines[-1] if lines else ""


def _intermediate_error(solution: str) -> str:
    """Check standalone arithmetic without evaluating user code."""
    from fractions import Fraction

    number = r"([+-]?\d{1,10}(?:\.\d{1,8})?)"
    line_re = re.compile(number + r"\s*([+\-*/×÷])\s*" + number + r"\s*=\s*" + number)
    if re.search(r"错解|错误|误区|反例|假设|四舍五入|近似|保留.{0,6}位|取整|≈|\x60{3}", solution):
        return ""
    for raw in solution.splitlines()[:120]:
        line = raw.strip().strip("。；").strip().strip("$").strip()
        line = line.replace("−", "-").replace(r"\times", "×").replace(r"\div", "÷")
        match = line_re.fullmatch(line)
        if not match:
            continue
        x, op, y, result = match.groups()
        a, b = Fraction(x), Fraction(y)
        if op in "/÷" and b == 0:
            return f"请复核 {line}，除数不能为零。"
        if op in "/÷":
            expected = a / b
            if expected.denominator != 1:
                continue
        else:
            expected = a+b if op == "+" else a-b if op == "-" else a*b
        if expected != Fraction(result):
            return f"请复核中间算式 {line}，左边重算得到 {expected}。"
    return ""


def verify_solution_consistency(question_text: str, solution_text: str) -> dict[str, Any]:
    """Run deterministic consistency checks and return UI-ready check rows."""
    question = str(question_text or "")
    solution = str(solution_text or "")
    option_letters = _option_letters(question)
    assertions = _choice_assertions(solution)
    issues: list[dict[str, str]] = []
    checks: list[dict[str, str]] = []

    # 1) Internal choice-answer conflict / option existence.
    detected = [letter for letter, _ctx in assertions]
    if option_letters and detected:
        missing = [letter for letter in detected if letter not in option_letters]
        if missing:
            issues.append(
                {
                    "code": "choice-not-in-options",
                    "message": f"解法给出的选项 {'/'.join(missing)} 不在题目选项 {'/'.join(option_letters)} 中。",
                }
            )
    if len(detected) > 1:
        contexts = "；".join(f"{letter}（{ctx}）" for letter, ctx in assertions[:4])
        issues.append(
            {
                "code": "choice-answer-conflict",
                "message": f"解法结论中出现多个不同选项：{'/'.join(detected)}（{contexts}）。",
            }
        )
    if issues:
        checks.append(
            {
                "name": "answer_consistency",
                "status": "fail",
                "detail": "；".join(item["message"] for item in issues),
            }
        )
    elif option_letters and detected:
        checks.append(
            {
                "name": "answer_consistency",
                "status": "pass",
                "detail": f"选项结论一致：{'/'.join(detected)} 在题目选项内。",
            }
        )

    # 2) Arithmetic / algebra deterministic recompute when applicable.
    candidate = _answer_candidate(solution)
    if candidate:
        try:
            from deeptutor.services.mistakes.grading import (
                algebra_cross_check,
                arithmetic_cross_check,
            )

            arithmetic = arithmetic_cross_check(question, "", candidate)
            if arithmetic is None:
                arithmetic = algebra_cross_check(question, candidate)
            if arithmetic is not None:
                verified = bool(arithmetic.get("verified"))
                expected = str(arithmetic.get("expected") or "")
                if verified:
                    checks.append(
                        {
                            "name": "answer_recompute",
                            "status": "pass",
                            "detail": f"确定性重算通过（期望 {expected}）",
                        }
                    )
                else:
                    issues.append(
                        {
                            "code": "answer-recompute-mismatch",
                            "message": f"确定性重算与解法答案不一致（期望 {expected}）。",
                        }
                    )
                    checks.append(
                        {
                            "name": "answer_recompute",
                            "status": "fail",
                            "detail": f"确定性重算期望 {expected}",
                        }
                    )
        except Exception:  # noqa: BLE001 — deterministic checks are advisory/best effort
            pass

    discrepancy = _intermediate_error(solution)
    if discrepancy:
        issues.append({"code": "intermediate-mismatch", "message": discrepancy})
        checks.append({"name": "intermediate_calculation", "status": "fail", "detail": discrepancy})

    if not checks:
        checks.append(
            {
                "name": "answer_consistency",
                "status": "skip",
                "detail": "未检测到可机械核对的选项/算式结论。",
            }
        )
    return {
        "ok": not issues,
        "is_choice": bool(option_letters),
        "option_letters": option_letters,
        "detected_choices": detected,
        "checks": checks,
        "issues": issues,
        "answer_candidate": candidate[:200],
    }


__all__ = ["verify_solution_consistency"]
