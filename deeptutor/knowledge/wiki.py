"""Auto-Wiki summary pages for a knowledge base.

A KB is a pile of chunks; students need a readable page. This module turns
each raw document into a grounded summary: numbered source chunks in, a
strict JSON page out, citations validated against those chunk numbers, and
related K12 knowledge points linked by name.

Generation is on demand (the UI asks for one file at a time), stored beside
the KB under ``wiki/pages.json`` so a reindex does not destroy it.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from deeptutor.agents.llm_json import extract_json
from deeptutor.services.llm import complete as llm_complete
from deeptutor.services.parsing import get_parse_service

WIKI_VERSION = 1
CHUNK_CHARS = 3000
MAX_HISTORY = 5
MAX_GROUPS = 6
CANDIDATE_LIMIT = 15
TEXT_SUFFIXES = {".txt", ".text", ".md", ".markdown", ".csv", ".json", ".log", ".rst"}


def wiki_path(kb_dir: Path) -> Path:
    return kb_dir / "wiki" / "pages.json"


def load_pages(kb_dir: Path) -> dict[str, Any]:
    path = wiki_path(kb_dir)
    if not path.is_file():
        return {"version": WIKI_VERSION, "pages": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version": WIKI_VERSION, "pages": {}}
    if not isinstance(data, dict) or not isinstance(data.get("pages"), dict):
        return {"version": WIKI_VERSION, "pages": {}}
    return data


def save_pages(kb_dir: Path, data: dict[str, Any]) -> None:
    path = wiki_path(kb_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def next_version(page: dict[str, Any] | None) -> int:
    """Version number for the next generation of *page*.

    Consider the current page and archived snapshots so restoring an older
    version still yields a monotonically increasing sequence.
    """
    versions = [int(page.get("version") or 1)] if isinstance(page, dict) else []
    for item in (page or {}).get("history") or []:
        if isinstance(item, dict):
            versions.append(int(item.get("version") or 1))
    return max(versions or [0]) + 1


def prepare_version(
    page: dict[str, Any], previous: dict[str, Any] | None
) -> dict[str, Any]:
    """Attach version metadata and archive the previous page.

    Keeps at most ``MAX_HISTORY`` snapshots, including the source chunks so
    an old citation still shows its excerpt. Skips a duplicate archive when
    the previous page was itself just restored.
    """
    if not isinstance(previous, dict):
        page.setdefault("version", 1)
        page.setdefault("history", [])
        return page
    page["version"] = next_version(previous)
    history = [item for item in previous.get("history") or [] if isinstance(item, dict)]
    snapshot = {key: value for key, value in previous.items() if key != "history"}
    generated_at = snapshot.get("generated_at")
    duplicated = generated_at and any(
        item.get("generated_at") == generated_at for item in history
    )
    if not duplicated:
        history.append(snapshot)
    page["history"] = history[-MAX_HISTORY:]
    return page


def move_page(kb_dir: Path, source_rel: str, dest_rel: str) -> None:
    """Keep summary keys aligned with a raw file/folder move (display only)."""
    data = load_pages(kb_dir)
    pages = data.get("pages") or {}
    if not isinstance(pages, dict) or not pages:
        return
    changed = False
    if source_rel in pages:
        pages[dest_rel] = pages.pop(source_rel)
        changed = True
    prefix = f"{source_rel}/"
    for key in [item for item in pages if item.startswith(prefix)]:
        pages[f"{dest_rel}/{key[len(prefix):]}"] = pages.pop(key)
        changed = True
    if changed:
        data["version"] = WIKI_VERSION
        save_pages(kb_dir, data)


def remove_page(kb_dir: Path, rel_path: str) -> None:
    """Drop summaries for a deleted raw file, or for every file in a folder."""
    data = load_pages(kb_dir)
    pages = data.get("pages") or {}
    if not isinstance(pages, dict) or not pages:
        return
    changed = False
    if rel_path in pages:
        pages.pop(rel_path, None)
        changed = True
    prefix = f"{rel_path}/"
    for key in [item for item in pages if item.startswith(prefix)]:
        pages.pop(key, None)
        changed = True
    if changed:
        data["version"] = WIKI_VERSION
        save_pages(kb_dir, data)


def page_is_stale(page: dict[str, Any] | None, file_path: Path) -> bool:
    """Whether a source file changed after its summary was generated.

    New pages store the source's nanosecond mtime and byte size, so a normal
    rewrite is detected exactly. Older pages only carry ``generated_at``; they
    fall back to comparing file mtime with that timestamp.
    """
    if not isinstance(page, dict):
        return False
    try:
        stat = file_path.stat()
    except OSError:
        return False
    stored_mtime = page.get("source_mtime_ns")
    if isinstance(stored_mtime, int) and stored_mtime > 0:
        if stat.st_mtime_ns != stored_mtime:
            return True
        stored_size = page.get("source_size")
        return isinstance(stored_size, int) and stored_size != stat.st_size
    generated_at = page.get("generated_at")
    if isinstance(generated_at, str) and generated_at.strip():
        try:
            generated = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
        except ValueError:
            return False
        if generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        # generated_at is stored at second precision; allow that rounding.
        return stat.st_mtime > generated.timestamp() + 1.0
    return False


def page_source_snapshot(file_path: Path) -> dict[str, int]:
    """Cheap file identity stamped into a generated page for staleness checks."""
    try:
        stat = file_path.stat()
    except OSError:
        return {}
    return {"source_mtime_ns": stat.st_mtime_ns, "source_size": stat.st_size}


def list_wiki(kb_dir: Path, raw_dir: Path) -> dict[str, Any]:
    data = load_pages(kb_dir)
    pages: dict[str, Any] = data.get("pages") or {}
    try:
        from deeptutor.knowledge.material_types import load_material_types

        material_types = load_material_types(kb_dir).get("files") or {}
    except Exception:  # noqa: BLE001
        material_types = {}
    files = []
    for entry in sorted(raw_dir.rglob("*"), key=lambda p: str(p).lower()):
        if not entry.is_file():
            continue
        rel = entry.relative_to(raw_dir).as_posix()
        page = pages.get(rel)
        files.append(
            {
                "name": rel,
                "size": entry.stat().st_size if entry.exists() else 0,
                "status": "ready" if page else "missing",
                "title": (page or {}).get("title") or entry.stem,
                "generated_at": (page or {}).get("generated_at"),
                "type": (material_types.get(rel) or {}).get("type", ""),
                "stale": bool(page and page_is_stale(page, entry)),
            }
        )
    return {"version": data.get("version", WIKI_VERSION), "files": files, "pages": pages}


def _chunk_text(text: str) -> list[str]:
    clean = (text or "").replace("\r\n", "\n").strip()
    if not clean:
        return []
    chunks = [clean[i : i + CHUNK_CHARS] for i in range(0, len(clean), CHUNK_CHARS)]
    return chunks[: MAX_GROUPS * 4]


def _load_points() -> list[dict[str, Any]]:
    """K12 knowledge points used for related-knowledge linking.

    ``knowledge/index.json`` names the field ``title`` while the graph nodes
    (what the map page renders) use ``name``. Normalise on load so one model
    of a point feeds both the prompt and the deep link.
    """
    roots: list[Path] = []
    try:
        from deeptutor.runtime.home import get_runtime_home

        roots.append(get_runtime_home())
    except Exception:  # noqa: BLE001
        pass
    roots.append(Path.cwd())
    for root in roots:
        graph_path = root / "knowledge" / "kgraph" / "nodes.json"
        if graph_path.is_file():
            points = _normalize_points(_read_points_json(graph_path, "nodes"))
            if points:
                return points
    for root in roots:
        index_path = root / "knowledge" / "index.json"
        if not index_path.is_file():
            continue
        points = _normalize_points(_read_points_json(index_path, "points"))
        if points:
            return points
    return []


def _read_points_json(path: Path, key: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get(key) if isinstance(data, dict) else data
    return [row for row in rows or [] if isinstance(row, dict)]


def _normalize_points(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    points = []
    for row in rows:
        name = str(row.get("name") or row.get("title") or "").strip()
        if not name or not row.get("id"):
            continue
        point = dict(row)
        point["name"] = name
        points.append(point)
    return points



def _bigrams(text: str) -> set[str]:
    clean = "".join(ch for ch in text if not ch.isspace())
    return {clean[i : i + 2] for i in range(max(0, len(clean) - 1))}


def _related_candidates(text: str, points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank K12 points by exact-name hits plus character-bigram overlap.

    Exact names alone miss paraphrases (资料写“三角形内角和”，卡片叫
    “三角形内角和定理”），bigram overlap keeps候选 available without
    pulling in an embedding model.
    """
    text_grams = _bigrams(text)
    scored: list[tuple[float, dict[str, Any]]] = []
    for point in points:
        name = str(point.get("name") or "").strip()
        if len(name) < 2:
            continue
        hits = text.count(name)
        name_grams = _bigrams(name)
        overlap = (
            len(name_grams & text_grams) / len(name_grams)
            if name_grams and text_grams
            else 0.0
        )
        score = hits * 10 + overlap * 6 + len(name) * 0.05
        if hits or overlap >= 0.45:
            scored.append((score, point))
    scored.sort(key=lambda item: item[0], reverse=True)
    seen: set[str] = set()
    picked: list[dict[str, Any]] = []
    for _, point in scored:
        name = str(point.get("name"))
        if name in seen:
            continue
        seen.add(name)
        picked.append(point)
        if len(picked) >= CANDIDATE_LIMIT:
            break
    return picked


