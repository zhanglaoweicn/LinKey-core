"""Rule-based error attribution for teacher-marked / manual mistakes (2026-11-25).

Teacher-marked pages often carry only a red cross (no written reason) and the
manual-entry form may leave the tag empty. This module gives a deterministic
first pass: teacher's comment wins when it names a reason, otherwise subject +
question wording choose one of the same five ErrorTag values the grading model
uses. It never invents a student answer or a diagnosis paragraph.
"""

from __future__ import annotations

from .models import ErrorTag

_PRIORITY = (
    ErrorTag.CALCULATION.value,
    ErrorTag.MISREAD.value,
    ErrorTag.CONCEPT_CONFUSION.value,
    ErrorTag.MODELING_FAILURE.value,
    ErrorTag.REASONING_BREAK.value,
)

_COMMENT_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("当成", "当作", "误认为", "混淆", "搞反", "弄反"), ErrorTag.CONCEPT_CONFUSION.value),
    (("计算", "算错", "粗心", "运算", "算数", "数值"), ErrorTag.CALCULATION.value),
    (("看错", "看漏", "漏看", "审题", "读题", "问的是", "条件没"), ErrorTag.MISREAD.value),
    (("概念", "定义", "公式", "性质", "定理", "法则"), ErrorTag.CONCEPT_CONFUSION.value),
    (("图", "作图", "列式", "建模", "比例", "关系式", "单位", "量纲"), ErrorTag.MODELING_FAILURE.value),
    (("步骤", "思路", "下一步", "推理", "证明", "为什么", "断"), ErrorTag.REASONING_BREAK.value),
)

_SUBJECT_RULES: dict[str, tuple[tuple[tuple[str, ...], str], ...]] = {
    "math": (
        (("证明", "三角形", "圆", "相似", "全等", "几何", "平行", "垂直"), ErrorTag.REASONING_BREAK.value),
        (("应用", "比例", "函数", "行程", "工程", "浓度", "方案"), ErrorTag.MODELING_FAILURE.value),
        (("计算", "方程", "化简", "求值", "根", "式", "运算"), ErrorTag.CALCULATION.value),
        (("概念", "定义", "判断", "选择", "性质"), ErrorTag.CONCEPT_CONFUSION.value),
    ),
    "physics": (
        (("计算", "单位", "量纲", "数值", "有效数字"), ErrorTag.CALCULATION.value),
        (("电路", "受力", "实验", "图像", "运动", "浮力", "压强", "机械", "光路"), ErrorTag.MODELING_FAILURE.value),
        (("概念", "定义", "公式", "判断"), ErrorTag.CONCEPT_CONFUSION.value),
    ),
    "chemistry": (
        (("配平", "方程式", "计算", "物质的量", "浓度"), ErrorTag.CALCULATION.value),
        (("实验", "装置", "流程", "推断", "除杂", "制备"), ErrorTag.MODELING_FAILURE.value),
        (("概念", "定义", "性质", "判断"), ErrorTag.CONCEPT_CONFUSION.value),
    ),
    "biology": (
        (("遗传", "实验", "图表", "曲线", "分析", "推理"), ErrorTag.REASONING_BREAK.value),
        (("概念", "定义", "结构", "功能", "判断"), ErrorTag.CONCEPT_CONFUSION.value),
    ),
}

_DEFAULT_BY_SUBJECT = {
    "math": ErrorTag.CALCULATION.value,
    "physics": ErrorTag.CONCEPT_CONFUSION.value,
    "chemistry": ErrorTag.CONCEPT_CONFUSION.value,
    "biology": ErrorTag.CONCEPT_CONFUSION.value,
    "chinese": ErrorTag.MISREAD.value,
    "english": ErrorTag.MISREAD.value,
}


def _ordered(tags: list[str]) -> list[str]:
    seen: list[str] = []
    for tag in _PRIORITY:
        if tag in tags and tag not in seen:
            seen.append(tag)
    for tag in tags:
        if tag not in seen:
            seen.append(tag)
    return seen[:2]


def infer_error_tags(
    question_text: str,
    subject: str = "",
    *,
    teacher_comment: str = "",
) -> list[str]:
    """Return 1-2 ErrorTag values; deterministic, no LLM call."""
    comment = str(teacher_comment or "").strip()
    if comment:
        matched = [tag for words, tag in _COMMENT_RULES if any(word in comment for word in words)]
        if matched:
            return _ordered(matched)

    text = f"{question_text or ''} {comment}"
    rules = _SUBJECT_RULES.get(str(subject or "").strip().lower())
    if rules:
        matched = [tag for words, tag in rules if any(word in text for word in words)]
        if matched:
            return _ordered(matched)
    return [_DEFAULT_BY_SUBJECT.get(str(subject or "").strip().lower(), ErrorTag.CONCEPT_CONFUSION.value)]


__all__ = ["infer_error_tags"]
