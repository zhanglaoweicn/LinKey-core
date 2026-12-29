"""Supplemental curriculum taxonomy runtime tests.

Locks the safety contracts of the math/physics taxonomy supplement:
1. store loads only metadata (no question/answer bank payload);
2. matching accepts clear topic questions and refuses pure calculation/irrelevant text;
3. teaching_block only appends taxonomy context when a card misses, preserving card priority;
4. prerequisite_lesson_block fills missing graph directions with [ref:...] hints only.
"""

from __future__ import annotations

import pytest

from deeptutor.services.curriculum_taxonomy import (
    list_topics,
    match_topic,
    taxonomy_block,
)
from deeptutor.services.knowledge_cards.runtime_context import (
    prerequisite_lesson_block,
    teaching_block,
)


def test_taxonomy_store_counts_and_no_question_bank_fields():
    topics = list_topics()
    assert len(topics) == 1152
    assert sum(1 for t in topics if t.get("subject") == "math") == 883
    assert sum(1 for t in topics if t.get("subject") == "physics") == 269
    for topic in topics[:20]:
        assert "answer" not in topic
        assert "prompt" not in topic
        assert "question" not in topic


def test_match_hits_topic_and_refuses_unsafe_inputs():
    hits = match_topic("什么是函数的表示方法")
    assert hits and hits[0][0]["name"] == "函数的表示方法"
    hits = match_topic("用列举法求概率，袋中有2个红球和1个白球，不放回摸两次")
    assert hits and hits[0][0]["name"] == "用列举法求概率"
    hits = match_topic("铁块浸没水中排开 200 立方厘米水，求浮力")
    assert hits and hits[0][0]["subject"] == "physics" and "浮力" in hits[0][0]["name"]
    # Conservative posture: incidentals like “直角三角形” must not force a
    # wrong concept match.
    assert match_topic("计算 -7+3-(-5)") == []
    assert match_topic("今天天气真不错啊朋友们") == []
    assert match_topic("已知直角三角形两条直角边为6和8，求斜边") == []


def test_taxonomy_block_is_bounded_and_has_scope_checkpoints():
    block = taxonomy_block("什么是函数的表示方法", mode="visual")
    assert "课程知识图谱参考" in block
    assert "函数的表示方法" in block
    assert "分镜检查点" in block
    assert "课标范围参考" in block
    assert "不替代内置知识卡" in block
    assert len(block) <= 760
    # Lesson mode uses the lesson wording.
    lesson = taxonomy_block("什么是函数的表示方法", mode="lesson")
    assert "课件检查点" in lesson


def test_teaching_block_supplement_only_when_card_misses(monkeypatch):
    # Avoid telemetry side effects on the unmatched path.
    import deeptutor.services.knowledge_cards.telemetry as telemetry

    monkeypatch.setattr(telemetry, "log_unmatched", lambda *a, **k: None)
    # Force the card-miss path: the localized 5200-card bundle now covers
    # "小数的意义", so monkeypatch the deterministic card lookup to None.
    import deeptutor.services.knowledge_cards.runtime_context as runtime_context

    q = "小数的意义是什么"
    with monkeypatch.context() as miss:
        miss.setattr(runtime_context, "card_for_question", lambda *a, **k: None)
        block = teaching_block(q, mode="visual")
    assert "教学边界" in block and "课程知识图谱参考" in block
    assert block.index("教学边界") < block.index("课程知识图谱参考")

    # Card hit remains authoritative and is not mixed with taxonomy block.
    card_q = "铁块浸没水中排开 200 立方厘米水，求浮力，并用阿基米德原理解释"
    hit = teaching_block(card_q, mode="visual")
    assert hit.startswith("【本类题的标准口径")
    assert "课程知识图谱参考" not in hit


def test_prerequisite_fallback_fills_empty_graph_directions_only():
    # math-006 has no kgraph edges; taxonomy supplies both prior and follow-up.
    block = prerequisite_lesson_block("math-006", language="zh")
    assert "先修知识回顾" in block and "后续知识承接" in block
    assert "[ref:cnm_" in block
    assert "补充说明" in block
    # Existing graph edges are untouched (still use original card/node ids).
    existing = prerequisite_lesson_block("math-003", language="zh")
    assert "先修知识回顾" in existing and "math-001" in existing
    assert "后续知识承接" in existing
