"""Curriculum KG v2 context helpers (prerequisites, evidence, experiments/figures).

Read-only, local, deterministic; reads the synced or bundled ``knowledge/kgraph``.
All query helpers fail open (return empty data) when the graph is missing/corrupt.

Teaching-safety rule: reviewed edges (``review in {ai_reviewed, human_reviewed}``
with ``strength in {hard, soft}``) are used for teaching conclusions. Unreviewed
edges are only returned as hints when explicitly requested
(``include_unreviewed=True``) or when ``KG_ALLOW_UNREVIEWED=1``.
"""

from __future__ import annotations

import json
import os
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

CACHE: dict[str, Any] = {"key": None, "nodes": {}, "edges": []}


def enabled() -> bool:
    return os.environ.get("KG_V2_ENABLED", "1").strip() not in {"0", "false", "False", "no"}


def allow_unreviewed() -> bool:
    return os.environ.get("KG_ALLOW_UNREVIEWED", "0").strip() in {"1", "true", "True", "yes"}


def _kgraph_dir(home: str | os.PathLike | None = None) -> Path | None:
    try:
        from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir

        root = _resolve_knowledge_subdir("kgraph", home)
        return root if isinstance(root, Path) else None
    except Exception:  # noqa: BLE001
        return None


def _load(home: str | os.PathLike | None = None) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    root = _kgraph_dir(home)
    if root is None:
        return {}, []
    nodes_path = root / "nodes.json"
    edges_path = root / "edges.json"
    try:
        key = (
            str(nodes_path),
            nodes_path.stat().st_mtime,
            edges_path.stat().st_mtime,
        )
    except OSError:
        return {}, []
    if CACHE["key"] == key:
        return CACHE["nodes"], CACHE["edges"]
    try:
        nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
        edges = json.loads(edges_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, []
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return {}, []
    from deeptutor.services.knowledge_cards.primary_pilot import extend_graph
    extend_graph(nodes, edges)
    by_id = {
        str(n.get("id")): n for n in nodes if isinstance(n, dict) and n.get("id")
    }
    edge_rows = [e for e in edges if isinstance(e, dict)]
    CACHE.update(key=key, nodes=by_id, edges=edge_rows)
    return by_id, edge_rows


def _endpoints(edge: dict[str, Any]) -> tuple[str, str]:
    # v1 edges: topicId/prerequisiteId (+ source=provenance). v2 edges also keep
    # topicId/prerequisiteId for prerequisites_for; other types use source/target.
    source = edge.get("topicId") or edge.get("source") or ""
    target = edge.get("prerequisiteId") or edge.get("target") or ""
    return str(source).strip(), str(target).strip()


def _edge_type(edge: dict[str, Any]) -> str:
    return str(edge.get("type") or "prerequisites_for")


def _is_reviewed(edge: dict[str, Any]) -> bool:
    review = str(edge.get("review") or "seed")
    if review not in {"ai_reviewed", "human_reviewed"}:
        return False
    if _edge_type(edge) == "prerequisites_for":
        return str(edge.get("strength") or "") in {"hard", "soft"}
    return True


def _usable(edge: dict[str, Any], include_unreviewed: bool) -> bool:
    return include_unreviewed or allow_unreviewed() or _is_reviewed(edge)


def _brief_edge(edge: dict[str, Any], *, depth: int = 1) -> dict[str, Any]:
    row: dict[str, Any] = {
        "type": _edge_type(edge),
        "strength": edge.get("strength") or "",
        "review": edge.get("review") or "seed",
        "depth": depth,
    }
    if edge.get("confidence") is not None:
        row["confidence"] = edge["confidence"]
    if isinstance(edge.get("evidence"), list) and edge["evidence"]:
        row["evidence"] = edge["evidence"]
    return row


def prerequisites_of(
    node_id: str,
    *,
    depth: int = 1,
    include_unreviewed: bool | None = None,
    home: str | os.PathLike | None = None,
) -> list[dict[str, Any]]:
    nodes, edges = _load(home)
    if node_id not in nodes:
        return []
    if include_unreviewed is None:
        include_unreviewed = allow_unreviewed()
    include_unreviewed = bool(include_unreviewed)
    prereq_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for edge in edges:
        if _edge_type(edge) != "prerequisites_for":
            continue
        src, dst = _endpoints(edge)
        if not src or not dst:
            continue
        if not _usable(edge, include_unreviewed):
            continue
        prereq_map[src].append((dst, edge))  # type: ignore[arg-type]
    result: list[dict[str, Any]] = []
    seen = {node_id}
    queue = deque([(node_id, 1)])
    max_depth = max(1, int(depth))
    while queue:
        current, level = queue.popleft()
        if level > max_depth:
            continue
        for target, edge in prereq_map.get(current, []):
            if target in seen:
                continue
            seen.add(target)
            node = nodes.get(target) or {}
            result.append({
                "id": target,
                "name": str(node.get("name") or target),
                "node_type": str(node.get("node_type") or "concept"),
                **_brief_edge(edge, depth=level),
            })
            if level < max_depth:
                queue.append((target, level + 1))
    return result


def successors_of(
    node_id: str,
    *,
    depth: int = 1,
    include_unreviewed: bool | None = None,
    home: str | os.PathLike | None = None,
) -> list[dict[str, Any]]:
    nodes, edges = _load(home)
    if node_id not in nodes:
        return []
    if include_unreviewed is None:
        include_unreviewed = allow_unreviewed()
    include_unreviewed = bool(include_unreviewed)
    succ_map: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for edge in edges:
        if _edge_type(edge) != "prerequisites_for":
            continue
        src, dst = _endpoints(edge)
        if not src or not dst or not _usable(edge, include_unreviewed):
            continue
        succ_map[dst].append((src, edge))
    result: list[dict[str, Any]] = []
    seen = {node_id}
    queue = deque([(node_id, 1)])
    max_depth = max(1, int(depth))
    while queue:
        current, level = queue.popleft()
        if level > max_depth:
            continue
        for target, edge in succ_map.get(current, []):
            if target in seen:
                continue
            seen.add(target)
            node = nodes.get(target) or {}
            result.append({
                "id": target,
                "name": str(node.get("name") or target),
                "node_type": str(node.get("node_type") or "concept"),
                **_brief_edge(edge, depth=level),
            })
            if level < max_depth:
                queue.append((target, level + 1))
    return result


def related_context(
    node_id: str,
    *,
    home: str | os.PathLike | None = None,
    include_unreviewed: bool | None = None,
) -> dict[str, Any]:
    """Assemble typed context for lessons/solving: prereqs, experiments, figures, evidence."""
    nodes, edges = _load(home)
    if include_unreviewed is None:
        include_unreviewed = allow_unreviewed()
    include_unreviewed = bool(include_unreviewed)
    node = nodes.get(node_id) or {}
    result: dict[str, Any] = {
        "node": node,
        "prerequisites": prerequisites_of(
            node_id, depth=2, include_unreviewed=include_unreviewed, home=home
        ),
        "successors": successors_of(
            node_id, depth=1, include_unreviewed=include_unreviewed, home=home
        ),
        "experiments": [],
        "figures": [],
        "skills": [],
        "concepts": [],
        "exercises": [],
        "evidence": [],
    }
    evidence: list[dict[str, Any]] = []
    if isinstance(node.get("source_refs"), list):
        evidence.extend(x for x in node["source_refs"] if isinstance(x, dict))
    for edge in edges:
        etype = _edge_type(edge)
        src, dst = _endpoints(edge)
        if not _usable(edge, include_unreviewed):
            continue
        if etype == "verifies" and dst == node_id:
            exp = nodes.get(src) or {}
            result["experiments"].append({
                "id": src,
                "name": str(exp.get("name") or src),
                "instruments": exp.get("instruments"),
                "phenomena": exp.get("phenomena"),
                "conclusion": exp.get("conclusion"),
                **_brief_edge(edge),
            })
            if isinstance(edge.get("evidence"), list):
                evidence.extend(x for x in edge["evidence"] if isinstance(x, dict))
        elif etype in {"illustrates", "refers_to"} and dst == node_id:
            fig = nodes.get(src) or {}
            result["figures"].append({
                "id": src,
                "name": str(fig.get("name") or src),
                "description": fig.get("description"),
                "role": fig.get("role"),
                **_brief_edge(edge),
            })
        elif etype == "tests_concept" and dst == node_id:
            ex = nodes.get(src) or {}
            result["exercises"].append({
                "id": src,
                "name": str(ex.get("name") or src),
                "stem": str(ex.get("stem") or "")[:120],
                **_brief_edge(edge),
            })
        elif etype == "tests_skill" and dst == node_id:
            ex = nodes.get(src) or {}
            result["exercises"].append({
                "id": src,
                "name": str(ex.get("name") or src),
                **_brief_edge(edge),
            })
        elif etype == "tests_concept" and src == node_id:
            concept = nodes.get(dst) or {}
            result["concepts"].append({
                "id": dst,
                "name": str(concept.get("name") or dst),
                **_brief_edge(edge),
            })
        elif etype == "tests_skill" and src == node_id:
            skill = nodes.get(dst) or {}
            result["skills"].append({
                "id": dst,
                "name": str(skill.get("name") or dst),
                **_brief_edge(edge),
            })
    seen_evidence: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in evidence:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if key in seen_evidence:
            continue
        seen_evidence.add(key)
        deduped.append(item)
    result["evidence"] = deduped[:8]
    for key in ("experiments", "figures", "skills", "concepts", "exercises"):
        result[key] = result[key][:4]
    return result


def format_lesson_kg_context(
    node_id: str,
    *,
    language: str = "zh",
    max_chars: int = 600,
    tutor_recap: bool = False,
    home: str | os.PathLike | None = None,
) -> str:
    """Compact prompt block for v2 reviewed KG extras; returns "" when nothing new."""
    if not enabled():
        return ""
    ctx = related_context(node_id, home=home)
    node = ctx.get("node") or {}
    if not node:
        return ""
    lines: list[str] = []
    zh = str(language or "zh").lower().startswith("zh")
    if tutor_recap:
        # Only offer a short diagnostic if the student needs it. An edge does
        # not prove that this learner has a gap. Keep indirect dependencies out.
        direct = [row for row in ctx.get("prerequisites", [])
                  if row.get("depth") == 1 and row.get("review") in {"human_reviewed", "ai_reviewed"}
                  and row.get("strength") in {"hard", "soft"} and row.get("name")
                  and row.get("name") != row.get("id") and row.get("evidence")]
        direct.sort(key=lambda row: (row["strength"] != "hard", row["review"] != "human_reviewed"))
        if direct:
            lines.append("【先修诊断】仅在学生卡住时，选一项用短问题确认，不预判学生不会。"
                         if zh else "[Prerequisites] If stuck, check one idea without assuming a gap.")
            for row in direct[:2]:
                tag = ("必要基础" if zh else "Required") if row["strength"] == "hard" else (
                    "辅助回顾" if zh else "Optional")
                lines.append(f"- {tag} · {str(row['name'])[:64]}")
    if ctx.get("experiments"):
        if zh:
            lines.append("【相关实验（课程图谱 v2）】")
        else:
            lines.append("[Related experiments (KG v2)]")
        for exp in ctx["experiments"]:
            parts = []
            if exp.get("instruments"):
                parts.append(f"器材：{str(exp['instruments'])[:60]}")
            if exp.get("phenomena"):
                parts.append(f"现象：{str(exp['phenomena'])[:80]}")
            if exp.get("conclusion"):
                parts.append(f"结论：{str(exp['conclusion'])[:80]}")
            lines.append(f"- [{exp['id']}] {exp['name']}" + ("；" + "；".join(parts) if parts else ""))
    if ctx.get("figures"):
        if zh:
            lines.append("【相关图示（课程图谱 v2）】")
        else:
            lines.append("[Related figures (KG v2)]")
        for fig in ctx["figures"]:
            desc = str(fig.get("description") or "")[:90]
            lines.append(f"- [{fig['id']}] {fig['name']}" + (f"：{desc}" if desc else ""))
    if ctx.get("evidence"):
        if zh:
            lines.append("【教材/图谱证据（课程图谱 v2）】")
        else:
            lines.append("[Textbook/graph evidence (KG v2)]")
        try:
            from deeptutor.services.textbook_structure import resolve_reference

            resolved = [resolve_reference(item, home=home) for item in ctx["evidence"][:3]]
        except Exception:  # noqa: BLE001 — 教材结构缺失时退回原始 book_id
            resolved = [None for _ in ctx["evidence"][:3]]
        for item, ref in zip(ctx["evidence"][:3], resolved):
            if isinstance(ref, dict) and ref.get("label"):
                marker = str(ref["label"])
            else:
                book = item.get("book_id") or item.get("section_id") or ""
                page = item.get("page")
                marker = f"{book}" + (f" p{page}" if page is not None else "")
            quote = str(item.get("quote") or (ref or {}).get("quote") or "")[:80]
            lines.append(f"- {marker}" + (f"：{quote}" if quote else ""))
    elif node:
        try:
            from deeptutor.services.textbook_structure import locate_curriculum_topic

            located = locate_curriculum_topic(
                subject=str(node.get("subject") or ""),
                grade=str(node.get("grade") or ""),
                chapter=str(node.get("chapter") or ""),
                title=str(node.get("name") or ""),
                home=home,
            )
            if located and located.get("label"):
                if zh:
                    lines.append("【教材位置（课程图谱 v2）】")
                else:
                    lines.append("[Textbook location (KG v2)]")
                lines.append(f"- {located['label']}（目录章节定位，供查阅原书）")
        except Exception:  # noqa: BLE001
            pass
    if not lines:
        return ""
    if zh:
        lines.append("- 仅使用已审核的课程图谱关系；若与知识卡口径冲突，以知识卡为准。")
    else:
        lines.append("- Use only reviewed curriculum-graph relations; follow the card on conflict.")
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[:max_chars].rsplit("\n", 1)[0]
    return text


__all__ = [
    "enabled",
    "allow_unreviewed",
    "prerequisites_of",
    "successors_of",
    "related_context",
    "format_lesson_kg_context",
]
