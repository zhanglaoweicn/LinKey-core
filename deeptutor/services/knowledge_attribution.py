"""长尾题的显式待归因队列与人工归因。

确定性匹配（knowledge card matcher / align_card_id）未命中时，宁可保持空
``kp_ids`` 也不猜一个知识点。本模块提供：
- 显式待归因队列：解题卡保存时没有匹配到知识点，登记为 pending；
- 人工归因：为某个 canonical_hash（或题干）指定知识点，状态改为 assigned；
- 查询/回放解题卡时，人工归因覆盖自动结果，并同步本地已有解法卡。

存储为本地 SQLite：``<runtime-home>/data/user/knowledge_attributions.sqlite3``。
所有写路径均为 best-effort，失败不影响讲题/展示主流程。
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any

from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.question_text import (
    canonical_question_hash,
    extract_question_text,
)

logger = logging.getLogger(__name__)

_MAX_QUESTION = 4000
_VALID_STATUSES = {"pending", "assigned", "rejected"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS attributions (
    canonical_hash TEXT PRIMARY KEY,
    question_text TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    kp_ids_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pending',
    source TEXT NOT NULL DEFAULT 'auto',
    note TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attributions_status
    ON attributions(status, updated_at DESC);
"""


def _db_path() -> Path:
    path = get_runtime_home() / "data" / "user" / "knowledge_attributions.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    conn.executescript(_SCHEMA)
    return conn


