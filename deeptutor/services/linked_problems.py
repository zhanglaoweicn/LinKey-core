# -*- coding: utf-8 -*-
"""关联原题只读检索（ML-05 / 交接稿 §7.6-§7.7）。

红线（本服务的结构性保证，不靠调用方自觉）：

- **只读**：不写错题本、不进复习调度、不产生任何状态（§7.6）；
- **两源闭集**：错题本（Mistake 条目）+ 作业会话（/homework/read 归组）——
  绝不联网、不题库（N-08）。``source`` 恒为 ``homework_page``；
  ``exam_paper`` 待客户端标注来源后启用（诚实登记，不冒充）；
- **答案零出户**（N-01）：输出契约不含 correct_answer/wrong_answer——
  服务层**根本不读**这两个字段；
- **child_id 隔离**（AC-I）：错题由调用方按 child_id 过滤传入；会话记录
  自 ML-03 起携带 child_id（/read 表单，ML-04 建档前恒为 "default"）；
- **prereq 关系**：机制预留（``prereq_structure_ids`` 参数），KG 前置链的
  概念→结构映射等 ML-02 的 kg_terms 汇合点接通，本批调用方恒传空——
  没有数据就不编造 prereq 关系。

纯函数设计：候选集由调用方（路由）汇齐传入，本模块只做关系判定、去重、
排序与契约收口——可独立测试，不反向依赖路由内部实现。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from deeptutor.services.mistakes.structure import (
    StructureHit,
    _bigrams,
    _cosine,
    _load_index,
    match_structure,
)

#: 「同一道题」判定阈值。**刻意高于**路由整卷归组的 0.62：那边是同一张照片
#: 的两个拍摄区（文本近乎相同）；这里是跨来源找同一道题——同套路的**不同题**
#: 本来就措辞相近（都是"有两个不等实数根，求 m 的取值范围"），0.62 会把
#: 两道不同的原题误并成一道（实测复现）。≥0.9 才当真重复。
_SIMILAR_THRESHOLD = 0.9

_RELATION_RANK = {"same_structure": 0, "same_kp": 1, "prereq": 2}

#: 输出契约字段（§7.6 + §7.7 题干摘录）——白名单键，答案面进不来
_OUTPUT_KEYS = (
    "problem_id",
    "page_id",
    "bbox",
    "relation_type",
    "source",
    "question_excerpt",
    "structure_title",
    "confidence",
)

#: 题干摘录上限（§7.7：只展示题干摘录，不带整卷）
_EXCERPT_LEN = 80


@dataclass(frozen=True)
class LinkedProblem:
    problem_id: str
    page_id: str
    relation_type: str
    source: str
    question_excerpt: str
    structure_title: str
    confidence: float
    bbox: list[int] | None = None
    evidence_ref: str = field(default="")

    def to_dict(self) -> dict[str, Any]:
        out = {
            "problem_id": self.problem_id,
            "page_id": self.page_id,
            "bbox": self.bbox,
            "relation_type": self.relation_type,
            "source": self.source,
            "question_excerpt": self.question_excerpt,
            "structure_title": self.structure_title,
            "confidence": self.confidence,
        }
        if self.evidence_ref:
            out["evidence_ref"] = self.evidence_ref
        return out


def _similar(a: str, b: str) -> bool:
    va, vb = _bigrams(a), _bigrams(b)
    return bool(va and vb) and _cosine(va, vb) >= _SIMILAR_THRESHOLD


def _card_by_structure_id(structure_id: str) -> dict[str, Any] | None:
    index = _load_index()
    if index is None:
        return None
    for card in index.cards:
        if str(card.get("structure_id") or "") == structure_id:
            return card
    return None


def _relation_for(
    sid: str, target_sid: str, target_kp: str, prereq_ids: Iterable[str]
) -> str | None:
    """候选结构 → 关系类型；无关返回 None（不硬归，AC-27 同口径）。"""
    if not sid:
        return None
    if sid == target_sid:
        return "same_structure"
    if target_kp:
        card = _card_by_structure_id(sid)
        if card and str(card.get("kp_id") or "") == target_kp:
            return "same_kp"
    if sid in set(prereq_ids):
        return "prereq"
    return None


def _excerpt(text: str) -> str:
    return " ".join(str(text or "").split())[:_EXCERPT_LEN]


def find_linked_problems(
    *,
    target_structure_id: str,
    target_kp_id: str = "",
    subject: str = "",
    exclude_text: str = "",
    prereq_structure_ids: Iterable[str] = (),
    limit: int = 4,
    mistakes: Iterable[Any] = (),
    session_problems: Iterable[dict[str, Any]] = (),
) -> list[dict[str, Any]]:
    """同 kp / 同结构（/前置）的历史原题，§7.6 契约收口。

    ``mistakes``：Mistake 条目（调用方已按 child_id 过滤）；结构卡锚定
    优先读存量 ``structure_id``，未锚定的错题**跳过**（不现场硬配）。
    ``session_problems``：``{text, confidence, bbox, id, page_id}``——
    现场锚定（``match_structure``），拿不到结构就跳过。

    排序：same_structure → same_kp → prereq，同级按置信度降序；
    ``exclude_text`` 与候选两两相似去重（先到先得）。
    """
    target_sid = str(target_structure_id or "").strip()
    target_kp = str(target_kp_id or "").strip()
    if not target_sid and not target_kp:
        return []
    if not target_sid:
        # 只有 kp_id：从 kp 反查代表结构卡（同 kp_id 的第一张）
        index = _load_index()
        if index is None:
            return []
        for card in index.cards:
            if str(card.get("kp_id") or "") == target_kp:
                target_sid = str(card.get("structure_id") or "")
                break
        if not target_sid:
            return []
    target_card = _card_by_structure_id(target_sid)
    if target_kp == "" and target_card is not None:
        target_kp = str(target_card.get("kp_id") or "")
    target_title = str((target_card or {}).get("title") or "")

    candidates: list[LinkedProblem] = []

    for m in mistakes:
        sid = str(getattr(m, "structure_id", "") or "")
        rel = _relation_for(sid, target_sid, target_kp, prereq_structure_ids)
        if rel is None:
            continue
        text = str(getattr(m, "question_text", "") or "")
        if not text or _similar(text, exclude_text):
            continue
        candidates.append(
            LinkedProblem(
                problem_id=str(getattr(m, "id", "") or ""),
                page_id=str(getattr(m, "source_page_id", "") or ""),
                relation_type=rel,
                source="homework_page",
                question_excerpt=_excerpt(text),
                structure_title=str(getattr(m, "structure_title", "") or "") or target_title,
                confidence=float(getattr(m, "structure_confidence", 0.0) or 0.0),
                bbox=list(getattr(m, "source_bbox", None) or []) or None,
                evidence_ref=f"错题本 · {sid}",
            )
        )

    for prob in session_problems:
        text = str(prob.get("text") or "")
        hit: StructureHit | None = match_structure(text, subject=subject)
        if hit is None:
            continue
        rel = _relation_for(
            hit.structure_id, target_sid, target_kp, prereq_structure_ids
        )
        if rel is None:
            continue
        if _similar(text, exclude_text):
            continue
        candidates.append(
            LinkedProblem(
                problem_id=str(prob.get("id") or ""),
                page_id=str(prob.get("page_id") or ""),
                relation_type=rel,
                source="homework_page",
                question_excerpt=_excerpt(text),
                structure_title=str(hit.title or "") or target_title,
                confidence=float(prob.get("confidence") or 0.0),
                bbox=list(prob.get("bbox") or []) or None,
                evidence_ref=f"作业会话 · {hit.structure_id}",
            )
        )

    # 两两相似去重（先到先得）：同一道题从错题本与会话两侧进来只留一条
    deduped: list[LinkedProblem] = []
    for cand in sorted(
        candidates,
        key=lambda c: (_RELATION_RANK.get(c.relation_type, 9), -c.confidence),
    ):
        if any(_similar(cand.question_excerpt, kept.question_excerpt) for kept in deduped):
            continue
        deduped.append(cand)
        if len(deduped) >= max(1, int(limit)):
            break
    return [c.to_dict() for c in deduped]
