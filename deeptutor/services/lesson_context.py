"""Lesson context: where a micro-lesson sits in the curriculum + its practice.

Used by the player page (chapter outline, next/prev lesson, related KPs,
related question lessons / mistakes) and the knowledge-point page. Read-only
and deterministic; cloud lesson availability is passed in by the router via
``lesson_map`` so this module stays sync and testable.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from deeptutor.services import lesson_progress
from deeptutor.services.knowledge_cards.store import (
    _resolve_knowledge_subdir,
    builtin_lesson_file,
    get_card,
    list_cards,
    load_manifest,
)


def _load_points(home: str | os.PathLike | None = None) -> list[dict[str, Any]]:
    root = _resolve_knowledge_subdir("k12", home)
    path = (root / "index.json") if root is not None else None
    if path is not None and path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            points = data.get("points") if isinstance(data, dict) else None
            if isinstance(points, list) and points:
                return [p for p in points if isinstance(p, dict)]
        except (OSError, ValueError):
            pass
    return [
        {
            "id": c.get("id"),
            "subject": c.get("subject"),
            "grade": c.get("grade"),
            "chapter": c.get("chapter"),
            "title": c.get("title"),
            "prerequisites": c.get("prerequisites") or [],
        }
        for c in list_cards(home)
    ]


def local_lesson_map(home: str | os.PathLike | None = None) -> dict[str, dict[str, Any]]:
    """card_id -> local built-in lesson availability."""
    out: dict[str, dict[str, Any]] = {}
    for cid, entry in (load_manifest(home).get("lessons") or {}).items():
        if builtin_lesson_file(str(cid), home) is None:
            continue
        out[str(cid)] = {
            "lesson_id": f"{cid}:standard",
            "turn_id": f"builtin_{cid}",
            "duration_s": int(entry.get("duration_s") or 0),
            "source": "local",
        }
    return out


def _lesson_ref(
    card_id: str, lesson_map: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    lesson = lesson_map.get(card_id)
    if not isinstance(lesson, dict):
        return {"has_lesson": False, "turn_id": "", "duration_s": 0, "source": ""}
    return {
        "has_lesson": True,
        "turn_id": str(lesson.get("turn_id") or ""),
        "duration_s": int(lesson.get("duration_s") or 0),
        "source": str(lesson.get("source") or ""),
    }


def _related_ids(
    card_id: str,
    card: dict[str, Any],
    point: dict[str, Any],
    points: list[dict[str, Any]],
    home: str | os.PathLike | None = None,
) -> tuple[list[str], list[str]]:
    """Prerequisite and successor ids from kgraph edges + index prerequisites."""
    prereqs: list[str] = []
    succs: list[str] = []

    def _add(bucket: list[str], raw: Any) -> None:
        value = str(raw or "").strip()
        if value and value != card_id and value not in bucket:
            bucket.append(value)

    # kgraph edges (knowledge/kgraph) — same source the knowledge map uses.
    root = _resolve_knowledge_subdir("kgraph", home)
    if root is not None:
        try:
            edges = json.loads((root / "edges.json").read_text(encoding="utf-8"))
            if isinstance(edges, list):
                for edge in edges:
                    if not isinstance(edge, dict):
                        continue
                    topic = str(edge.get("topicId") or "").strip()
                    pre = str(edge.get("prerequisiteId") or "").strip()
                    if topic == card_id:
                        _add(prereqs, pre)
                    if pre == card_id:
                        _add(succs, topic)
        except (OSError, ValueError):
            pass

    for raw in (card.get("prerequisites"), point.get("prerequisites")):
        if isinstance(raw, list):
            for item in raw:
                _add(
                    prereqs,
                    item.get("id") if isinstance(item, dict) else item,
                )
    for item in points:
        if str(item.get("id") or "") == card_id:
            continue
        raw = item.get("prerequisites")
        if isinstance(raw, list):
            for req in raw:
                req_id = str(
                    req.get("id") if isinstance(req, dict) else req
                ).strip()
                if req_id == card_id:
                    _add(succs, item.get("id"))
    return prereqs[:6], succs[:6]


def _question_lessons_for_card(
    card_id: str, *, home: str | os.PathLike | None = None, limit: int = 20
) -> list[dict[str, Any]]:
    """Per-question video lessons in this child's workspace aligned to the card."""
    from deeptutor.runtime.home import get_runtime_home

    base = (
        get_runtime_home(home)
        / "data"
        / "user"
        / "workspace"
        / "chat"
        / "video_lesson"
    )
    if not base.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for turn_dir in base.iterdir():
        if not turn_dir.is_dir():
            continue
        lesson = turn_dir / "artifacts" / "lesson.html"
        meta_path = turn_dir / "artifacts" / "meta.json"
        if not lesson.is_file() or not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict):
            continue
        if str(meta.get("card_id") or "").strip() != card_id:
            continue
        question = str(meta.get("question") or "").strip()
        # Knowledge-micro-lesson pipeline prompts are not per-question lessons.
        if question.startswith("请把下面这个") and "知识点做成一节" in question[:40]:
            continue
        try:
            mtime = int(lesson.stat().st_mtime)
        except OSError:
            mtime = 0
        out.append(
            {
                "turn_id": turn_dir.name,
                "title": str(meta.get("title") or "题目讲解")[:80],
                "question": question[:200],
                "duration_s": int(meta.get("duration_s") or 0),
                "question_type": str(meta.get("question_type") or ""),
                "subject": str(meta.get("subject") or ""),
                "created_at": mtime,
            }
        )
    out.sort(key=lambda item: -int(item["created_at"]))
    return out[:limit]