def _clean_kp_ids(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value[:10]:
        text = str(item or "").strip()[:120]
        if text and text not in out:
            out.append(text)
    return out


def _row_to_item(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    try:
        parsed = json.loads(item.get("kp_ids_json") or "[]")
    except (TypeError, ValueError):
        parsed = []
    item["kp_ids"] = [str(x) for x in parsed if isinstance(x, str)] if isinstance(parsed, list) else []
    return item


def record_pending_attribution(
    question_text: str,
    *,
    subject: str = "",
    note: str = "",
    source: str = "solution_card_no_match",
) -> dict[str, Any] | None:
    """Register a long-tail question that missed the knowledge-card matcher.

    An already assigned question is never downgraded back to pending.
    """
    question = extract_question_text(question_text)[:_MAX_QUESTION]
    digest = canonical_question_hash(question)
    if not digest:
        return None
    now = time.time()
    with _connect() as conn:
        existing = conn.execute(
            "SELECT * FROM attributions WHERE canonical_hash = ?", (digest,)
        ).fetchone()
        if existing is not None:
            if str(existing["status"]) == "assigned":
                return _row_to_item(existing)
            conn.execute(
                """
                UPDATE attributions
                SET question_text = ?, subject = ?, status = 'pending',
                    source = ?, note = ?, updated_at = ?
                WHERE canonical_hash = ?
                """,
                (
                    question,
                    str(subject or "")[:40],
                    str(source or "solution_card_no_match")[:60],
                    str(note or "")[:300] or str(existing["note"] or ""),
                    now,
                    digest,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO attributions (
                    canonical_hash, question_text, subject, kp_ids_json,
                    status, source, note, created_at, updated_at
                ) VALUES (?, ?, ?, '[]', 'pending', ?, ?, ?, ?)
                """,
                (
                    digest,
                    question,
                    str(subject or "")[:40],
                    str(source or "solution_card_no_match")[:60],
                    str(note or "")[:300],
                    now,
                    now,
                ),
            )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM attributions WHERE canonical_hash = ?", (digest,)
        ).fetchone()
    return _row_to_item(row)


def get_attribution(canonical_hash: str) -> dict[str, Any] | None:
    digest = str(canonical_hash or "").strip()
    if not digest:
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM attributions WHERE canonical_hash = ?", (digest,)
        ).fetchone()
    return _row_to_item(row)


def assigned_kp_ids(question_text: str) -> list[str]:
    """Return manually assigned knowledge points for a question, if any."""
    question = extract_question_text(question_text)
    digest = canonical_question_hash(question)
    if not digest:
        return []
    item = get_attribution(digest)
    if item is None or item.get("status") != "assigned":
        return []
    return _clean_kp_ids(item.get("kp_ids"))


def list_attributions(
    *, status: str = "", limit: int = 100, offset: int = 0
) -> dict[str, Any]:
    status_key = str(status or "").strip().lower()
    safe_status = status_key if status_key in _VALID_STATUSES else ""
    capped_limit = max(1, min(int(limit or 100), 200))
    safe_offset = max(0, int(offset or 0))
    where = " WHERE status = ?" if safe_status else ""
    params: list[Any] = [safe_status] if safe_status else []
    with _connect() as conn:
        total = int(
            conn.execute(
                f"SELECT COUNT(*) AS c FROM attributions{where}", params
            ).fetchone()["c"]
        )
        rows = conn.execute(
            f"""
            SELECT * FROM attributions{where}
            ORDER BY updated_at DESC
            LIMIT ? OFFSET ?
            """,
            [*params, capped_limit, safe_offset],
        ).fetchall()
    items = [_row_to_item(row) for row in rows]
    return {
        "total": total,
        "items": [item for item in items if item is not None],
    }


def assign_attribution(
    *,
    canonical_hash: str = "",
    question_text: str = "",
    kp_ids: Any,
    note: str = "",
    actor: str = "",
) -> dict[str, Any] | None:
    """Manually assign knowledge point(s) and sync existing local solution cards."""
    clean_kps = _clean_kp_ids(kp_ids)
    if not clean_kps:
        raise ValueError("至少选择一个知识点")
    question = extract_question_text(question_text)[:_MAX_QUESTION]
    digest = str(canonical_hash or "").strip() or canonical_question_hash(question)
    if not digest:
        raise ValueError("缺少可归因的题目")
    now = time.time()
    with _connect() as conn:
        existing = conn.execute(
            "SELECT * FROM attributions WHERE canonical_hash = ?", (digest,)
        ).fetchone()
        if existing is not None and not question:
            question = str(existing["question_text"] or "")
        if not question:
            raise ValueError("缺少可归因的题目")
        subject = str((existing or {})["subject"] or "") if existing is not None else ""
        merged_note = str(note or "")[:300]
        if actor:
            merged_note = (f"{merged_note} | by {actor}").strip(" |")[:300]
        conn.execute(
            """
            INSERT INTO attributions (
                canonical_hash, question_text, subject, kp_ids_json,
                status, source, note, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'assigned', 'manual', ?, ?, ?)
            ON CONFLICT(canonical_hash) DO UPDATE SET
                question_text = excluded.question_text,
                kp_ids_json = excluded.kp_ids_json,
                status = 'assigned',
                source = 'manual',
                note = excluded.note,
                updated_at = excluded.updated_at
            """,
            (
                digest,
                question,
                subject,
                json.dumps(clean_kps, ensure_ascii=False),
                merged_note,
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM attributions WHERE canonical_hash = ?", (digest,)
        ).fetchone()
    updated_cards = 0
    try:
        from deeptutor.services.solution_cards import set_kp_ids_for_hash

        updated_cards = set_kp_ids_for_hash(digest, clean_kps)
    except Exception as exc:  # noqa: BLE001 — attribution returns even if sync fails
        logger.info("solution card attribution sync failed: %s", str(exc)[:120])
    item = _row_to_item(row)
    if item is not None:
        item["updated_cards"] = updated_cards
    return item


def reject_attribution(canonical_hash: str, *, note: str = "") -> dict[str, Any] | None:
    digest = str(canonical_hash or "").strip()
    if not digest:
        return None
    now = time.time()
    with _connect() as conn:
        conn.execute(
            """
            UPDATE attributions
            SET status = 'rejected', note = ?, updated_at = ?
            WHERE canonical_hash = ? AND status != 'assigned'
            """,
            (str(note or "")[:300], now, digest),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM attributions WHERE canonical_hash = ?", (digest,)
        ).fetchone()
    return _row_to_item(row)


def apply_assigned_attribution(card: dict[str, Any] | None) -> dict[str, Any] | None:
    """Overlay manual attribution on a recalled solution card (fail-open)."""
    if not isinstance(card, dict):
        return card
    digest = str(card.get("canonical_hash") or "").strip()
    if not digest:
        try:
            digest = canonical_question_hash(str(card.get("question_text") or ""))
        except Exception:  # noqa: BLE001
            digest = ""
    if not digest:
        return card
    try:
        item = get_attribution(digest)
    except Exception:  # noqa: BLE001
        return card
    if item is not None and item.get("status") == "assigned":
        kps = _clean_kp_ids(item.get("kp_ids"))
        if kps:
            card["kp_ids"] = kps
            card["kp_source"] = "manual"
            card["attribution_note"] = item.get("note") or ""
    elif not card.get("kp_ids"):
        card.setdefault("kp_source", "unmatched")
    return card


__all__ = [
    "apply_assigned_attribution",
    "assign_attribution",
    "assigned_kp_ids",
    "get_attribution",
    "list_attributions",
    "record_pending_attribution",
    "reject_attribution",
]


def assigned_map() -> dict[str, list[str]]:
    """Batch manual mappings for local documents without opening a DB per paragraph."""
    from contextlib import closing
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT canonical_hash, kp_ids_json FROM attributions WHERE status='assigned'"
        ).fetchall()
    result = {}
    for key, value in rows:
        try:
            result[key] = _clean_kp_ids(json.loads(value))
        except (ValueError, TypeError):
            continue
    return result
