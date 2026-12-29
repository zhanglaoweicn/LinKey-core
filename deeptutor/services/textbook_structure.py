"""教材结构证据解析（本地、只读、失败开放）。

读取同步快照里的 ``knowledge/textbook/structure.json``，把图谱节点/边上的
``book_id / section_id / pages`` 证据引用解析成学生可读的教材出处：
《书名》· 章节 · 小节 · 页码。旧快照里部分教材的章节标题退化为书名时，
自动隐藏重复标题，只保留书名与页码，不展示错误章节。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

_CACHE: dict[str, Any] = {"key": None, "data": None}


def _norm(text: Any) -> str:
    return "".join(str(text or "").split())


def _clean_title(title: Any, book_title: Any) -> str:
    value = str(title or "").strip()
    if not value:
        return ""
    if _norm(value) == _norm(book_title):
        return ""
    return value


def _structure_path(home: str | os.PathLike | None = None) -> Path | None:
    try:
        from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir

        root = _resolve_knowledge_subdir("textbook", home)
        if not isinstance(root, Path):
            return None
        path = root / "structure.json"
        return path if path.is_file() else None
    except Exception:  # noqa: BLE001 — 教材结构缺失不能影响讲题/诊断
        return None


def _page_list(raw: Any) -> list[int]:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return [int(raw)]
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.replace("–", "-").split("-") if p.strip()]
        out: list[int] = []
        for part in parts:
            try:
                out.append(int(part))
            except ValueError:
                continue
        return out
    if isinstance(raw, (list, tuple)):
        out = []
        for item in raw:
            if isinstance(item, (int, float)) and not isinstance(item, bool):
                out.append(int(item))
        return out
    return []


def _empty_index() -> dict[str, Any]:
    return {"books": {}, "sections": {}, "chapters": [], "by_subject": {}}


def load_structure(home: str | os.PathLike | None = None) -> dict[str, Any]:
    """加载并索引教材结构；缓存按文件 mtime 失效，失败返回空索引。"""
    path = _structure_path(home)
    if path is None:
        return _empty_index()
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return _empty_index()
    if _CACHE["key"] == key and isinstance(_CACHE["data"], dict):
        return _CACHE["data"]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _empty_index()
    books_raw = raw.get("books") if isinstance(raw, dict) else None
    if isinstance(books_raw, dict):
        rows = list(books_raw.values())
    elif isinstance(books_raw, list):
        rows = books_raw
    else:
        rows = []
    index = _empty_index()
    for book in rows:
        if not isinstance(book, dict):
            continue
        bid = str(book.get("book_id") or "").strip()
        if not bid:
            continue
        btitle = str(book.get("title") or "").strip()
        meta = {
            "book_id": bid,
            "book_title": btitle,
            "subject": str(book.get("subject") or "").strip(),
            "stage": str(book.get("stage") or "").strip(),
            "grade": str(book.get("grade") or "").strip(),
            "edition": str(book.get("edition") or "").strip(),
            "publisher": str(book.get("publisher") or "").strip(),
        }
        index["books"][bid] = meta
        if meta["subject"]:
            index["by_subject"].setdefault(meta["subject"], []).append(meta)
        chapters = book.get("chapters") if isinstance(book.get("chapters"), list) else []
        for chapter in chapters:
            if not isinstance(chapter, dict):
                continue
            chapter_title = _clean_title(chapter.get("title"), btitle)
            sections = chapter.get("sections") if isinstance(chapter.get("sections"), list) else []
            chapter_section_ids: list[str] = []
            for section in sections:
                if not isinstance(section, dict):
                    continue
                sid = str(section.get("section_id") or "").strip()
                if not sid:
                    continue
                pages = _page_list(section.get("pages"))
                index["sections"][sid] = {
                    **meta,
                    "section_id": sid,
                    "chapter_id": str(chapter.get("chapter_id") or "").strip(),
                    "chapter_title": chapter_title,
                    "section_title": _clean_title(section.get("title"), btitle),
                    "pages": pages,
                    "md_path": str(section.get("md_path") or ""),
                }
                chapter_section_ids.append(sid)
            if chapter_section_ids:
                index["chapters"].append({
                    **meta,
                    "chapter_id": str(chapter.get("chapter_id") or "").strip(),
                    "chapter_title": chapter_title,
                    "section_ids": chapter_section_ids,
                })
    _CACHE.update(key=key, data=index)
    return index


def _format_pages(page: Any, pages: list[int]) -> str:
    if isinstance(page, (int, float)) and not isinstance(page, bool):
        return f"p.{int(page)}"
    nums = _page_list(pages)
    if not nums:
        return ""
    if len(nums) == 1:
        return f"p.{nums[0]}"
    if len(nums) == 2:
        return f"pp.{nums[0]}-{nums[1]}"
    return "pp." + ",".join(str(n) for n in nums[:4])


def resolve_reference(ref: Any, home: str | os.PathLike | None = None) -> dict[str, Any] | None:
    """把一条图谱证据引用解析成结构化教材出处 + 可读标签。"""
    if not isinstance(ref, dict):
        return None
    index = load_structure(home)
    book_id = str(ref.get("book_id") or ref.get("book") or "").strip()
    section_id = str(ref.get("section_id") or "").strip()
    sec = index["sections"].get(section_id) if section_id else None
    if sec is None and book_id:
        # 上游偶尔只给 book_id + page + quote：检索同书同页小节。
        page_hint = _page_list(ref.get("page") if ref.get("page") is not None else ref.get("pages"))
        if page_hint:
            p = page_hint[0]
            for candidate in index["sections"].values():
                if candidate.get("book_id") == book_id and p in (candidate.get("pages") or []):
                    sec = candidate
                    break
    book = index["books"].get(book_id) or (sec or {})
    if not book and sec:
        book = sec
    if not book and not sec:
        return None
    btitle = str(book.get("book_title") or (sec or {}).get("book_title") or "").strip()
    chapter_title = str((sec or {}).get("chapter_title") or ref.get("chapter_title") or "").strip()
    section_title = str((sec or {}).get("section_title") or ref.get("section_title") or "").strip()
    chapter_title = _clean_title(chapter_title, btitle)
    section_title = _clean_title(section_title, btitle)
    if section_title and chapter_title and _norm(section_title) == _norm(chapter_title):
        section_title = ""
    raw_pages = ref.get("pages") if ref.get("pages") is not None else (sec or {}).get("pages")
    page = ref.get("page")
    page_label = _format_pages(page, _page_list(raw_pages) or _page_list((sec or {}).get("pages")))
    label_parts = [f"《{btitle}》" if btitle else ""]
    if chapter_title:
        label_parts.append(chapter_title)
    if section_title:
        label_parts.append(section_title)
    if page_label:
        label_parts.append(page_label)
    label = " · ".join(p for p in label_parts if p) or section_id or book_id
    out = {
        "book_id": book_id or str((sec or {}).get("book_id") or ""),
        "book_title": btitle,
        "subject": str(book.get("subject") or (sec or {}).get("subject") or ""),
        "grade": str(book.get("grade") or (sec or {}).get("grade") or ""),
        "edition": str(book.get("edition") or ""),
        "publisher": str(book.get("publisher") or ""),
        "chapter_title": chapter_title,
        "section_id": section_id or str((sec or {}).get("section_id") or ""),
        "section_title": section_title,
        "pages": _page_list(raw_pages) or _page_list((sec or {}).get("pages")),
        "page": int(page) if isinstance(page, (int, float)) and not isinstance(page, bool) else (
            (_page_list(raw_pages)[0] if len(_page_list(raw_pages)) == 1 else None)
        ),
        "md_path": str((sec or {}).get("md_path") or ""),
        "label": label,
    }
    quote = str(ref.get("quote") or ref.get("text") or "").strip()
    if quote:
        out["quote"] = quote
    return out


def citation_label(ref_or_resolved: Any, home: str | os.PathLike | None = None) -> str:
    if isinstance(ref_or_resolved, dict) and ref_or_resolved.get("label"):
        return str(ref_or_resolved["label"])
    resolved = resolve_reference(ref_or_resolved, home=home)
    if resolved:
        return str(resolved.get("label") or "")
    if isinstance(ref_or_resolved, dict):
        return str(
            ref_or_resolved.get("book_id")
            or ref_or_resolved.get("section_id")
            or ref_or_resolved.get("section_title")
            or ""
        )
    return ""


def _norm_cn(value: Any) -> str:
    text = "".join(str(value or "").split()).lower()
    for raw, plain in (("：", ""), (":", ""), ("（", "("), ("）", ")"), ("第", ""), ("章", ""), ("节", "")):
        text = text.replace(raw, plain)
    return text


def locate_curriculum_topic(
    *,
    subject: str = "",
    grade: str = "",
    chapter: str = "",
    title: str = "",
    home: str | os.PathLike | None = None,
) -> dict[str, Any] | None:
    """按学科/年级/章节把知识点定位到教材目录里的章节/小节（不是逐字引文）。"""
    index = load_structure(home)
    subject = str(subject or "").strip().lower()
    grade_n = _norm_cn(grade)
    chapter_n = _norm_cn(chapter)
    title_n = _norm_cn(title)
    if not index["chapters"]:
        return None
    candidates: list[tuple[float, dict[str, Any]]] = []
    for row in index["chapters"]:
        if subject and str(row.get("subject") or "").lower() != subject:
            continue
        if grade_n and _norm_cn(row.get("grade")) != grade_n:
            continue
        ctitle = str(row.get("chapter_title") or "")
        ctitle_n = _norm_cn(ctitle)
        if not ctitle_n:
            continue  # 退化的章节标题不参与匹配
        score = 0.0
        if chapter_n:
            if chapter_n == ctitle_n:
                score = 100.0
            elif chapter_n in ctitle_n or ctitle_n in chapter_n:
                score = 80.0 - abs(len(chapter_n) - len(ctitle_n)) * 0.5
        if title_n and (title_n in ctitle_n or ctitle_n in title_n):
            score = max(score, 70.0)
        if score > 0:
            candidates.append((score, row))
    if not candidates:
        return None
    candidates.sort(key=lambda pair: (-pair[0], len(str(pair[1].get("chapter_title") or ""))))
    best = candidates[0][1]
    sections = [index["sections"].get(sid) for sid in best.get("section_ids") or []]
    sections = [s for s in sections if isinstance(s, dict)]
    picked = sections[0] if sections else None
    if picked is not None and title_n:
        # 优先挑标题最接近知识点的小节；没有任何匹配时仍给章节首节作为查阅入口。
        scored_sections: list[tuple[int, dict[str, Any]]] = []
        title_bigrams = {title_n[i:i + 2] for i in range(max(0, len(title_n) - 1))}
        for sec in sections:
            sn = _norm_cn(sec.get("section_title"))
            overlap = sum(1 for bg in title_bigrams if bg and bg in sn)
            scored_sections.append((overlap, sec))
        scored_sections.sort(key=lambda pair: -pair[0])
        if scored_sections and scored_sections[0][0] > 0:
            picked = scored_sections[0][1]
    base = picked or best
    btitle = str(base.get("book_title") or "")
    chapter_title = str(base.get("chapter_title") or "")
    section_title = str(base.get("section_title") or "")
    pages = base.get("pages") if isinstance(base.get("pages"), list) else []
    parts = [f"《{btitle}》" if btitle else "", chapter_title]
    if section_title and _norm(section_title) != _norm(chapter_title):
        parts.append(section_title)
    page_label = _format_pages(None, pages or [])
    if page_label:
        parts.append(page_label)
    label = " · ".join(p for p in parts if p) or chapter_title
    return {
        "kind": "curriculum_location",
        "book_id": str(base.get("book_id") or ""),
        "book_title": btitle,
        "subject": str(base.get("subject") or ""),
        "grade": str(base.get("grade") or ""),
        "edition": str(base.get("edition") or ""),
        "publisher": str(base.get("publisher") or ""),
        "chapter_title": chapter_title,
        "section_id": str(base.get("section_id") or ""),
        "section_title": section_title,
        "pages": pages,
        "page": None,
        "label": label,
        "match_method": "chapter_title",
        "note": "按教材目录章节定位，供查阅原书；不是逐字引文。",
    }


def resolve_references(
    refs: Any,
    *,
    home: str | os.PathLike | None = None,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """批量解析并去重（按 label + quote）。"""
    if not isinstance(refs, (list, tuple)):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ref in refs:
        item = resolve_reference(ref, home=home)
        if not item:
            continue
        key = json.dumps(
            [item.get("label"), item.get("quote")], ensure_ascii=False, sort_keys=True
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
        if len(out) >= max(1, limit):
            break
    return out


__all__ = [
    "load_structure",
    "resolve_reference",
    "resolve_references",
    "locate_curriculum_topic",
    "citation_label",
]
