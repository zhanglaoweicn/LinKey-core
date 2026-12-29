"""解法卡：同一道题讲完后留下的“答案 + 关键步骤 + 验证信息 + 原会话链接”。

这不是会话记忆，也不是错题本：它只回答“这道题以前讲过吗，上次怎么讲的”。

存储是本地 SQLite（``<runtime-home>/data/user/solution_cards.sqlite3``），
按 ``child_id + 规范化题干 hash`` 唯一。复用只认**精确命中**；相似题的
阈值（错题去重 0.62 / 关联题 0.9）刻意不在这里复用——把差一个数字的题
当成同一道，搬过来的就是错误答案。

2026-12-15 起新增结构化字段（答案规范化、步骤、知识点、验证方法/依据、
状态、版本、来源、云端 ID），为“云端已验证解题库”预留本地落地结构；
旧库会自动补齐列，旧调用方保持兼容。

写入失败不能挡讲题：所有调用方都应把这里当 best-effort。
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from contextlib import closing
import time
from pathlib import Path
from typing import Any

from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.question_text import (
    canonical_question_hash,
    canonicalize_question,
    extract_answer,
    extract_question_text,
)

logger = logging.getLogger(__name__)

_MAX_SOLUTION = 12000
_MAX_QUESTION = 4000
_MAX_ANSWER = 500

_SCHEMA = """
CREATE TABLE IF NOT EXISTS solution_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_id TEXT NOT NULL DEFAULT 'default',
    canonical_hash TEXT NOT NULL,
    question_text TEXT NOT NULL,
    answer TEXT NOT NULL DEFAULT '',
    solution_text TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    grade_band TEXT NOT NULL DEFAULT '',
    source_session_id TEXT NOT NULL DEFAULT '',
    source_message_id TEXT,
    source_turn_id TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    last_used_at REAL NOT NULL DEFAULT 0,
    hit_count INTEGER NOT NULL DEFAULT 0,
    answer_normalized TEXT NOT NULL DEFAULT '',
    steps_json TEXT NOT NULL DEFAULT '[]',
    kp_ids_json TEXT NOT NULL DEFAULT '[]',
    verification_method TEXT NOT NULL DEFAULT '',
    verification_evidence TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'local',
    version INTEGER NOT NULL DEFAULT 1,
    source TEXT NOT NULL DEFAULT 'local',
    cloud_id TEXT NOT NULL DEFAULT '',
    verified_at REAL NOT NULL DEFAULT 0,
    UNIQUE(child_id, canonical_hash)
);
CREATE INDEX IF NOT EXISTS idx_solution_cards_recent
    ON solution_cards(child_id, updated_at DESC);