def _related_mistakes(
    card_id: str,
    child_id: str,
    *,
    home: str | os.PathLike | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    try:
        from deeptutor.services.mistakes.store import MistakeStore

        items = MistakeStore(home=home).list(child_id=child_id)
    except Exception:  # noqa: BLE001 — context is additive; never block playback
        return []
    out: list[dict[str, Any]] = []
    for mistake in items:
        if str(getattr(mistake, "card_id", "") or "").strip() != card_id:
            continue
        out.append(
            {
                "id": mistake.id,
                "question_text": str(mistake.question_text or "")[:180],
                "status": str(mistake.status or ""),
                "error_tags": list(mistake.error_tags or [])[:3],
                "created_at": float(mistake.created_at or 0),
            }
        )
    out.sort(key=lambda item: -item["created_at"])
    return out[:limit]


def build_lesson_context(
    card_id: str,
    *,
    turn_id: str = "",
    child_id: str = "default",
    lesson_map: dict[str, dict[str, Any]] | None = None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    cid = str(card_id or "").strip()[:80]
    card = get_card(cid, home=home)
    if not card:
        return {"ok": False, "error": "没有找到关联知识点"}
    if lesson_map is None:
        lesson_map = local_lesson_map(home)

    points = _load_points(home)
    point_by_id = {
        str(p.get("id")): p for p in points if isinstance(p, dict) and p.get("id")
    }
    point = point_by_id.get(cid) or {}
    subject = str(point.get("subject") or card.get("subject") or "")
    grade = str(point.get("grade") or card.get("grade") or "")
    chapter = str(point.get("chapter") or card.get("chapter") or "")
    title = str(point.get("title") or card.get("title") or cid)

    progress = lesson_progress.list_progress(child_id or "default", home=home)
    progress_by_card: dict[str, dict[str, Any]] = {}
    for rec in progress.values():
        # Only micro-lesson turns count towards the curriculum outline; a
        # per-question video aligned to the same card must not tick off the
        # knowledge-point lesson as watched/completed.
        rec_tid = str(rec.get("turn_id") or "")
        if not (rec_tid.startswith("builtin_") or rec_tid.startswith("cloud_")):
            continue
        rc = str(rec.get("card_id") or "")
        if not rc:
            continue
        prev = progress_by_card.get(rc)
        if (
            prev is None
            or (rec.get("completed") and not prev.get("completed"))
            or float(rec.get("last_at") or 0) > float(prev.get("last_at") or 0)
        ):
            progress_by_card[rc] = rec

    def _status(point_id: str, ref: dict[str, Any]) -> dict[str, Any]:
        rec = progress.get(str(ref.get("turn_id") or "")) or progress_by_card.get(
            point_id
        )
        return {
            "watched": bool(rec and int(rec.get("plays") or 0) > 0),
            "completed": bool(rec and rec.get("completed")),
            "last_at": float(rec.get("last_at") or 0) if rec else 0,
        }

    seq = [
        p
        for p in points
        if str(p.get("subject") or "") == subject
        and str(p.get("grade") or "") == grade
    ]
    if not any(str(p.get("id") or "") == cid for p in seq):
        seq = [*seq, point or {"id": cid, "title": title, "chapter": chapter}]

    groups: list[dict[str, Any]] = []
    group_by_chapter: dict[str, dict[str, Any]] = {}
    flat: list[dict[str, Any]] = []
    for p in seq:
        pid = str(p.get("id") or "")
        if not pid:
            continue
        ref = _lesson_ref(pid, lesson_map)
        item = {
            "id": pid,
            "title": str(p.get("title") or pid),
            "chapter": str(p.get("chapter") or ""),
            "has_lesson": ref["has_lesson"],
            "turn_id": ref["turn_id"],
            "duration_s": ref["duration_s"],
            "source": ref["source"],
            "current": pid == cid,
            **_status(pid, ref),
        }
        flat.append(item)
        chapter_name = item["chapter"] or "未分章节"
        group = group_by_chapter.get(chapter_name)
        if group is None:
            group = {"chapter": chapter_name, "items": []}
            group_by_chapter[chapter_name] = group
            groups.append(group)
        group["items"].append(item)

    def _nav(item: dict[str, Any] | None) -> dict[str, Any] | None:
        if not item:
            return None
        return {
            key: item[key]
            for key in ("id", "title", "has_lesson", "turn_id", "duration_s")
        }

    index = next((i for i, item in enumerate(flat) if item["id"] == cid), -1)
    prev_item = _nav(flat[index - 1]) if index > 0 else None
    next_item = _nav(flat[index + 1]) if 0 <= index < len(flat) - 1 else None

    prereq_ids, succ_ids = _related_ids(cid, card, point, points, home)

    def _related_list(ids: list[str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for rid in ids:
            rp = point_by_id.get(rid) or {}
            ref = _lesson_ref(rid, lesson_map)
            out.append(
                {
                    "id": rid,
                    "title": str(rp.get("title") or rid),
                    "subject": str(rp.get("subject") or ""),
                    "grade": str(rp.get("grade") or ""),
                    "chapter": str(rp.get("chapter") or ""),
                    "has_lesson": ref["has_lesson"],
                    "turn_id": ref["turn_id"],
                    "duration_s": ref["duration_s"],
                    "source": ref["source"],
                }
            )
        return out

    current_progress = None
    if turn_id:
        current_progress = progress.get(turn_id)
        if current_progress is None and (
            turn_id.startswith("builtin_") or turn_id.startswith("cloud_")
        ):
            current_progress = progress_by_card.get(cid)
    with_lesson = [item for item in flat if item["has_lesson"]]
    completed_count = sum(1 for item in flat if item["completed"])
    try:
        from deeptutor.services.interactive_figures import figure_meta_for_lesson

        interactive_figure = figure_meta_for_lesson({"card_id": cid}, card=card, home=home)
    except Exception:  # noqa: BLE001 — optional enrichment, never blocks context
        interactive_figure = None

    return {
        "ok": True,
        "turn_id": turn_id,
        "card_id": cid,
        "interactive_figure": interactive_figure,
        "kp": {
            "id": cid,
            "title": title,
            "subject": subject,
            "grade": grade,
            "chapter": chapter,
        },
        "outline": groups,
        "progress_summary": {
            "total": len(flat),
            "with_lesson": len(with_lesson),
            "watched": sum(1 for item in flat if item["watched"]),
            "completed": completed_count,
        },
        "prev": prev_item,
        "next": next_item,
        "related": {
            "prerequisites": _related_list(prereq_ids),
            "successors": _related_list(succ_ids),
        },
        "questions": _question_lessons_for_card(cid, home=home),
        "mistakes": _related_mistakes(cid, child_id or "default", home=home),
        "progress": current_progress,
    }


__all__ = ["build_lesson_context", "local_lesson_map"]
