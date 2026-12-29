"""Step-wise partial-credit rubric and score normalization for AI grading.

AI阅卷的两个高风险点之一是按步骤采分：最终答案错不等于前面全错，最终
答案对也不等于过程完整。This module builds an explicit rubric from the
solution/steps (or a clearly-marked generic fallback) and validates the model's
per-step scores so totals cannot drift outside ``[0, max]``.
"""

from __future__ import annotations

import re
from typing import Any

_STEP_LINE_RE = re.compile(r"^\s*(?:第?\s*\d+\s*[.、．:：)）]|[（(]\s*\d+\s*[）)]|[-*•])\s*(.+)$")


def _clean(text: Any, limit: int = 120) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


def _step_from_dict(step: dict[str, Any]) -> tuple[str, str]:
    claim = _clean(step.get("claim") or step.get("title") or step.get("step") or "")
    expression = _clean(step.get("expression") or step.get("formula") or "")
    result = _clean(step.get("result") or step.get("detail") or "")
    label = claim or expression or result or "关键步骤"
    criterion = "；".join(part for part in (claim, expression, result) if part)
    return label[:40], criterion[:180]


def _step_from_string(step: str) -> tuple[str, str]:
    text = _clean(step, 220)
    if "｜" in text:
        head, tail = text.split("｜", 1)
        return head.strip()[:40] or "关键步骤", tail.strip()[:180] or text
    if "|" in text:
        head, tail = text.split("|", 1)
        return head.strip()[:40] or "关键步骤", tail.strip()[:180] or text
    return text[:24] or "关键步骤", text[:180]


def extract_solution_steps(
    solution_text: str = "",
    *,
    steps: list[Any] | None = None,
    max_steps: int = 6,
) -> list[tuple[str, str]]:
    """Extract (label, criterion) pairs from explicit steps or solution text."""
    out: list[tuple[str, str]] = []
    if isinstance(steps, list):
        for step in steps[:max_steps]:
            if isinstance(step, dict):
                label, criterion = _step_from_dict(step)
            else:
                label, criterion = _step_from_string(str(step or ""))
            if criterion:
                out.append((label, criterion))
    if out:
        return out[:max_steps]

    for raw_line in str(solution_text or "").splitlines():
        line = raw_line.strip()
        if not line or len(line) < 4:
            continue
        match = _STEP_LINE_RE.match(line)
        body = match.group(1).strip() if match else line
        if len(body) < 4:
            continue
        label, criterion = _step_from_string(body)
        out.append((label, criterion))
        if len(out) >= max_steps:
            break
    return out[:max_steps]


def _generic_steps(subject: str) -> list[tuple[str, str]]:
    subj = str(subject or "").lower()
    if subj == "physics":
        return [
            ("受力/情景", "明确研究对象、受力或运动情景，必要时画受力/过程图"),
            ("分段与规律", "划分运动阶段，写出每段适用的物理规律/公式"),
            ("代入求解", "代入已知量并正确运算，注意方向与符号"),
            ("结果与单位", "给出结果并检查单位、方向和合理性"),
        ]
    if subj == "math":
        return [
            ("列式/建模", "把条件翻译成方程、不等式或关系式"),
            ("推导/计算", "按步骤变形或运算，关键依据写清楚"),
            ("结果与检验", "给出结果并回代/估算检验"),
        ]
    return [
        ("思路/依据", "明确使用的概念、条件或方法"),
        ("关键过程", "写出关键推导或步骤"),
        ("结果/表达", "给出结论并检查是否符合题意"),
    ]


def build_step_rubric(
    question_text: str,
    solution_text: str = "",
    *,
    steps: list[Any] | None = None,
    points: int | float | None = None,
    subject: str = "",
) -> dict[str, Any]:
    """Build a normalized rubric with total and per-item max scores."""
    extracted = extract_solution_steps(solution_text, steps=steps)
    derived_from = "steps" if extracted else "generic"
    if not extracted:
        extracted = _generic_steps(subject)
    try:
        total = float(points) if points is not None and float(points) > 0 else float(len(extracted))
    except (TypeError, ValueError):
        total = float(len(extracted))
    if total <= 0:
        total = float(len(extracted))
    count = max(1, len(extracted))
    base = round(total / count, 2)
    items: list[dict[str, Any]] = []
    assigned = 0.0
    for index, (label, criterion) in enumerate(extracted, start=1):
        if index == count:
            maximum = round(total - assigned, 2)
        else:
            maximum = base
        assigned += maximum
        items.append({
            "id": f"s{index}",
            "index": index,
            "label": label,
            "criterion": criterion,
            "max": max(0.0, maximum),
        })
    return {
        "total": round(total, 2),
        "items": items,
        "derived_from": derived_from,
        "question_chars": len(str(question_text or "")),
    }