def _citation_block(chunks: list[str], start: int) -> str:
    return "\n\n".join(
        f"[{start + index}] {chunk}" for index, chunk in enumerate(chunks)
    )


def _schema_prompt(
    title: str,
    chunks: list[str],
    candidates: list[dict[str, Any]],
    language: str,
    partial_notes: str = "",
) -> str:
    langs = {"zh": "中文", "en": "English"}
    target = langs.get(language, "中文")
    candidate_names = "\n".join(f"- {p.get('name')}" for p in candidates) or "（无）"
    notes = (
        f"\n下面是分组的阅读笔记（已带引用编号），请合并成一页：\n{partial_notes}\n"
        if partial_notes
        else ""
    )
    return f"""你在为一位 K12 学生整理资料摘要。资料文件名：{title}

请只根据下面的原文片段写一页学生能读懂的知识摘要，输出**一个 JSON 对象**，语言：{target}。

硬性要求：
1. 每个 section 的 body 里的结论必须能在原文里找到；citations 填这段结论依据的片段编号（如 [1,3]）。
2. 不要编造原文没有的事实、数字或结论。
3. 只输出 JSON，不要 Markdown 代码围栏或解释。
4. related_knowledge 只能从候选知识点名里选，最多 5 个；没有合适的就返回空数组。
5. 字符串内部不要使用英文双引号 "，需要引用时请用中文引号「」。所有字符串保持单行，不要插入真实换行。

JSON 结构：
{{"title": "标题", "summary": "2-3 句话概括", "sections": [{{"heading": "小标题", "body": "正文（可含列表）", "citations": [1]}}], "key_points": ["要点1", "要点2"], "related_knowledge": ["候选知识点名"]}}

候选知识点：
{candidate_names}
{notes}
原文片段：
{_citation_block(chunks, 1)}
"""


