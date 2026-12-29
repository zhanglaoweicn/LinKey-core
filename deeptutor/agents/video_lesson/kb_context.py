"""Optional, bounded knowledge-base context for question-specific video lessons.

Pre-generated knowledge micro-lessons stay KB-independent (their source is the
reviewed knowledge card). When a student asks for a question video and the turn
carries one or more selected KBs, this module retrieves a small number of
passages, builds a citation list, and returns a prompt block. Everything is
fail-open: missing index, provider errors, or empty hits simply produce no
extra context, never a failed lesson.

Card precedence is enforced in the prompt text: the reviewed card is the
teaching authority; KB passages are supplementary and conflicts resolve toward
the card and the question statement.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MAX_KBS = 2
TOP_K = 4
MAX_SNIPPET_CHARS = 650
MAX_BLOCK_CHARS = 1900
RETRIEVE_TIMEOUT_S = 3.0


def enabled(context: Any) -> bool:
    """Question-video KB retrieval is opt-in via absence of a false flag."""
    if str(getattr(context, "active_capability", "") or "") == "":
        return False
    overrides = getattr(context, "config_overrides", None) or {}
    if str(overrides.get("lesson_mode") or "").lower() == "knowledge_micro_lesson":
        return False
    if overrides.get("video_lesson_kb") is False:
        return False
    return bool([str(x).strip() for x in (getattr(context, "knowledge_bases", None) or []) if str(x).strip()])


def kb_names(context: Any) -> list[str]:
    return list(dict.fromkeys(
        str(x).strip()
        for x in (getattr(context, "knowledge_bases", None) or [])
        if str(x).strip()
    ))[:MAX_KBS]


def kb_fingerprint(names: list[str]) -> str:
    """Cheap content/index fingerprint used in the video cache key.

    Changes whenever raw material files or an active docstore/version metadata
    change, so a regenerated/updated textbook cannot keep serving an old video.
    Reads stat data only (no embeddings, no model calls).
    """
    h = hashlib.sha256()
    from deeptutor.services.student_kb import teaching
    if teaching.get():
        profile, subject = teaching.get()
        h.update(json.dumps([profile.get("grade_band"), profile.get("textbook_edition"), subject]).encode())
    try:
        from deeptutor.services.path_service import get_path_service

        root = Path(get_path_service().get_knowledge_bases_root())
    except Exception:  # noqa: BLE001
        root = Path.cwd() / "data" / "knowledge_bases"
    for name in names:
        h.update(f"kb:{name}\n".encode("utf-8", "replace"))
        kb_dir = root / name
        if not kb_dir.is_dir():
            h.update(b"missing\n")
            continue
        try:
            files = []
            for p in kb_dir.rglob("*"):
                if not p.is_file():
                    continue
                rel = p.relative_to(kb_dir).as_posix()
                # Raw sources and index/version metadata affect retrieval; skip
                # transient caches and huge media previews.
                if rel.startswith("raw/") or p.name in {"docstore.json", "meta.json", "kb_config.json", "metadata.json", "materials.json", "source_pages.json"}:
                    files.append((rel, p))
            for rel, p in sorted(files, key=lambda item: item[0]):
                try:
                    st = p.stat()
                    h.update(f"{rel}|{st.st_size}|{st.st_mtime_ns}|{st.st_ctime_ns}\n".encode("utf-8", "replace"))
                except OSError:
                    continue
        except OSError:
            h.update(b"unreadable\n")
    return h.hexdigest()[:16]


def _source_row_text(row: dict[str, Any]) -> tuple[str, str, str]:
    title = str(
        row.get("title") or row.get("source") or row.get("filename")
        or row.get("file_name") or row.get("document") or ""
    ).strip()
    locator = str(
        row.get("locator") or row.get("page") or row.get("page_number")
        or row.get("section") or row.get("url") or row.get("source_url") or ""
    ).strip()
    snippet = str(
        row.get("snippet") or row.get("content") or row.get("text")
        or row.get("preview") or row.get("excerpt") or ""
    ).strip()
    return title, locator, snippet


async def retrieve_kb_context(
    question: str,
    names: list[str],
) -> dict[str, Any]:
    """Retrieve bounded passages and build prompt block + citation records."""
    if not names or not str(question or "").strip():
        return {"block": "", "citations": [], "kb_names": []}
    citations: list[dict[str, str]] = []
    seen: set[str] = set()
    try:
        from deeptutor.tools.rag_tool import rag_search
    except Exception:  # noqa: BLE001
        return {"block": "", "citations": [], "kb_names": []}

    for kb_name in names:
        try:
            result = await asyncio.wait_for(
                rag_search(
                    str(question)[:1200],
                    kb_name,
                    top_k=TOP_K,
                    rewrite=False,
                ),
                timeout=RETRIEVE_TIMEOUT_S,
            )
        except Exception as exc:  # noqa: BLE001 — KB is supplementary
            logger.info("video lesson KB retrieval skipped (%s): %s", kb_name, str(exc)[:160])
            continue
        if not isinstance(result, dict):
            continue
        if result.get("error_type") or result.get("needs_reindex"):
            continue
        rows: list[Any] = []
        for field in ("sources", "citations", "search_results", "documents"):
            value = result.get(field)
            if isinstance(value, list) and value:
                rows = value
                break
        for row in rows:
            if not isinstance(row, dict):
                continue
            title, locator, snippet = _source_row_text(row)
            snippet = re.sub(r"\s+", " ", snippet).strip()
            if not snippet:
                continue
            snippet = snippet[:MAX_SNIPPET_CHARS]
            dedupe = f"{title}|{locator}|{snippet[:160]}"
            if dedupe in seen:
                continue
            seen.add(dedupe)
            sid = f"M{len(citations) + 1}"
            citations.append({
                "source_id": sid,
                "kb_name": kb_name,
                "title": title or kb_name,
                "locator": locator[:200],
                "snippet": snippet,
                **({"kind": row["material_type"]} if row.get("material_type") else {}),
                **{k: str(row[k]) for k in ("document_key", "source_digest", "chunk_id") if row.get(k)},
            })
            if len(citations) >= 6:
                break
        if len(citations) >= 6:
            break
    if not citations:
        return {"block": "", "citations": [], "kb_names": []}

    lines = [
        "【教材库参考资料（可选补充；与知识卡/题目条件冲突时，以知识卡和题目为准）】",
        "以下片段来自当前学习档案的教材库，只用于补充讲法或背景；不要用资料替代题目已知条件，也不要把无关段落塞进课件：",
    ]
    instruction = (
        "- 引用要求：若使用某段资料，在总结或对应画面中保留来源标记如 [M1]；"
        "知识卡口径与本资料冲突时服从知识卡；不得编造资料中未出现的数字或结论。"
    )
    included = []
    for c in citations:
        head = f"[{c['source_id']}] {c['title'][:160]}"
        if c.get("locator"):
            head += f"（{c['locator']}）"
        line = f"{head}：{c['snippet']}"
        if len("\n".join([*lines, line, instruction])) > MAX_BLOCK_CHARS:
            break
        lines.append(line)
        included.append(c)
    block = "\n".join([*lines, instruction]) if included else ""
    citations = included
    from deeptutor.services.student_kb import metric
    metric("video_context", count=len(citations))
    return {"block": block, "citations": citations,
            "kb_names": list(dict.fromkeys(c["kb_name"] for c in citations))}