def format_rubric_prompt(rubric: dict[str, Any]) -> str:
    lines = [
        "\n\n【按步骤采分（AI 阅卷）】",
        f"本题总分：{rubric.get('total')}。请按以下评分点逐项给分；不要把“最终答案错”直接等同于“前面过程全错”：",
    ]
    for item in rubric.get("items") or []:
        lines.append(f"- {item.get('id')}（{item.get('max')} 分）{item.get('label')}：{item.get('criterion')}")
    lines.extend([
        "在 JSON 中追加：",
        '"step_scores":[{"id":"s1","awarded":0,"max":2,"status":"awarded|partial|missed","evidence":"学生作答中的对应步骤/数值"}]',
        "要求：awarded 必须在 0..max；只对学生实际写出的步骤给分，"
        "没有写出的步骤记 missed；若学生在某处划掉/涂改，只按最终保留的步骤采分；"
        "evidence 必须引用学生原答（不要编造）。",
        "若无法判断步骤归属，step_scores 留空数组，不要猜分。",
    ])
    return "\n".join(lines)


def normalize_step_scores(
    data: dict[str, Any],
    rubric: dict[str, Any] | None,
) -> dict[str, Any]:
    """Validate/clamp model step_scores and compute partial_score totals."""
    result = dict(data or {})
    if not isinstance(rubric, dict) or not isinstance(rubric.get("items"), list):
        return result
    rubric_items = {str(item.get("id")): item for item in rubric["items"] if isinstance(item, dict)}
    raw_scores = result.get("step_scores")
    normalized: list[dict[str, Any]] = []
    if isinstance(raw_scores, list):
        for index, raw in enumerate(raw_scores[:12], start=1):
            if not isinstance(raw, dict):
                continue
            item_id = str(raw.get("id") or f"s{index}")
            item = rubric_items.get(item_id)
            if item is None:
                # Match by ordinal when the model used a different id scheme.
                item = rubric.get("items")[index - 1] if index - 1 < len(rubric["items"]) else None
                if item is None:
                    continue
                item_id = str(item.get("id") or f"s{index}")
            try:
                maximum = max(0.0, float(item.get("max") or 0))
            except (TypeError, ValueError):
                maximum = 0.0
            try:
                awarded = float(raw.get("awarded") if raw.get("awarded") is not None else raw.get("score") or 0)
            except (TypeError, ValueError):
                awarded = 0.0
            awarded = max(0.0, min(maximum, awarded))
            status = str(raw.get("status") or "").strip().lower()
            if status not in {"awarded", "partial", "missed"}:
                if awarded <= 0:
                    status = "missed"
                elif awarded >= maximum:
                    status = "awarded"
                else:
                    status = "partial"
            normalized.append({
                "id": item_id,
                "awarded": round(awarded, 2),
                "max": round(maximum, 2),
                "status": status,
                "evidence": _clean(raw.get("evidence"), 160),
            })
    if normalized:
        awarded_total = round(sum(row["awarded"] for row in normalized), 2)
        max_total = round(sum(float(item.get("max") or 0) for item in rubric["items"]), 2)
        result["step_scores"] = normalized
        result["partial_score"] = {
            "awarded": awarded_total,
            "total": max_total,
            "ratio": round(awarded_total / max_total, 4) if max_total > 0 else 0.0,
        }
        result["step_rubric"] = rubric
    elif isinstance(result.get("partial_score"), dict):
        result["step_rubric"] = rubric
    return result


__all__ = [
    "build_step_rubric",
    "extract_solution_steps",
    "format_rubric_prompt",
    "normalize_step_scores",
]
