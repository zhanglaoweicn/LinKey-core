"""知识卡 → 讲题口径摘要 —— 供 K12 系统块注入的紧凑文本。

红线（2026-12-03）：
- **例题绝不进摘要**。example_problems 自带答案，注入讲题块等于把答案递给
  学生，与 k12_tutor 的反抄答案红线直接冲突。摘要只含"怎么讲"，不含"题"。
- 长度封顶：摘要是每轮系统提示的一部分，超长既烧 token又稀释纪律块；
  默认 1000 字硬上限，超出按优先级截断（定义 > 错法 > 步骤 > 提示）。
- 任何环节失败返回空串，绝不挡讲题（与 block.py 的画像摘要同一纪律）。
"""

from __future__ import annotations

from typing import Any

#: 摘要硬上限（字符）。定义+错法+步骤+提示四段都压在这之内。
_MAX_CHARS = 1000

_STEP_CAP = 5     # 最多注入的讲法步骤数
_MISTAKE_CAP = 3  # 最多注入的常见错法数


def _text(v: Any) -> str:
    return str(v or "").strip()


def _steps_text(card: dict[str, Any]) -> str:
    steps = card.get("teaching_steps") or []
    out: list[str] = []
    for i, s in enumerate(steps[:_STEP_CAP], 1):
        if isinstance(s, dict):
            head, detail = _text(s.get("step")), _text(s.get("detail"))
            out.append(f"{i}. {head}：{detail}" if head and detail else f"{i}. {head or detail}")
        else:
            out.append(f"{i}. {_text(s)}")
    return "\n".join(x for x in out if x.strip() != "" and x.strip() != ".")


def _mistakes_text(card: dict[str, Any]) -> str:
    diagnostic = card.get("diagnostic")
    if isinstance(diagnostic, dict):
        patterns = [p for p in (diagnostic.get("error_patterns") or []) if isinstance(p, dict)]
        if patterns:
            out: list[str] = []
            for p in patterns[:_MISTAKE_CAP]:
                pattern = _text(p.get("pattern"))
                next_move = _text(p.get("next_move"))
                if pattern:
                    out.append(f"- {pattern}" + (f" → {next_move}" if next_move else ""))
            if out:
                return "\n".join(out)
    mistakes = card.get("common_mistakes") or []
    out = []
    for m in mistakes[:_MISTAKE_CAP]:
        if isinstance(m, dict):
            # 兼容 {pattern, why, fix} 等变体：按值拼接可读化
            parts = [_text(v) for v in m.values() if _text(v)]
            line = "——".join(parts[:3]) if parts else ""
        else:
            line = _text(m)
        if line:
            out.append(f"- {line}")
    return "\n".join(out)


def _hints_text(card: dict[str, Any]) -> str:
    hints = card.get("hints_ladder") or []
    return "；".join(_text(h) for h in hints if _text(h))


def card_digest(card: dict[str, Any] | None, max_chars: int = _MAX_CHARS) -> str:
    """把一张知识卡压成讲题口径块。卡无效或内容为空返回空串。"""
    if not isinstance(card, dict) or not card.get("id"):
        return ""
    title = _text(card.get("title"))
    definition = _text(card.get("definition"))
    if not title or not definition:
        return ""
    lines = [
        f"【本类题的标准口径：{title}】",
        f"- 定义/法则：{definition}",
    ]
    key_points = [ _text(k) for k in (card.get("key_points") or []) if _text(k) ]
    if key_points:
        lines.append("- 关键点：" + "；".join(key_points[:3]))
    mastery = [_text(item) for item in (card.get("mastery_evidence") or []) if _text(item)]
    if mastery:
        lines.append("- 掌握证据：" + "；".join(mastery[:3]))
    mistakes = _mistakes_text(card)
    if mistakes:
        lines.append("- 学生最常错：" + mistakes.replace("\n", "；"))
    steps = _steps_text(card)
    if steps:
        lines.append("- 讲解顺序参考（按这个顺序引导，不要跳步）：\n" + steps)
    hints = _hints_text(card)
    if hints:
        lines.append("- 提示阶梯参考（学生说不会时逐级给，不直接给答案）：" + hints)
    lines.append(
        "- 以上口径来自内置知识点库：术语、符号、讲法顺序与卡片保持一致；"
        "本题若超出卡片覆盖范围（卡片例题、变式与本题无关），按口径自主判断，不硬套。"
    )
    text = "\n".join(lines)
    if len(text) <= max_chars:
        return text
    # 截断保完整段落：保留头部直到预算用尽（定义/关键点/错法天然在前）
    cut = text[:max_chars].rsplit("\n", 1)[0]
    return cut + "\n- （口径卡过长，已截断）"


__all__ = ["card_digest"]
