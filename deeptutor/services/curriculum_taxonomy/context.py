"""Prompt-context adapters for the supplemental curriculum taxonomy.

Only metadata is rendered: topic name/scope, mastery checkpoints, prerequisite
names/reasons and mapped standard clauses. Question prompts/answers never enter
this module. Every block carries an explicit priority note so existing reviewed
knowledge cards and textbooks remain authoritative.
"""

from __future__ import annotations

import re
from typing import Any

from deeptutor.services.curriculum_taxonomy.match import match_topic
from deeptutor.services.curriculum_taxonomy.store import (
    followups_for,
    list_topics,
)

_MAX_CHARS = 760
_TYPE_CN = {
    "conceptual": "概念理解",
    "procedural": "程序/技能",
    "reasoning": "推理",
    "application": "应用",
    "modeling": "建模",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _clamp(text: str, limit: int = _MAX_CHARS) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit("\n", 1)[0]
    return cut + "\n- （参考块过长，已截断）"


def _infer_subject(text: str) -> str:
    try:
        from deeptutor.agents.video_lesson.meta import infer_subject

        return str(infer_subject(text) or "").strip().lower()
    except Exception:  # noqa: BLE001 — inference is optional
        return ""


def _pre_lines(topic: dict[str, Any], limit: int = 3) -> list[str]:
    lines: list[str] = []
    for pre in (topic.get("prerequisites") or [])[:limit]:
        if not isinstance(pre, dict):
            continue
        name = _text(pre.get("name"))
        if not name:
            continue
        strength = "硬先修" if str(pre.get("strength") or "") == "hard" else "软先修"
        reason = _text(pre.get("reason"))
        lines.append(
            f"{name}（{strength}" + (f"：{reason}" if reason else "") + "）"
        )
    return lines


def _standard_line(topic: dict[str, Any]) -> str:
    for item in (topic.get("standards") or [])[:1]:
        if not isinstance(item, dict):
            continue
        text = _text(item.get("text"))
        if text:
            conf = _text(item.get("confidence"))
            label = f"（映射置信度 {conf}）" if conf else ""
            return text + label
    return ""


def taxonomy_block(
    question_text: str,
    *,
    mode: str = "visual",
    max_chars: int = _MAX_CHARS,
    subject: str | None = None,
) -> str:
    """Build a bounded supplemental scope block, or "" when unmatched."""
    raw = _text(question_text)
    if not raw:
        return ""
    inferred = _infer_subject(raw) if subject is None else str(subject).strip().lower()
    # Only math/physics are in this index. If another subject is confidently
    # detected, do not cross-match into math/physics.
    if inferred and inferred not in {"math", "physics", "chemistry", "biology"}:
        return ""
    if inferred == "chemistry" or inferred == "biology" or inferred == "chinese":
        return ""
    hits = match_topic(raw, subject=inferred if inferred in {"math", "physics"} else None, top_k=1)
    if not hits:
        return ""
    topic, _score = hits[0]
    name = _text(topic.get("name"))
    if not name:
        return ""
    label = (
        "分镜检查点"
        if mode == "visual"
        else ("讲解检查点" if mode == "solve" else "课件检查点")
    )
    scope = _text(topic.get("description"))
    grade = _text(topic.get("grade_label"))
    chapter = _text(topic.get("chapter"))
    domain = _text(topic.get("domain"))
    type_label = _TYPE_CN.get(_text(topic.get("type")), _text(topic.get("type")))
    lines = [
        f"【课程知识图谱参考（内置卡未命中补充｜{name}｜{grade}）】",
        f"- 范围：{scope}" if scope else "",
        "- 章节与领域："
        + "｜".join(x for x in (chapter, domain, type_label) if x),
    ]
    criteria = [_text(x) for x in (topic.get("mastery_criteria") or []) if _text(x)]
    if criteria:
        lines.append(
            f"- {label}（按此覆盖，不新增超纲目标）："
            + "；".join(f"{i}. {c}" for i, c in enumerate(criteria[:3], 1))
        )
    pre = _pre_lines(topic)
    if pre:
        lines.append("- 前置衔接（仅作导入/回顾线索，未审核）：" + "；".join(pre))
    math_links = topic.get("math_links") or []
    if math_links:
        link_lines = [
            f"{_text(x.get('name') or x.get('id'))}（{_text(x.get('reason'))}）"
            for x in math_links[:2]
            if isinstance(x, dict) and _text(x.get("name") or x.get("id"))
        ]
        if link_lines:
            lines.append("- 用到的数学知识：" + "；".join(link_lines))
    std_line = _standard_line(topic)
    if std_line:
        lines.append(f"- 课标范围参考（AI 映射，仅用于约束不超纲）：{std_line}")
    lines.append(
        "- 使用纪律：本块只校准知识点范围、术语与检查点，不替代内置知识卡或教材；"
        "与知识卡/教材冲突时以它们为准；不扩展本块之外的超纲方法，不编造结论；"
        "不引入额外例题或答案。"
    )
    return _clamp("\n".join(x for x in lines if x), max_chars)


def _match_card_topic(card: dict[str, Any]) -> dict[str, Any] | None:
    """Map a knowledge card to a taxonomy topic (exact title prefix first)."""
    subj = _text(card.get("subject")).lower()
    if subj not in {"math", "physics"}:
        return None
    title = _text(card.get("title"))
    if not title:
        return None
    head = re.split(r"[：:]", title, maxsplit=1)[0].strip()
    topics = [t for t in list_topics() if _text(t.get("subject")).lower() == subj]
    if head:
        exact = [t for t in topics if _text(t.get("name")) == head]
        if exact:
            return exact[0]
    # Fall back to title+chapter matching against the same subject.
    text = " ".join(x for x in (title, _text(card.get("chapter")), _text(card.get("grade"))) if x)
    hits = match_topic(text, subject=subj, top_k=1)
    return hits[0][0] if hits else None


def taxonomy_prerequisite_for_card(
    card: dict[str, Any],
    *,
    max_prior: int = 4,
    max_next: int = 4,
) -> tuple[list[str], list[str], str]:
    """Return ``(prior_lines, next_lines, topic_id)`` for a card.

    Used only when the curated kgraph/card prerequisite lists are empty, so
    the existing graph remains the primary authority.
    """
    topic = _match_card_topic(card)
    if not topic:
        return [], [], ""
    tid = str(topic.get("id") or "")
    prior: list[str] = []
    for pre in (topic.get("prerequisites") or [])[:max_prior]:
        if not isinstance(pre, dict):
            continue
        pid = _text(pre.get("id"))
        name = _text(pre.get("name"))
        if not name:
            continue
        reason = _text(pre.get("reason"))
        prior.append(
            f"- [ref:{pid}] {name}（{'硬先修' if pre.get('strength') == 'hard' else '软先修'}"
            + (f"：{reason}" if reason else "")
            + "）"
        )
    nxt: list[str] = []
    for item in followups_for(tid)[:max_next]:
        name = _text(item.get("name"))
        if name:
            nxt.append(f"- [ref:{item.get('id')}] {name}")
    return prior, nxt, tid


__all__ = ["taxonomy_block", "taxonomy_prerequisite_for_card"]
