"""学科检查器注册表（WP9-2，2026-11-09）。

问题背景：此前"批改"对所有学科只有一条口径——LLM 看答案 + 数学算术沙箱。
于是同一个"对错"判断，物理题不查单位、化学题不查守恒，学科差异只体现在
prompt 里的一句话。这里按学科挂**独立的程序化检查器**：

- math       → arithmetic_sandbox（复用 grading.arithmetic_cross_check）
- physics    → unit_dimension（单位/量纲一致性）
- chemistry  → equation_balance（原子守恒/配平）
- biology / 其他 → 暂无硬检查器（概念图/实验题仍由 LLM + 图形 checks 负责）

输出统一形态，供 grade_answer 合并判分：:

    {"subject": "physics", "checker": "unit_dimension",
     "verdict": "pass" | "fail" | "unknown",
     "decisive": bool,      # fail 是否可直接改判
     "can_affirm": bool,    # pass 是否足以判对
     "detail": str, "evidence": {...}}

纪律：检查器拿不准时返回 None（不适用），绝不把"猜"当成"判"。
"""

from __future__ import annotations

from typing import Any

from .chemistry import check_equation_balance
from .physics import check_units

_SUBJECT_ALIASES = {
    "math": "math", "mathematics": "math", "数学": "math",
    "physics": "physics", "物理": "physics",
    "chemistry": "chemistry", "chem": "chemistry", "化学": "chemistry",
}

CHECKER_NAMES = {
    "math": "arithmetic_sandbox",
    "physics": "unit_dimension",
    "chemistry": "equation_balance",
}


def normalize_subject(subject: str) -> str:
    key = str(subject or "").strip().lower()
    return _SUBJECT_ALIASES.get(key, key)


def _with_defaults(result: dict[str, Any], subject: str) -> dict[str, Any]:
    checker = CHECKER_NAMES.get(subject, "unknown")
    result.setdefault("subject", subject)
    result.setdefault("checker", checker)
    result.setdefault("verdict", "unknown")
    result.setdefault("decisive", result["verdict"] == "fail")
    result.setdefault("can_affirm", False)
    result.setdefault("detail", "")
    result.setdefault("evidence", {})
    return result


def prescreen(
    subject: str,
    question_text: str,
    question_latex: str = "",
    child_answer: str = "",
) -> dict[str, Any] | None:
    """按学科运行对应检查器。None = 该学科/该题没有可用硬检查器。

    math 走 grading.py 的算术沙箱（保持既有 ``cross_check`` 契约），这里
    不重复跑；本函数只负责物理/化学等"新增通道"。
    """
    subj = normalize_subject(subject)
    try:
        if subj == "physics":
            result = check_units(question_text, child_answer, question_latex=question_latex)
        elif subj == "chemistry":
            result = check_equation_balance(question_text, child_answer)
        else:
            return None
    except Exception:  # noqa: BLE001 — 检查器自身故障绝不能拖垮判分
        return None
    if result is None:
        return None
    return _with_defaults(dict(result), subj)