"""

# Columns added after the original 2026-12-01 helper. New installs get them
# from _SCHEMA; existing local databases get an in-place additive migration.
_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("answer_normalized", "TEXT NOT NULL DEFAULT ''"),
    ("steps_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("kp_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("verification_method", "TEXT NOT NULL DEFAULT ''"),
    ("verification_evidence", "TEXT NOT NULL DEFAULT ''"),
    ("status", "TEXT NOT NULL DEFAULT 'local'"),
    ("version", "INTEGER NOT NULL DEFAULT 1"),
    ("source", "TEXT NOT NULL DEFAULT 'local'"),
    ("cloud_id", "TEXT NOT NULL DEFAULT ''"),
    ("verified_at", "REAL NOT NULL DEFAULT 0"),
    ("reuse_workspace", "TEXT NOT NULL DEFAULT ''"),
    ("reuse_text", "INTEGER NOT NULL DEFAULT 0"),
    ("learner_result_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("reuse_checked", "INTEGER NOT NULL DEFAULT 0"),
)


def _db_path() -> Path:
    path = get_runtime_home() / "data" / "user" / "solution_cards.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    conn.executescript(_SCHEMA)
    existing = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(solution_cards)").fetchall()
    }
    for column, definition in _MIGRATION_COLUMNS:
        if column not in existing:
            conn.execute(f"ALTER TABLE solution_cards ADD COLUMN {column} {definition}")
    return conn


def normalize_answer(text: str) -> str:
    """Normalize an answer for display/comparison metadata (not grading)."""
    raw = str(text or "").strip().lower()
    raw = (
        raw.replace("＝", "=")
        .replace("＋", "+")
        .replace("－", "-")
        .replace("−", "-")
        .replace("（", "(")
        .replace("）", ")")
    )
    return re.sub(r"\s+", "", raw)


def _text_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value[:20]:
        text = str(item or "").strip()[:200]
        if text:
            out.append(text)
    return out


def _row_to_card(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    card = dict(row)
    for json_key, list_key in (("steps_json", "steps"), ("kp_ids_json", "kp_ids")):
        try:
            parsed = json.loads(card.get(json_key) or "[]")
        except (TypeError, ValueError):
            parsed = []
        card[list_key] = (
            [str(item) for item in parsed if isinstance(item, str)]
            if isinstance(parsed, list)
            else []
        )
    return card


def save_solution_card(
    *,
    child_id: str,
    question_text: str,
    solution_text: str,
    subject: str = "",
    grade_band: str = "",
    source_session_id: str = "",
    source_message_id: int | str | None = None,
    source_turn_id: str = "",
    model: str = "",
    steps: list[str] | None = None,
    kp_ids: list[str] | None = None,
    verification_method: str = "",
    verification_evidence: str = "",
    status: str = "local",
    version: int = 1,
    source: str = "local",
    cloud_id: str = "",
    verified_at: float = 0.0,
    reuse_workspace: str = "",
    reuse_text: bool = False,
) -> dict[str, Any] | None:
    """写入/更新一张解法卡；返回落库后的卡片。

    同题重复讲会更新内容（以最近一次讲解为准），但保留首次 ``created_at``。
    可选参数用于本地结构化/云端已验证卡；未传入时保持旧行为。
    """
    question = extract_question_text(question_text)[:_MAX_QUESTION]
    solution = str(solution_text or "").strip()[:_MAX_SOLUTION]
    if not question or not solution:
        return None
    # 过程/提示模式刻意留空答案，不是一份可复用的完整讲解。
    if "____" in solution:
        return None
    child = str(child_id or "default").strip() or "default"
    digest = canonical_question_hash(question)
    if not digest:
        return None
    now = time.time()
    answer = extract_answer(solution)[:_MAX_ANSWER]
    clean_steps = [
        str(item).strip()[:1000]
        for item in (steps or [])
        if isinstance(item, str) and str(item).strip()
    ][:20]
    clean_kps = _text_list(kp_ids)
    try:
        version_int = max(1, int(version or 1))
    except (TypeError, ValueError):
        version_int = 1
    try:
        verified_ts = max(0.0, float(verified_at or 0.0))
    except (TypeError, ValueError):
        verified_ts = 0.0
    with closing(_connect()) as conn, conn:
        conn.execute(
            """
            INSERT INTO solution_cards (
                child_id, canonical_hash, question_text, answer, solution_text,
                subject, grade_band, source_session_id, source_message_id,
                source_turn_id, model, created_at, updated_at, last_used_at,
                hit_count, answer_normalized, steps_json, kp_ids_json,
                verification_method, verification_evidence, status, version,
                source, cloud_id, verified_at, reuse_workspace, reuse_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(child_id, canonical_hash) DO UPDATE SET
                question_text = excluded.question_text,
                answer = excluded.answer,
                solution_text = excluded.solution_text,
                subject = excluded.subject,
                grade_band = excluded.grade_band,
                source_session_id = excluded.source_session_id,
                source_message_id = excluded.source_message_id,
                source_turn_id = excluded.source_turn_id,
                model = excluded.model,
                answer_normalized = excluded.answer_normalized,
                steps_json = excluded.steps_json,
                kp_ids_json = excluded.kp_ids_json,
                verification_method = excluded.verification_method,
                verification_evidence = excluded.verification_evidence,
                status = excluded.status,
                version = excluded.version,
                source = excluded.source,
                cloud_id = excluded.cloud_id,
                verified_at = excluded.verified_at,
                reuse_workspace = excluded.reuse_workspace,
                reuse_text = excluded.reuse_text,
                reuse_checked = 0,
                updated_at = excluded.updated_at
            """,
            (
                child,
                digest,
                question,
                answer,
                solution,
                str(subject or "")[:40],
                str(grade_band or "")[:40],
                str(source_session_id or "")[:120],
                str(source_message_id) if source_message_id is not None else None,
                str(source_turn_id or "")[:120],
                str(model or "")[:120],
                now,
                now,
                normalize_answer(answer)[:_MAX_ANSWER],
                json.dumps(clean_steps, ensure_ascii=False),
                json.dumps(clean_kps, ensure_ascii=False),
                str(verification_method or "")[:80],
                str(verification_evidence or "")[:500],
                str(status or "local")[:24],
                version_int,
                str(source or "local")[:40],
                str(cloud_id or "")[:120],
                verified_ts, reuse_workspace, int(reuse_text),
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM solution_cards WHERE child_id = ? AND canonical_hash = ?",
            (child, digest),
        ).fetchone()
    return _row_to_card(row)


def _numbers(text: str) -> tuple[str, ...]:
    """Numbers that change an answer; a different set forbids reuse."""
    return tuple(sorted(re.findall(r"\d+(?:\.\d+)?", text)))


def _trigrams(text: str) -> set[str]:
    clean = "".join(ch for ch in text if not ch.isspace())
    return {clean[i : i + 3] for i in range(max(0, len(clean) - 2))}


def _fuzzy_score(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    shorter, longer = sorted((len(left), len(right)))
    if shorter / longer < 0.85:
        return 0.0
    grams_left = _trigrams(left)
    grams_right = _trigrams(right)
    if not grams_left or not grams_right:
        return 0.0
    return len(grams_left & grams_right) / len(grams_left | grams_right)


def _bump_use(conn: sqlite3.Connection, card_id: int) -> sqlite3.Row | None:
    now = time.time()
    conn.execute(
        """
        UPDATE solution_cards
        SET hit_count = hit_count + 1, last_used_at = ?
        WHERE id = ?
        """,
        (now, card_id),
    )
    conn.commit()
    return conn.execute(
        "SELECT * FROM solution_cards WHERE id = ?", (card_id,)
    ).fetchone()


def record_learner_result(child_id, question_text, verdict, method="", kps=None):
    """Record learner progress without treating a verdict or hint as a solution."""
    question = extract_question_text(question_text)[:_MAX_QUESTION]
    key = canonical_question_hash(question)
    if not child_id or not question or not key:
        return
    now = time.time()
    result = json.dumps({"verdict": verdict, "method": str(method or "")[:2000],
                         "knowledge": _text_list(kps), "at": now}, ensure_ascii=False)
    with closing(_connect()) as conn, conn:
        conn.execute("""
            INSERT INTO solution_cards
                (child_id, canonical_hash, question_text, solution_text,
                 created_at, updated_at, learner_result_json)
            VALUES (?, ?, ?, '', ?, ?, ?)
            ON CONFLICT(child_id, canonical_hash) DO UPDATE SET
                learner_result_json = excluded.learner_result_json
        """, (child_id, key, question, now, now, result))


def lookup_solution_card(
    child_id: str, question_text: str, allow_fuzzy: bool = True
) -> dict[str, Any] | None:
    """Find a previous solution: exact first, then OCR-tolerant fuzzy.

    Fuzzy reuse is conservative: the numeric tokens must match exactly, the
    length must be close and character trigrams must overlap strongly. A
    question that changed one number is a different problem, and returning
    the old answer would be worse than solving again.
    """
    question = extract_question_text(question_text)
    digest = canonical_question_hash(question)
    if not digest:
        return None
    child = str(child_id or "default").strip() or "default"
    with closing(_connect()) as conn, conn:
        row = conn.execute(
            "SELECT * FROM solution_cards WHERE solution_text <> '' AND child_id = ? AND canonical_hash = ?",
            (child, digest),
        ).fetchone()
        if row is not None:
            bumped = _bump_use(conn, int(row["id"]))
            card = _row_to_card(bumped)
            if card is not None:
                card["match"] = "exact"
                card["similarity"] = 1.0
            return card
        if not allow_fuzzy:
            return None
        canonical = canonicalize_question(question)
        if len(canonical) < 20:
            return None
        target_numbers = _numbers(canonical)
        candidates = conn.execute(
            """
            SELECT * FROM solution_cards
            WHERE solution_text <> '' AND child_id = ?
            ORDER BY updated_at DESC
            LIMIT 300
            """,
            (child,),
        ).fetchall()
        best: tuple[float, sqlite3.Row] | None = None
        for candidate in candidates:
            other = canonicalize_question(str(candidate["question_text"] or ""))
            if not other or _numbers(other) != target_numbers:
                continue
            score = _fuzzy_score(canonical, other)
            if score >= 0.84 and (best is None or score > best[0]):
                best = (score, candidate)
        if best is None:
            return None
        bumped = _bump_use(conn, int(best[1]["id"]))
        card = _row_to_card(bumped)
        if card is not None:
            card["match"] = "fuzzy"
            card["similarity"] = round(best[0], 3)
        return card


def update_solution_card_verification(
    *,
    child_id: str,
    question_text: str,
    expected_solution: str | None = None,
    independent_ok: bool = False,
    consistent: bool,
    needs_review: bool,
    confidence: str = "",
    message: str = "",
    models: list[str] | None = None,
    checks: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Persist an answer-verification result onto the matching local solution card.

    The frontend still caches the card locally for instant display, but this is
    the durable record: it survives browser storage loss and is what later
    audits / recall dialogs read. Missing cards are left untouched (verification
    stays best-effort and never invents a cached solution).
    """
    question = extract_question_text(question_text)
    digest = canonical_question_hash(question)
    if not digest:
        return None
    child = str(child_id or "default").strip() or "default"
    model_names = [str(m).strip() for m in (models or []) if str(m).strip()][:6]
    check_items = [c for c in (checks or []) if isinstance(c, dict)]
    check_summary = "; ".join(
        f"{str(c.get('name') or 'check')}:{str(c.get('status') or 'unknown')}"
        for c in check_items[:8]
    )
    method_parts = ["independent_solver"]
    if any(
        str(c.get("name") or "") in {"arithmetic", "subject", "solution", "steps"}
        for c in check_items
    ):
        method_parts.append("deterministic")
    if len(model_names) > 1 or any(str(c.get("name") or "") == "cross_model" for c in check_items):
        method_parts.append("cross_model")
    method = ("verify_solution:" + "+".join(method_parts))[:80]
    evidence = (
        f"{str(message or '').strip()[:200]}"
        f" | confidence={str(confidence or 'unknown')[:20]}"
        + (f" | models={','.join(model_names)}" if model_names else "")
        + (f" | checks={check_summary}" if check_summary else "")
    )[:500]
    verified = bool(consistent) and not bool(needs_review)
    status = "verified" if verified else "needs_review"
    now = time.time()
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            """
            UPDATE solution_cards
            SET verification_method = ?,
                verification_evidence = ?,
                status = ?,
                verified_at = ?,
                reuse_checked = ?,
                version = version + 1,
                updated_at = ?
            WHERE child_id = ? AND canonical_hash = ? AND solution_text <> ''
              AND (? IS NULL OR (solution_text = ? AND question_text = ?))
            """,
            (
                method,
                evidence,
                status,
                now if verified else 0.0,
                int(verified and independent_ok and confidence == "high" and bool(expected_solution)),
                now,
                child,
                digest, expected_solution, expected_solution, question,
            ),
        )
        conn.commit()
        if not cur.rowcount:
            return None
        row = conn.execute(
            "SELECT * FROM solution_cards WHERE child_id = ? AND canonical_hash = ?",
            (child, digest),
        ).fetchone()
    return _row_to_card(row)


