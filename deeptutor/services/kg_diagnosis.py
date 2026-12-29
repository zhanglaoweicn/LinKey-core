"""本地学习诊断：把「这道题/这个薄弱点为什么卡住 + 先补什么」讲清楚。

数据全部来自本机已同步知识快照与本地错题本，不上传学生数据、不调用模型：
- 目标定位：kp_id / 薄弱点标题 / 题干 → 图谱节点 + 知识卡；
- 错因证据：本地错题 error_tags、掌握度、错题叙述；
- 先修缺口：课程图谱已审核先修边 + 教材目录先修（明确标注“建议/待复核”）；
- 教材出处：把图谱边/节点上的 book_id / section_id / pages 解析为可读引用；
- 练习建议：先补前置 → 针对性训练 → 回到错题本复测。

失败开放：任何文件缺失/损坏都返回可展示的空结果，不挡薄弱点页面。
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

ERROR_TAG_META: dict[str, dict[str, str]] = {
    "concept_confusion": {
        "label": "概念不清",
        "detail": "对核心概念、适用条件或边界还没分清，容易把相近概念混在一起。",
        "hint": "先回看定义，各举一个正例和一个反例，再回来做基础辨析。",
    },
    "prerequisite_gap": {
        "label": "前置知识断层",
        "detail": "当前知识点依赖的先前概念/技能没有打牢，导致一步卡住后面都接不上。",
        "hint": "先补前置知识点，再回头做这一类题，不要直接刷同类题。",
    },
    "modeling_failure": {
        "label": "建模/方法选择",
        "detail": "把文字条件翻译成图、式子或关系时出了问题，或选错了方法。",
        "hint": "先画图或列表把条件逐条翻译，再判断该用哪个方法。",
    },
    "reasoning_break": {
        "label": "推理断链",
        "detail": "每一步单看会，但不知道下一步该做什么，步骤之间缺少连接依据。",
        "hint": "从问题往前推一步：要得到结论还缺什么条件？把依据写出来。",
    },
    "calculation": {
        "label": "计算不稳",
        "detail": "思路方向正确，但运算顺序、符号或单位等计算环节出错。",
        "hint": "只检查最容易出错的一行：运算顺序、符号、单位，再做一次独立验算。",
    },
    "misread": {
        "label": "审题偏差",
        "detail": "漏看、看反或误解题意中的条件与问题。",
        "hint": "逐句圈出已知条件和所求，复述一遍题目再动笔。",
    },
    "expression_gap": {
        "label": "表达不清",
        "detail": "心里有想法，但步骤或结论写不完整、写不清依据。",
        "hint": "把「结论」和「依据」分开写，再合上讲一遍。",
    },
    "memory_decay": {
        "label": "记忆不牢",
        "detail": "需要调用的定义、公式或结论想不起来。",
        "hint": "把要点分成两三组，回想关键词后再做题。",
    },
    "transfer_difficulty": {
        "label": "迁移困难",
        "detail": "原题会做，换一个情境或问法就不知道怎么用。",
        "hint": "对比这道题和上次那道题：哪些条件变了，哪些方法仍然成立。",
    },
    "attention_start": {
        "label": "启动/注意力困难",
        "detail": "面对题目迟迟难以开始，或注意力容易跳走。",
        "hint": "先只做最容易的第一步，做完再决定下一步。",
    },
    "pretend_understand": {
        "label": "假会",
        "detail": "看答案觉得懂了，但合上答案讲不出来或做不出来。",
        "hint": "合上答案，用自己的话讲一遍关键步骤，讲不清的地方就是卡点。",
    },
    "hint_dependency": {
        "label": "依赖提示",
        "detail": "需要提示才能推进，独立完成还有困难。",
        "hint": "先自己写出第一步，再对照提示，不要直接看完整答案。",
    },
}

_TAG_ALIASES: dict[str, str] = {
    "概念不清": "concept_confusion",
    "概念混淆": "concept_confusion",
    "审题": "misread",
    "审题偏差": "misread",
    "计算": "calculation",
    "计算失误": "calculation",
    "建模失败": "modeling_failure",
    "推理断链": "reasoning_break",
    "前置断层": "prerequisite_gap",
    "前置知识断层": "prerequisite_gap",
}

_PUNCT_RE = re.compile(r"[\s\u3000-\u303f!-/:-@\[-`{-~，。；：？！（）《》“”‘’、·…—]+")


def _norm(text: Any) -> str:
    return _PUNCT_RE.sub("", str(text or "").lower())


def _clean_str(value: Any, limit: int = 400) -> str:
    return str(value or "").strip()[:limit]


def _subjects_match(a: str, b: str) -> bool:
    a, b = str(a or "").strip().lower(), str(b or "").strip().lower()
    return bool(a and b and a != "other" and a == b)


# ---------- data loading (mtime cached, fail-open) ----------


_INDEX_CACHE: dict[str, Any] = {"key": None, "points": [], "by_id": {}}
_GRAPH_INDEX_CACHE: dict[str, Any] = {"key": None, "nodes": {}, "edges": []}


def _load_k12_points(home: str | os.PathLike | None = None) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    try:
        from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir

        root = _resolve_knowledge_subdir("k12", home)
        if not isinstance(root, Path):
            return [], {}
        path = root / "index.json"
        key = (str(path), path.stat().st_mtime_ns)
    except Exception:  # noqa: BLE001
        return [], {}
    if _INDEX_CACHE["key"] == key:
        return _INDEX_CACHE["points"], _INDEX_CACHE["by_id"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], {}
    points = data.get("points") if isinstance(data, dict) and isinstance(data.get("points"), list) else []
    points = [p for p in points if isinstance(p, dict) and p.get("id")]
    by_id = {str(p.get("id")): p for p in points}
    _INDEX_CACHE.update(key=key, points=points, by_id=by_id)
    return points, by_id


def _load_graph(home: str | os.PathLike | None = None) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    try:
        from deeptutor.services import curriculum_context as cc

        nodes, edges = cc._load(home)  # noqa: SLF001 — 同包只读复用 mtime 缓存
        return nodes, edges
    except Exception:  # noqa: BLE001
        return {}, []


def _merge_graph_with_extras(
    nodes: dict[str, dict[str, Any]],
    home: str | os.PathLike | None = None,
) -> dict[str, dict[str, Any]]:
    """节点清单缺失时补上 extra_nodes（兼容旧快照未合并的情况）。"""
    merged = dict(nodes)
    try:
        from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir

        root = _resolve_knowledge_subdir("kgraph", home)
        if isinstance(root, Path):
            extra_path = root / "extra_nodes.json"
            if extra_path.is_file():
                key = (str(extra_path), extra_path.stat().st_mtime_ns)
                if _GRAPH_INDEX_CACHE["key"] == key:
                    extras = _GRAPH_INDEX_CACHE["edges"]  # type: ignore[assignment]
                else:
                    extras_raw = json.loads(extra_path.read_text(encoding="utf-8"))
                    extras = extras_raw if isinstance(extras_raw, list) else []
                    _GRAPH_INDEX_CACHE.update(key=key, nodes=nodes, edges=extras)
                for node in extras:
                    if isinstance(node, dict) and node.get("id"):
                        merged.setdefault(str(node["id"]), node)
    except Exception:  # noqa: BLE001
        pass
    return merged


def _load_cards(home: str | os.PathLike | None = None) -> list[dict[str, Any]]:
    try:
        from deeptutor.services.knowledge_cards.store import list_cards

        return list_cards(home)
    except Exception:  # noqa: BLE001
        return []


def _prereq_dropped_topics(home: str | os.PathLike | None = None) -> set[str]:
    """Topics with a human-reviewed drop decision (overrides.edges drop=true).

    The chapter-order fallback must not re-introduce a prerequisite that a
    reviewer explicitly rejected.
    """
    try:
        from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir

        root = _resolve_knowledge_subdir("kgraph", home)
        if not isinstance(root, Path):
            return set()
        data = json.loads((root / "overrides.json").read_text(encoding="utf-8"))
        edges = data.get("edges") if isinstance(data, dict) else None
        dropped: set[str] = set()
        if isinstance(edges, dict):
            for key, value in edges.items():
                if isinstance(value, dict) and value.get("drop") and "->" in str(key):
                    topic = str(key).split("->", 1)[0].strip()
                    if topic:
                        dropped.add(topic)
        return dropped
    except Exception:  # noqa: BLE001
        return set()


# ---------- target resolution ----------


def _make_target(
    *,
    pid: str,
    node: dict[str, Any] | None,
    point: dict[str, Any] | None,
    card: dict[str, Any] | None,
    method: str,
    score: float = 0.0,
) -> dict[str, Any]:
    title = (
        _clean_str((card or {}).get("title"))
        or _clean_str((point or {}).get("title"))
        or _clean_str((node or {}).get("name"))
        or pid
    )
    subject = _clean_str((node or {}).get("subject") or (point or {}).get("subject") or (card or {}).get("subject"))
    grade = _clean_str((node or {}).get("grade") or (point or {}).get("grade") or (card or {}).get("grade"))
    chapter = _clean_str((node or {}).get("chapter") or (point or {}).get("chapter") or (card or {}).get("chapter"))
    definition = _clean_str(
        (card or {}).get("definition") or (point or {}).get("definition_hint") or (node or {}).get("definition"),
        320,
    )
    return {
        "id": pid,
        "kp_id": str((point or {}).get("id") or pid),
        "name": title,
        "title": title,
        "subject": subject,
        "grade": grade,
        "chapter": chapter,
        "node_type": _clean_str((node or {}).get("node_type") or "concept"),
        "card_id": _clean_str((card or {}).get("id") or pid),
        "card_title": _clean_str((card or {}).get("title") or q_title(node, point)),
        "card_available": card is not None,
        "definition": definition,
        "match_method": method,
        "match_score": round(float(score or 0.0), 2),
        "source": "card" if card is not None else ("graph" if node is not None else "index"),
    }


def q_title(node: dict[str, Any] | None, point: dict[str, Any] | None) -> str:
    return _clean_str((node or {}).get("name") or (point or {}).get("title"))


def _resolve_target(
    *,
    grade_band: str = "",
    kp_id: str = "",
    kp: str = "",
    question_text: str = "",
    subject: str = "",
    home: str | os.PathLike | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    nodes_all, _edges = _load_graph(home)
    nodes = _merge_graph_with_extras(nodes_all, home)
    points, points_by_id = _load_k12_points(home)
    cards = _load_cards(home)
    cards_by_id = {str(c.get("id") or ""): c for c in cards if c.get("id")}
    node_by_id = {str(k): v for k, v in nodes.items() if k}
    subject = _clean_str(subject).lower()

    def build(pid: str, method: str, score: float) -> dict[str, Any]:
        return _make_target(
            pid=pid,
            node=node_by_id.get(pid),
            point=points_by_id.get(pid),
            card=cards_by_id.get(pid),
            method=method,
            score=score,
        )

    # 1) explicit id
    raw_id = _clean_str(kp_id, 80)
    if raw_id and (raw_id in node_by_id or raw_id in points_by_id or raw_id in cards_by_id):
        return build(raw_id, "id", 1000.0), []

    query = _clean_str(kp, 120)
    if query == "加法" and subject in ("", "math"):
        pair = re.fullmatch(r"(?:计算[:：]?)?([1-9][0-9])[+＋]([1-9][0-9])(?:[=＝][?？]?)?",
                            re.sub(r"\s+", "", question_text or ""))
        if pair:
            a, b = map(int, pair.groups())
            query = ("进位加法" if a % 10 + b % 10 >= 10 else "不进位加法") + "（两位数加两位数）"
    nq = _norm(query)
    if not nq and not _clean_str(question_text):
        return None, []

    from deeptutor.services.knowledge_cards.runtime_context import _card_band

    bands = ("primary_low", "primary_high", "junior", "senior_high")

    def above_level(pid: str) -> bool:
        if grade_band not in bands:
            return False
        grade = (node_by_id.get(pid, {}).get("grade") or points_by_id.get(pid, {}).get("grade")
                 or cards_by_id.get(pid, {}).get("grade"))
        level = _card_band({"grade": grade})
        return level in bands and bands.index(level) > bands.index(grade_band)

    # 2) title / name matching: exact first, then prefix/contains.
    scored: list[tuple[float, str, str]] = []
    seen_ids: set[str] = set()
    sources: list[tuple[str, str, str, str]] = []
    for pid, card in cards_by_id.items():
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        sources.append((pid, str(card.get("title") or ""), str(card.get("chapter") or ""), str(card.get("subject") or "")))
    for pid, point in points_by_id.items():
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        sources.append((pid, str(point.get("title") or ""), str(point.get("chapter") or ""), str(point.get("subject") or "")))
    for pid, node in node_by_id.items():
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        sources.append((pid, str(node.get("name") or ""), str(node.get("chapter") or ""), str(node.get("subject") or "")))

    if nq:
        for pid, title, chapter, subj in sources:
            nt = _norm(title)
            if not nt:
                continue
            base = _norm(title.split("：")[0].split(":")[0])
            if nq == nt or nq == base:
                score = 1000.0
            elif nt.startswith(nq) or base.startswith(nq):
                score = 820.0 - max(0, len(nt) - len(nq)) * 0.5
            elif nq in nt:
                score = 660.0 - max(0, len(nt) - len(nq)) * 0.4
            elif nt in nq and len(nt) >= 4:
                score = 560.0 - (len(nq) - len(nt)) * 0.3
            else:
                continue
            # A partial title such as 加法 must not imply a gap in later grades.
            if score < 1000 and above_level(pid):
                continue
            if subject and _subjects_match(subject, subj):
                score += 80.0
            elif subject and subj and not _subjects_match(subject, subj):
                score -= 120.0
            # prefer a real card/graph target over bare index when scores tie
            if pid in cards_by_id or pid in node_by_id:
                score += 5.0
            scored.append((score, pid, "title"))
        scored.sort(key=lambda row: (-row[0], len(row[1]), row[1]))
        if scored:
            best_score, best_pid, method = scored[0]
            if best_score >= 450:
                alternatives = [
                    {"id": pid, "title": _clean_str(cards_by_id.get(pid, {}).get("title") or points_by_id.get(pid, {}).get("title") or node_by_id.get(pid, {}).get("name"))}
                    for _s, pid, _m in scored[1:4]
                    if pid != best_pid
                ]
                return build(best_pid, method, best_score), alternatives

    # 3) question text → existing deterministic card matcher.
    question = _clean_str(question_text, 1200)
    if question:
        try:
            from deeptutor.services.knowledge_cards.match import match_question

            pool = cards
            if subject and subject not in ("other", "unknown"):
                same = [c for c in cards if str(c.get("subject") or "").lower() == subject]
                if same:
                    pool = same
            hits = match_question(question, cards=pool, top_k=1, min_title=1)
            if not hits:
                hits = match_question(question, cards=pool, top_k=1)
            if hits:
                card, score = hits[0]
                cid = str(card.get("id") or "")
                if cid and not above_level(cid):
                    return build(cid, "question", float(score or 0.0)), []
        except Exception:  # noqa: BLE001
            logger.debug("kg_diagnosis question match failed", exc_info=True)

    return None, []


# ---------- mistakes / gaps / evidence ----------


def _mistake_row(m: Any) -> dict[str, Any]:
    status = getattr(m, "status", "")
    return {
        "id": str(getattr(m, "id", "") or ""),
        "status": str(getattr(status, "value", status) or ""),
        "card_id": str(getattr(m, "card_id", "") or ""),
        "structure_title": str(getattr(m, "structure_title", "") or ""),
        "knowledge_points": list(getattr(m, "knowledge_points", []) or []),
        "error_tags": [str(x) for x in (getattr(m, "error_tags", []) or []) if str(x)],
        "mastery_probability": getattr(m, "mastery_probability", None),
        "mastery_reason": str(getattr(m, "mastery_reason", "") or ""),
        "mistake_analysis": str(getattr(m, "mistake_analysis", "") or ""),
    }


def _load_selected_mistakes(
    *,
    child_id: str,
    mistake_ids: list[str],
    target: dict[str, Any] | None,
    kp: str,
    home: str | os.PathLike | None = None,
) -> list[dict[str, Any]]:
    try:
        from deeptutor.services.mistakes.store import MistakeStore

        store: Any = MistakeStore(home=home) if home else MistakeStore()
        items = store.list(child_id=child_id) if child_id else store.list()
    except Exception:  # noqa: BLE001
        return []
    rows = [_mistake_row(m) for m in items]
    wanted = {str(x) for x in (mistake_ids or []) if str(x)}
    if wanted:
        picked = [r for r in rows if r["id"] in wanted]
        if picked:
            return picked
    if target is None:
        return []
    tid = _norm(target.get("id"))
    card_id = _norm(target.get("card_id"))
    title = _norm(target.get("title"))
    base_title = _norm(str(target.get("title") or "").split("：")[0].split(":")[0])
    kp_n = _norm(kp)
    out: list[dict[str, Any]] = []
    for row in rows:
        if row["card_id"] and (_norm(row["card_id"]) in {tid, card_id}):
            out.append(row)
            continue
        labels = [_norm(x) for x in row["knowledge_points"] + [row["structure_title"]] if _norm(x)]
        if any(
            label == title
            or label == base_title
            or (kp_n and (label == kp_n or (len(label) >= 4 and label in kp_n) or (len(kp_n) >= 4 and kp_n in label)))
            or (len(label) >= 4 and (label in title or title in label))
            for label in labels
        ):
            out.append(row)
    return out


def _load_mastery_evidence(
    child_id: str,
    target: dict[str, Any],
    home: str | os.PathLike | None = None,
) -> dict[str, Any] | None:
    if not child_id:
        return None
    try:
        from deeptutor.services.k12_study.evidence import get_node

        row = get_node(child_id, str(target.get("id") or ""), home=home)
        if not row or not isinstance(row.get("node"), dict):
            return None
        node = row["node"]
        return {
            "node_id": str(node.get("node_id") or target.get("id") or ""),
            "mastery_level": int(node.get("mastery_level") or 0),
            "evidence_state": str(node.get("evidence_state") or ""),
            "next_review_at": node.get("next_review_at"),
            "evidence_count": len(row.get("evidence") or []),
        }
    except Exception:  # noqa: BLE001
        return None


def _collect_prerequisites(
    target: dict[str, Any],
    *,
    points: list[dict[str, Any]],
    points_by_id: dict[str, dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    cards_by_id: dict[str, dict[str, Any]],
    home: str | os.PathLike | None = None,
) -> list[dict[str, Any]]:
    tid = str(target.get("id") or "")
    out: dict[str, dict[str, Any]] = {}

    def title_for(pid: str, fallback: str = "") -> str:
        return (
            _clean_str((cards_by_id.get(pid) or {}).get("title"))
            or _clean_str((points_by_id.get(pid) or {}).get("title"))
            or _clean_str((nodes.get(pid) or {}).get("name"))
            or fallback
            or pid
        )

    def add(pid: str, *, depth: int, review: str, strength: str, evidence: Any = None, source: str) -> None:
        if not pid or pid == tid:
            return
        reviewed = review in ("ai_reviewed", "human_reviewed") and (
            str(strength or "") in ("hard", "soft") or source != "prereq_edge"
        )
        row = out.get(pid)
        if row is None:
            row = {
                "id": pid,
                "name": title_for(pid),
                "subject": _clean_str(
                    (nodes.get(pid) or {}).get("subject")
                    or (points_by_id.get(pid) or {}).get("subject")
                    or (cards_by_id.get(pid) or {}).get("subject")
                ),
                "depth": depth,
                "status": "reviewed" if reviewed else "hint",
                "reviewed": reviewed,
                "review": review or "seed",
                "strength": strength or "",
                "source": source,
                "evidence": [],
                "is_gap": False,
                "gap_reason": "",
            }
            out[pid] = row
        else:
            row["depth"] = min(int(row["depth"]), depth)
            if reviewed:
                row.update(status="reviewed", reviewed=True, review=review)
        if isinstance(evidence, list):
            for ref in evidence:
                if isinstance(ref, dict) and ref not in row["evidence"]:
                    row["evidence"].append(ref)

    # 1) reviewed/hint graph prerequisite edges (include unreviewed explicitly as hints)
    try:
        from deeptutor.services import curriculum_context as cc

        for item in cc.prerequisites_of(tid, depth=2, include_unreviewed=True, home=home):
            review = str(item.get("review") or "seed")
            add(
                str(item.get("id") or ""),
                depth=int(item.get("depth") or 1),
                review=review,
                strength=str(item.get("strength") or ""),
                evidence=item.get("evidence"),
                source="prereq_edge",
            )
    except Exception:  # noqa: BLE001
        pass

    # 2) curriculum index prerequisites as explicit hints (never claim reviewed)
    point = points_by_id.get(tid) or {}
    for pid in point.get("prerequisites") or []:
        if isinstance(pid, str):
            add(pid, depth=1, review="seed", strength="soft", source="curriculum_index")
    card = cards_by_id.get(tid) or {}
    for pid in card.get("prerequisites") or []:
        if isinstance(pid, str):
            add(pid, depth=1, review="seed", strength="soft", source="card_index")

    # 3) fallback order hint: previous point(s) in the same textbook chapter.
    #    Only used when no graph/card/index precursor exists; clearly marked hint.
    #    If a reviewer explicitly dropped this topic's prerequisites, do not
    #    resurrect one from chapter order.
    if not out and tid not in _prereq_dropped_topics(home):
        target_idx = next(
            (i for i, p in enumerate(points) if str(p.get("id") or "") == tid), -1
        )
        if target_idx > 0:
            t_point = points[target_idx]
            same_subject = str(t_point.get("subject") or "").lower()
            same_grade = str(t_point.get("grade") or "")
            same_chapter = _norm(t_point.get("chapter"))
            added = 0
            for j in range(target_idx - 1, -1, -1):
                q = points[j]
                if str(q.get("subject") or "").lower() != same_subject:
                    continue
                if str(q.get("grade") or "") != same_grade:
                    continue
                if not same_chapter or _norm(q.get("chapter")) != same_chapter:
                    continue
                add(
                    str(q.get("id") or ""),
                    depth=1,
                    review="seed",
                    strength="soft",
                    source="curriculum_order",
                )
                added += 1
                if added >= 2:
                    break
    rows = sorted(out.values(), key=lambda r: (0 if r["reviewed"] else 1, int(r["depth"]), r["name"]))
    return rows[:10]


def _tag_counts(
    mistakes: list[dict[str, Any]],
    extra_tags: list[str],
) -> Counter[str]:
    counts: Counter[str] = Counter()
    for row in mistakes:
        for tag in row.get("error_tags") or []:
            canonical = _TAG_ALIASES.get(tag, tag)
            if canonical in ERROR_TAG_META:
                if row.get("status") in ("resolved", "archived"):
                    counts[canonical] += 0  # resolved mistakes do not count as active cause
                else:
                    counts[canonical] += 1
    for tag in extra_tags:
        canonical = _TAG_ALIASES.get(tag, tag)
        if canonical in ERROR_TAG_META:
            counts[canonical] += 1
    return counts


def _build_causes(counts: Counter[str], *, mistake_count: int) -> list[dict[str, Any]]:
    total = sum(counts.values())
    rows: list[dict[str, Any]] = []
    for code, count in counts.most_common(4):
        meta = ERROR_TAG_META.get(code)
        if not meta:
            continue
        confidence = round(min(0.95, 0.45 + 0.5 * (count / max(1, total))), 2)
        rows.append({
            "code": code,
            "label": meta["label"],
            "detail": meta["detail"],
            "hint": meta["hint"],
            "count": int(count),
            "confidence": confidence,
        })
    if not rows and mistake_count > 0:
        rows.append({
            "code": "unclear",
            "label": "错因尚未标注",
            "detail": "这道题还没有明确的错因标签；先按题目步骤自查，或让讲题助手带着回忆卡在哪一步。",
            "hint": "把卡住的具体一步圈出来，再开始讲解或练习。",
            "count": 0,
            "confidence": 0.3,
        })
    return rows


def _collect_evidence(
    target: dict[str, Any] | None,
    prerequisites: list[dict[str, Any]],
    *,
    nodes: dict[str, dict[str, Any]],
    home: str | os.PathLike | None = None,
) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    if target:
        node = nodes.get(str(target.get("id") or "")) or {}
        for ref in node.get("source_refs") or []:
            if isinstance(ref, dict):
                item = dict(ref)
                if not item.get("quote") and target.get("definition"):
                    # 节点自身的定义不是教材原文引文；只作为图谱摘要附注，不冒充教材摘录。
                    item.pop("quote", None)
                refs.append(item)
    for pre in prerequisites:
        for ref in pre.get("evidence") or []:
            if isinstance(ref, dict):
                refs.append(ref)
    try:
        from deeptutor.services.textbook_structure import resolve_references

        resolved = resolve_references(refs, home=home, limit=5)
    except Exception:  # noqa: BLE001
        resolved = []
    # Fallback: expose raw refs if structure index is unavailable (still useful book_id/page)
    if not resolved and refs:
        for ref in refs[:4]:
            book_id = _clean_str(ref.get("book_id") or ref.get("section_id"), 80)
            if not book_id and not ref.get("page"):
                continue
            pages = ref.get("pages")
            page = ref.get("page")
            resolved.append({
                "book_id": _clean_str(ref.get("book_id"), 80),
                "section_id": _clean_str(ref.get("section_id"), 80),
                "book_title": "",
                "label": book_id + (
                    f" · p.{page}" if page is not None
                    else (f" · pp.{pages[0]}-{pages[1]}" if isinstance(pages, list) and len(pages) >= 2 else "")
                ),
                "pages": pages if isinstance(pages, list) else [],
                "page": page,
                "quote": _clean_str(ref.get("quote"), 200),
            })
    # attach quote excerpt from edge evidence only (never fabricate textbook quote)
    for item in resolved:
        quote = _clean_str(item.get("quote"), 180)
        if quote:
            item["quote"] = quote
    return resolved


def _build_gaps(
    prerequisites: list[dict[str, Any]],
    *,
    counts: Counter[str],
    mistakes: list[dict[str, Any]],
    all_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    has_prereq_tag = counts.get("prerequisite_gap", 0) > 0
    has_concept = counts.get("concept_confusion", 0) > 0
    low_mastery = False
    probs = [
        float(r["mastery_probability"])
        for r in mistakes
        if isinstance(r.get("mastery_probability"), (int, float))
    ]
    if probs and sum(probs) / len(probs) <= 0.5:
        low_mastery = True
    active_total = sum(1 for r in all_rows if r.get("status") == "active")
    gaps: list[dict[str, Any]] = []
    for pre in prerequisites:
        pid = _norm(pre.get("id"))
        ptitle = _norm(pre.get("name"))
        related = []
        for row in all_rows:
            if row.get("status") != "active":
                continue
            if _norm(row.get("card_id")) == pid:
                related.append(row)
                continue
            labels = [
                _norm(x)
                for x in (row.get("knowledge_points") or []) + [row.get("structure_title") or ""]
                if _norm(x)
            ]
            if any(l == ptitle or (len(ptitle) >= 4 and (ptitle in l or l in ptitle)) for l in labels):
                related.append(row)
        reason = ""
        confidence = 0.0
        if related:
            reason = f"你在前置知识点「{pre['name']}」上也有 {len(related)} 道活跃错题。"
            confidence = 0.86
        elif has_prereq_tag and pre.get("depth") == 1:
            reason = "这次错题的错因标注了「前置知识断层」，建议先检查这个前置。"
            confidence = 0.66
        elif has_concept and low_mastery and pre.get("depth") == 1 and len(gaps) < 2:
            reason = "该类题掌握度偏低且伴随概念混淆，这个前置概念可能没打牢。"
            confidence = 0.52
        if reason:
            gaps.append({
                "id": pre["id"],
                "name": pre["name"],
                "subject": pre.get("subject") or "",
                "reviewed": bool(pre.get("reviewed")),
                "status": pre.get("status") or "hint",
                "reason": reason,
                "confidence": round(confidence, 2),
                "related_mistakes": len(related),
            })
        if len(gaps) >= 4:
            break
    # If no prereq rows exist but the tag asks for prerequisite check, say so explicitly.
    if not gaps and has_prereq_tag and active_total:
        gaps.append({
            "id": "",
            "name": "前置知识",
            "subject": "",
            "reviewed": False,
            "status": "hint",
            "reason": "错因标注了前置知识断层，但本知识点在课程图谱中还没有可用的前置条目；先回看知识卡的定义与基础例题。",
            "confidence": 0.45,
            "related_mistakes": 0,
        })
    return gaps


# ---------- public API ----------


def diagnose(
    *,
    kp_id: str = "",
    kp: str = "",
    question_text: str = "",
    error_tags: list[str] | None = None,
    mistake_ids: list[str] | None = None,
    subject: str = "",
    child_id: str = "",
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    """生成一份确定性、可解释的学习诊断。永远不抛异常。"""
    try:
        from deeptutor.services import profiles

        band = ""
        if child_id and home is None:
            try:
                band = profiles.grade_band_for(child_id)
            except (OSError, ValueError):
                logger.debug("Cannot determine learner grade", exc_info=True)
        target, alternatives = _resolve_target(
            grade_band=band,
            kp_id=kp_id,
            kp=kp,
            question_text=question_text,
            subject=subject,
            home=home,
        )
        _nodes_raw, _edges = _load_graph(home)
        nodes = _merge_graph_with_extras(_nodes_raw, home)
        points, points_by_id = _load_k12_points(home)
        cards = _load_cards(home)
        cards_by_id = {str(c.get("id") or ""): c for c in cards if c.get("id")}

        child = _clean_str(child_id, 120) or "default"
        extra_tags = [str(x) for x in (error_tags or []) if str(x)]
        selected = _load_selected_mistakes(
            child_id=child,
            mistake_ids=[str(x) for x in (mistake_ids or []) if str(x)],
            target=target,
            kp=kp,
            home=home,
        )
        # All local mistakes are used only for prerequisite gap cross-checking.
        try:
            from deeptutor.services.mistakes.store import MistakeStore

            store: Any = MistakeStore(home=home) if home else MistakeStore()
            all_rows = [_mistake_row(m) for m in store.list(child_id=child)]
        except Exception:  # noqa: BLE001
            all_rows = selected

        active = [r for r in selected if r.get("status") == "active"] or selected
        counts = _tag_counts(active, extra_tags)
        causes = _build_causes(counts, mistake_count=len(active))

        prerequisites: list[dict[str, Any]] = []
        gaps: list[dict[str, Any]] = []
        if target:
            prerequisites = _collect_prerequisites(
                target,
                points=points,
                points_by_id=points_by_id,
                nodes=nodes,
                cards_by_id=cards_by_id,
                home=home,
            )
            gaps = _build_gaps(
                prerequisites,
                counts=counts,
                mistakes=active,
                all_rows=all_rows,
            )
            for pre in prerequisites:
                pre["is_gap"] = any(g["id"] and g["id"] == pre["id"] for g in gaps)
                if pre["is_gap"]:
                    pre["gap_reason"] = next(
                        (g["reason"] for g in gaps if g["id"] == pre["id"]), ""
                    )

        evidence = _collect_evidence(target, prerequisites, nodes=nodes, home=home)
        if target:
            try:
                from deeptutor.services.textbook_structure import locate_curriculum_topic

                located = locate_curriculum_topic(
                    subject=str(target.get("subject") or ""),
                    grade=str(target.get("grade") or ""),
                    chapter=str(target.get("chapter") or ""),
                    title=str(target.get("title") or ""),
                    home=home,
                )
                if located and not any(
                    e.get("book_id") == located.get("book_id")
                    and e.get("section_id") == located.get("section_id")
                    for e in evidence
                ):
                    evidence = (evidence + [located])[:5]
            except Exception:  # noqa: BLE001
                pass
        mastery_evidence = _load_mastery_evidence(child, target, home=home) if target else None

        probs = [
            float(r["mastery_probability"])
            for r in active
            if isinstance(r.get("mastery_probability"), (int, float))
        ]
        mastery = {
            "active_mistakes": len(active),
            "labeled_tags": sum(counts.values()),
            "avg_mastery": round(sum(probs) / len(probs), 2) if probs else None,
            "evidence": mastery_evidence,
        }

        label = _clean_str(kp, 80) or (target or {}).get("title") or ""
        actions: list[dict[str, Any]] = []
        if gaps:
            first_gap = gaps[0]
            if first_gap.get("name"):
                actions.append({
                    "id": "prerequisite",
                    "label": f"先补前置：{first_gap['name']}",
                    "kind": "prerequisite",
                    "reason": first_gap["reason"],
                    "href": f"/tutor/boost?kp={_quote(first_gap['name'])}",
                })
        if label:
            actions.append({
                "id": "training",
                "label": "专项训练这一类",
                "kind": "training",
                "reason": "用同类题验证刚才补的概念是否真的会用。",
                "href": f"/tutor/training?kp={_quote(label)}",
            })
        if target and target.get("card_available"):
            actions.append({
                "id": "lesson",
                "label": "看知识卡/微课讲解",
                "kind": "lesson",
                "reason": "先看标准讲法步骤，再回来做题。",
                "href": "/tutor/knowledge-lessons",
            })

        notes: list[str] = []
        if target is None:
            notes.append("没有在本地知识图谱/知识卡中定位到这个知识点，以下只根据错题标签给出建议。")
        if prerequisites and not any(p.get("reviewed") for p in prerequisites):
            if any(p.get("source") == "curriculum_order" for p in prerequisites):
                notes.append("当前前置关系来自教材目录顺序（待复核），仅作为学习顺序提示，不作为硬性结论。")
            else:
                notes.append("当前前置关系来自教材目录/图谱种子边（待复核），仅作为学习顺序提示，不作为硬性结论。")
        if target and target.get("source") == "index":
            notes.append("已定位到知识点索引，但本地还未同步到对应的知识卡全文。")

        return {
            "ok": True,
            "matched": target is not None,
            "target": target,
            "alternatives": alternatives if target is not None else [],
            "mastery": mastery,
            "probable_causes": causes,
            "prerequisites": prerequisites,
            "gaps": gaps,
            "evidence": evidence,
            "actions": actions[:4],
            "notes": notes,
            "visibility": "local-only",
        }
    except Exception as exc:  # noqa: BLE001 — 诊断失败开放，不能挡主流程
        logger.warning("kg_diagnosis failed: %s", exc)
        return {
            "ok": False,
            "matched": False,
            "target": None,
            "alternatives": [],
            "mastery": {"active_mistakes": 0, "labeled_tags": 0, "avg_mastery": None, "evidence": None},
            "probable_causes": [],
            "prerequisites": [],
            "gaps": [],
            "evidence": [],
            "actions": [],
            "notes": ["诊断暂不可用，已跳过，不影响薄弱点练习。"],
            "visibility": "local-only",
        }


def _quote(value: str) -> str:
    try:
        from urllib.parse import quote

        return quote(str(value or ""), safe="")
    except Exception:  # noqa: BLE001
        return str(value or "")


__all__ = ["diagnose", "ERROR_TAG_META"]
