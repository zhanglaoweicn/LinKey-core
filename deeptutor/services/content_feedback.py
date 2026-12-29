"""Learner feedback on lessons, knowledge cards and solution cards.

Seed users need a low-friction way to report "this lesson is wrong" or
"this part was unclear".  Feedback stays local by default (the product never
uploads child content) and is stored in a small SQLite database under
``<runtime home>/data/content_feedback.sqlite3`` so the content operations
tracker can list, triage and resolve items.
"""

from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import time
from typing import Any
from uuid import uuid4

CATEGORIES = (
    "wrong_content",  # 知识点/公式/结论讲错了
    "wrong_answer",   # 例题答案或步骤不对
    "unclear",        # 没听懂 / 讲得太快
    "wrong_question", # 自检题或题干有问题
    "audio_issue",    # 配音/字幕/音量问题
    "other",
)

TARGET_TYPES = ("video_lesson", "knowledge_card", "solution_card", "other")

STATUSES = ("open", "resolved", "dismissed")

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;

CREATE TABLE IF NOT EXISTS content_feedback (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    child_id TEXT NOT NULL DEFAULT '',
    target_type TEXT NOT NULL DEFAULT 'video_lesson',
    target_id TEXT NOT NULL DEFAULT '',
    card_id TEXT NOT NULL DEFAULT '',
    lesson_title TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    resolved_at REAL,
    resolver_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_content_feedback_created
    ON content_feedback(created_at);
CREATE INDEX IF NOT EXISTS idx_content_feedback_target
    ON content_feedback(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_content_feedback_status
    ON content_feedback(status, created_at);
"""


def db_path(home: str | os.PathLike | None = None) -> Path:
    base = Path(home or os.environ.get("DEEPTUTOR_HOME") or ".")
    path = base / "data" / "content_feedback.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect(home: str | os.PathLike | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(home), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


def _text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _iso(ts: float | None) -> str:
    if not ts:
        return ""
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(float(ts)))


def _row_to_item(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "created_at": float(row["created_at"] or 0),
        "created_at_iso": _iso(row["created_at"]),
        "child_id": row["child_id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "card_id": row["card_id"],
        "lesson_title": row["lesson_title"],
        "category": row["category"],
        "message": row["message"],
        "status": row["status"],
        "resolved_at": row["resolved_at"],
        "resolver_note": row["resolver_note"],
    }


def submit_feedback(
    payload: dict[str, Any] | None,
    *,
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    data = payload if isinstance(payload, dict) else {}
    category = _text(data.get("category") or "unclear", 40).lower()
    if category not in CATEGORIES:
        return {"ok": False, "error": f"category 必须是 {' / '.join(CATEGORIES)}"}
    target_type = _text(data.get("target_type") or "video_lesson", 40).lower()
    if target_type not in TARGET_TYPES:
        return {"ok": False, "error": f"target_type 必须是 {' / '.join(TARGET_TYPES)}"}
    target_id = _text(data.get("target_id") or data.get("turn_id"), 160)
    if not target_id and target_type != "other":
        return {"ok": False, "error": "target_id 不能为空"}
    message = _text(data.get("message"), 1000)
    if category == "other" and not message:
        return {"ok": False, "error": "选择「其他」时请写一句具体问题"}
    record = {
        "id": "cfb_" + uuid4().hex[:16],
        "created_at": time.time(),
        "child_id": _text(data.get("child_id"), 80),
        "target_type": target_type,
        "target_id": target_id,
        "card_id": _text(data.get("card_id"), 80),
        "lesson_title": _text(data.get("lesson_title"), 200),
        "category": category,
        "message": message,
        "status": "open",
    }
    with closing(_connect(home)) as conn:
        conn.execute(
            """INSERT INTO content_feedback
               (id, created_at, child_id, target_type, target_id, card_id,
                lesson_title, category, message, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')""",
            (
                record["id"],
                record["created_at"],
                record["child_id"],
                record["target_type"],
                record["target_id"],
                record["card_id"],
                record["lesson_title"],
                record["category"],
                record["message"],
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM content_feedback WHERE id = ?", (record["id"],)
        ).fetchone()
    return {"ok": True, "item": _row_to_item(row)}


def list_feedback(
    *,
    status: str = "",
    target_type: str = "",
    target_id: str = "",
    category: str = "",
    limit: int = 100,
    offset: int = 0,
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if target_type:
        clauses.append("target_type = ?")
        params.append(target_type)
    if target_id:
        clauses.append("target_id = ?")
        params.append(target_id)
    if category:
        clauses.append("category = ?")
        params.append(category)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    safe_limit = max(1, min(int(limit or 100), 500))
    safe_offset = max(0, int(offset or 0))
    with closing(_connect(home)) as conn:
        total = int(
            conn.execute(
                f"SELECT COUNT(*) AS n FROM content_feedback {where}", params
            ).fetchone()["n"]
        )
        rows = conn.execute(
            f"""SELECT * FROM content_feedback {where}
                ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?""",
            [*params, safe_limit, safe_offset],
        ).fetchall()
    return {
        "ok": True,
        "total": total,
        "limit": safe_limit,
        "offset": safe_offset,
        "items": [_row_to_item(row) for row in rows],
    }


def feedback_stats(*, home: str | os.PathLike | None = None) -> dict[str, Any]:
    with closing(_connect(home)) as conn:
        rows = conn.execute("SELECT * FROM content_feedback").fetchall()
    by_category = {key: 0 for key in CATEGORIES}
    by_status = {key: 0 for key in STATUSES}
    by_target: dict[tuple[str, str], dict[str, Any]] = {}
    latest_at = 0.0
    for row in rows:
        item = _row_to_item(row)
        category = item["category"] if item["category"] in by_category else "other"
        by_category[category] += 1
        status = item["status"] if item["status"] in by_status else "open"
        by_status[status] += 1
        key = (item["target_type"], item["target_id"])
        bucket = by_target.setdefault(
            key,
            {
                "target_type": item["target_type"],
                "target_id": item["target_id"],
                "lesson_title": item["lesson_title"],
                "card_id": item["card_id"],
                "total": 0,
                "open": 0,
                "by_category": {},
            },
        )
        bucket["total"] += 1
        if status == "open":
            bucket["open"] += 1
        bucket["by_category"][category] = bucket["by_category"].get(category, 0) + 1
        if not bucket["lesson_title"] and item["lesson_title"]:
            bucket["lesson_title"] = item["lesson_title"]
        latest_at = max(latest_at, item["created_at"])
    targets = sorted(
        by_target.values(),
        key=lambda row: (-int(row["open"]), -int(row["total"]), row["target_id"]),
    )
    return {
        "ok": True,
        "total": len(rows),
        "open": by_status.get("open", 0),
        "resolved": by_status.get("resolved", 0),
        "dismissed": by_status.get("dismissed", 0),
        "by_category": by_category,
        "by_status": by_status,
        "by_target": targets[:20],
        "latest_at": latest_at,
        "latest_at_iso": _iso(latest_at),
    }


def resolve_feedback(
    feedback_id: str,
    *,
    status: str = "resolved",
    note: str = "",
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    clean_id = _text(feedback_id, 80)
    clean_status = _text(status or "resolved", 20).lower()
    if clean_status not in STATUSES:
        return {"ok": False, "error": f"status 必须是 {' / '.join(STATUSES)}"}
    resolved_at = time.time() if clean_status != "open" else None
    with closing(_connect(home)) as conn:
        row = conn.execute(
            "SELECT * FROM content_feedback WHERE id = ?", (clean_id,)
        ).fetchone()
        if row is None:
            return {"ok": False, "error": "反馈不存在"}
        conn.execute(
            "UPDATE content_feedback SET status = ?, resolved_at = ?, resolver_note = ? WHERE id = ?",
            (clean_status, resolved_at, _text(note, 500), clean_id),
        )
        conn.commit()
        fresh = conn.execute(
            "SELECT * FROM content_feedback WHERE id = ?", (clean_id,)
        ).fetchone()
    return {"ok": True, "item": _row_to_item(fresh)}


__all__ = [
    "CATEGORIES",
    "STATUSES",
    "TARGET_TYPES",
    "db_path",
    "feedback_stats",
    "list_feedback",
    "resolve_feedback",
    "submit_feedback",
]