def set_kp_ids_for_hash(canonical_hash: str, kp_ids: list[str]) -> int:
    """Sync manual knowledge-point attribution onto local cards for one question."""
    digest = str(canonical_hash or "").strip()
    clean = _text_list(kp_ids)
    if not digest or not clean:
        return 0
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            """
            UPDATE solution_cards
            SET kp_ids_json = ?, updated_at = ?
            WHERE canonical_hash = ?
            """,
            (json.dumps(clean, ensure_ascii=False), time.time(), digest),
        )
        conn.commit()
        return int(cur.rowcount or 0)


def list_recent_solution_cards(child_id: str, limit: int = 20) -> list[dict[str, Any]]:
    """最近讲过的题（按更新时间倒序），供以后做“解法本”入口。"""
    child = str(child_id or "default").strip() or "default"
    capped = max(1, min(int(limit or 20), 100))
    with closing(_connect()) as conn, conn:
        rows = conn.execute(
            """
            SELECT * FROM solution_cards
            WHERE solution_text <> '' AND child_id = ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (child, capped),
        ).fetchall()
    cards = [_row_to_card(row) for row in rows]
    return [card for card in cards if card is not None]


__all__ = [
    "list_recent_solution_cards",
    "lookup_solution_card",
    "normalize_answer",
    "save_solution_card",
    "set_kp_ids_for_hash",
    "update_solution_card_verification",
]