async def _partial_notes(
    title: str, chunks: list[str], offset: int, language: str
) -> str:
    prompt = f"""请阅读下面这段资料（{title}），用{ '中文' if language != 'en' else 'English' }写 5-8 条要点笔记。
每条都要保留引用编号，如「[2] ...」。只输出笔记，不要总结整篇。
{_citation_block(chunks, offset + 1)}
"""
    try:
        return await llm_complete(prompt, max_tokens=1200)
    except Exception:  # noqa: BLE001 — 部分失败仍可用原文合并
        return ""


def _normalize_page(
    raw: dict[str, Any], title: str, chunks: list[str], points: list[dict[str, Any]]
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    sections = []
    for item in raw.get("sections") or []:
        if not isinstance(item, dict):
            continue
        heading = str(item.get("heading") or "").strip()
        body = str(item.get("body") or "").strip()
        if not body:
            continue
        citations = []
        for value in item.get("citations") or []:
            try:
                number = int(value)
            except (TypeError, ValueError):
                continue
            if 1 <= number <= len(chunks):
                citations.append(number)
        sections.append(
            {"heading": heading, "body": body, "citations": sorted(set(citations))}
        )
    summary = str(raw.get("summary") or "").strip()
    if not sections and not summary:
        return None
    points_by_name = {str(p.get("name")).strip(): p for p in points}
    related = []
    for name in raw.get("related_knowledge") or []:
        point = points_by_name.get(str(name).strip())
        if point and point.get("id"):
            related.append(
                {
                    "id": str(point.get("id")),
                    "name": str(point.get("name")),
                    "subject": str(point.get("subject") or ""),
                    "grade": str(point.get("grade") or ""),
                }
            )
    return {
        "title": str(raw.get("title") or "").strip() or title,
        "summary": summary,
        "sections": sections,
        "key_points": [str(x).strip() for x in (raw.get("key_points") or []) if str(x).strip()][:8],
        "related_knowledge": related[:5],
        "chunks": [
            {"index": index + 1, "text": chunk[:1200]}
            for index, chunk in enumerate(chunks)
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _read_text_file(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except (UnicodeDecodeError, OSError):
            continue
    return ""


async def _extract_text(file_path: Path) -> str:
    """Plain text reads directly; Office/PDF use the parser with a local fallback.

    摘要生成不应因为用户把解析引擎配成 Tika 而整体失败；Tika 不可用时
    依次回退 markitdown / liteparse。
    """
    if file_path.suffix.lower() in TEXT_SUFFIXES:
        return _read_text_file(file_path)
    service = get_parse_service()
    for engine in (None, "markitdown", "liteparse"):
        try:
            parsed = await asyncio.to_thread(
                service.parse, file_path, **({"engine": engine} if engine else {})
            )
        except Exception:  # noqa: BLE001 — 换下一个本地引擎
            continue
        markdown = (getattr(parsed, "markdown", "") or "").strip()
        if markdown:
            return markdown
    raise RuntimeError("没有解析出文本内容（可能是图片、扫描件或解析引擎不可用）")


def _split_sentences(text: str) -> list[str]:
    clean = (text or "").replace("\r\n", "\n").strip()
    parts: list[str] = []
    for line in clean.split("\n"):
        line = line.strip()
        if not line:
            continue
        buf = ""
        for ch in line:
            buf += ch
            if ch in "。！？；!?;":
                if buf.strip():
                    parts.append(buf.strip())
                buf = ""
        if buf.strip():
            parts.append(buf.strip())
    return parts


def _fallback_page(
    title: str, chunks: list[str], points: list[dict[str, Any]]
) -> dict[str, Any]:
    """Deterministic page when the model returns unusable JSON.

    A summary is a reading aid, not a correctness claim: take the source
    sentences verbatim, group them into short sections, and cite the chunk
    each section came from. Better a plain excerpt than a hard failure.
    """
    sections: list[dict[str, Any]] = []
    summary_sentences: list[str] = []
    key_points: list[str] = []
    for index, chunk in enumerate(chunks, start=1):
        sentences = _split_sentences(chunk)
        if not sentences:
            continue
        summary_sentences.extend(sentences[:2])
        key_points.extend(sentences[:2])
        for start in range(0, len(sentences), 4):
            body = "".join(sentences[start : start + 4])
            sections.append({"heading": "", "body": body, "citations": [index]})
    summary = "".join(summary_sentences[:3]).strip()
    if not summary and sections:
        summary = sections[0]["body"][:160]
    related = [
        {
            "id": str(point.get("id")),
            "name": str(point.get("name")),
            "subject": str(point.get("subject") or ""),
            "grade": str(point.get("grade") or ""),
        }
        for point in points[:5]
    ]
    return {
        "title": title,
        "summary": summary,
        "sections": sections[:MAX_GROUPS],
        "key_points": key_points[:5],
        "related_knowledge": related,
        "chunks": [
            {"index": index + 1, "text": chunk[:1200]}
            for index, chunk in enumerate(chunks)
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


async def generate_page(
    file_path: Path,
    *,
    title: str,
    language: str = "zh",
    stage: str = "",
) -> dict[str, Any]:
    """Parse one raw file and generate a grounded summary page."""
    text = await _extract_text(file_path)
    text = text.strip()
    if not text:
        raise RuntimeError("没有解析出文本内容（可能是图片或扫描件）")
    chunks = _chunk_text(text)
    if not chunks:
        raise RuntimeError("资料内容为空")
    points = _load_points()
    if stage:
        scoped = [p for p in points if str(p.get("stage") or "") == stage]
        if scoped:
            points = scoped
    candidates = _related_candidates(text, points)

    notes = ""
    if len(chunks) > 3:
        parts = []
        for index in range(0, len(chunks), 3):
            part = chunks[index : index + 3]
            note = await _partial_notes(title, part, index, language)
            if note:
                parts.append(note)
        notes = "\n\n".join(parts)
    prompt = _schema_prompt(title, chunks, candidates, language, notes)
    page: dict[str, Any] | None = None
    for attempt in range(2):
        raw = await llm_complete(
            prompt if attempt == 0 else f"{prompt}\n\n上一次输出不是合法 JSON。请重新输出一个完整、合法的 JSON 对象。",
            max_tokens=3000,
            response_format={"type": "json_object"},
        )
        try:
            page = _normalize_page(extract_json(raw), title, chunks, points)
        except Exception:  # noqa: BLE001 — 解析失败时重试或走确定性兜底
            page = None
        if page is not None:
            break
    if page is None:
        page = _fallback_page(title, chunks, candidates)
    page["stage"] = stage
    page.update(page_source_snapshot(file_path))
    return page
