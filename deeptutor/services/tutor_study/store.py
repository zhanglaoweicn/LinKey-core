"""Child-scoped SQLite storage for LinkTutor's practice bank and study plans.

Kept deliberately small and deterministic: every new student-shell surface
(practice center, learning plan, unified profile) reads/writes here, while the
schedule arithmetic itself is delegated to LinKey's existing
:func:`deeptutor.services.practice.scheduler.schedule`.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import json
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.question_text import canonical_question_hash, extract_question_text

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;

CREATE TABLE IF NOT EXISTS bank_entries (
    id TEXT PRIMARY KEY,
    child_id TEXT NOT NULL,
    question_hash TEXT NOT NULL,
    question TEXT NOT NULL,
    question_latex TEXT NOT NULL DEFAULT '',
    options_json TEXT NOT NULL DEFAULT '{}',
    correct_answer TEXT NOT NULL DEFAULT '',
    explanation TEXT NOT NULL DEFAULT '',
    question_type TEXT NOT NULL DEFAULT 'short',
    subject TEXT NOT NULL DEFAULT '',
    grade_band TEXT NOT NULL DEFAULT '',
    kp_ids_json TEXT NOT NULL DEFAULT '[]',
    error_tags_json TEXT NOT NULL DEFAULT '[]',
    difficulty TEXT NOT NULL DEFAULT 'medium',
    source TEXT NOT NULL DEFAULT 'manual',
    source_ref TEXT NOT NULL DEFAULT '',
    bookmarked INTEGER NOT NULL DEFAULT 0,
    mastered INTEGER NOT NULL DEFAULT 0,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    last_result TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(child_id, question_hash)
);
CREATE INDEX IF NOT EXISTS idx_tutor_bank_child_time
    ON bank_entries(child_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tutor_bank_child_source
    ON bank_entries(child_id, source);

CREATE TABLE IF NOT EXISTS bank_reviews (
    entry_id TEXT PRIMARY KEY REFERENCES bank_entries(id) ON DELETE CASCADE,
    child_id TEXT NOT NULL,
    due_at REAL NOT NULL,
    interval_days REAL NOT NULL DEFAULT 1,
    ease REAL NOT NULL DEFAULT 2.5,
    streak INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    review_count INTEGER NOT NULL DEFAULT 0,
    last_review_at REAL,
    last_rating TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_tutor_review_due
    ON bank_reviews(child_id, due_at);

CREATE TABLE IF NOT EXISTS plans (
    id TEXT PRIMARY KEY,
    child_id TEXT NOT NULL,
    title TEXT NOT NULL,
    goal TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    grade_band TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tutor_plans_child
    ON plans(child_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS plan_objectives (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    child_id TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    module_title TEXT NOT NULL DEFAULT '',
    node_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    knowledge_type TEXT NOT NULL DEFAULT 'concept',
    status TEXT NOT NULL DEFAULT 'pending',
    source TEXT NOT NULL DEFAULT 'manual',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tutor_plan_objectives
    ON plan_objectives(plan_id, position);
"""


def db_path(home: str | os.PathLike | None = None) -> Path:
    base = Path(home or get_runtime_home())
    path = base / "data" / "user" / "tutor_study.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect(home: str | os.PathLike | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(home), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.executescript(_SCHEMA)
    return conn


@contextmanager
def _tx(home: str | os.PathLike | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(home)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def child_dir_name(child_id: str | None) -> str:
    """Collision-free on-disk child directory name.

    Safe ids keep their historical names (no migration); ids containing other
    characters get a sanitized prefix plus a hash suffix so ``a:b`` and ``a_b``
    can no longer collide.
    """
    raw = str(child_id or "").strip() or "default"
    if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", raw):
        return raw
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", raw)[:40] or "default"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"{safe}-{digest}"


def resolve_child(child_id: str | None) -> str:
    raw = str(child_id or "").strip()
    if raw:
        return raw
    try:
        from deeptutor.services import profiles

        return profiles.resolve(None)
    except Exception:  # noqa: BLE001 — storage must not depend on profile files
        return "default"


def _loads(value: Any, fallback: Any) -> Any:
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(str(value or ""))
    except (TypeError, ValueError):
        return fallback


def _bank_question_view(row):
    """Present old chat imports without changing their hashes or review history."""
    question = row["question"]
    subject = row["subject"]
    if row["source"] == "mistake" and question.startswith("请一步一步讲这道题："):
        wrapped = re.match(r"^请一步一步讲这道题：\s*读图要求：.*?题目：(.+?)\s*附图核对：优先读原题图", question, re.S)
        if wrapped and wrapped[1].strip():
            question = wrapped[1].strip()
            from deeptutor.services.mistakes.knowledge_points import classify
            inferred, points = classify("other", question)
            if inferred != "other" and subject in ("math", "other", ""):
                return question, inferred, points
    return question, subject, _loads(row["kp_ids_json"], [])


def _row_to_entry(row: sqlite3.Row, review: sqlite3.Row | None = None, now: float | None = None) -> dict[str, Any]:
    moment = time.time() if now is None else now
    data = {key: row[key] for key in row.keys()}
    data["options"] = _loads(data.pop("options_json", "{}"), {})
    data["question"], data["subject"], data["kp_ids"] = _bank_question_view(row)
    data.pop("kp_ids_json", None)
    if data.get("question_latex") == row["question"] and data["question"] != row["question"]:
        data["question_latex"] = ""
    data["error_tags"] = _loads(data.pop("error_tags_json", "[]"), [])
    data["bookmarked"] = bool(data.get("bookmarked"))
    data["mastered"] = bool(data.get("mastered"))
    if review is not None:
        data["review"] = {key: review[key] for key in review.keys() if key not in {"entry_id", "child_id"}}
        data["due_at"] = float(review["due_at"])
        data["is_due"] = bool(row["mastered"] is False and float(review["due_at"]) <= moment)
        data["interval_days"] = float(review["interval_days"])
        data["streak"] = int(review["streak"])
    else:
        data["review"] = None
        data["due_at"] = None
        data["is_due"] = False
        data["interval_days"] = 0.0
        data["streak"] = 0
    attempts = int(data.get("attempt_count") or 0)
    correct = int(data.get("correct_count") or 0)
    data["accuracy"] = round(correct / attempts, 3) if attempts else None
    return data


def add_bank_entry(
    child_id: str,
    *,
    question: str,
    correct_answer: str = "",
    explanation: str = "",
    question_latex: str = "",
    options: dict[str, Any] | None = None,
    question_type: str = "short",
    subject: str = "",
    grade_band: str = "",
    kp_ids: list[str] | None = None,
    error_tags: list[str] | None = None,
    difficulty: str = "medium",
    source: str = "manual",
    source_ref: str = "",
    bookmarked: bool = False,
    report_merge: bool = False,
    now: float | None = None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    text = str(question or "").strip()
    if not text:
        raise ValueError("question is required")
    digest = canonical_question_hash(extract_question_text(text) or text)
    moment = time.time() if now is None else now
    entry_id = f"q_{uuid4().hex[:14]}"
    clean_options = {str(k): str(v) for k, v in (options or {}).items() if str(v).strip()}
    clean_kp = [str(item).strip() for item in (kp_ids or []) if str(item).strip()]
    clean_tags = [str(item).strip() for item in (error_tags or []) if str(item).strip()]
    with _tx(home) as conn:
        existing = conn.execute(
            "SELECT * FROM bank_entries WHERE child_id = ? AND question_hash = ?",
            (child, digest),
        ).fetchone()
        if existing is not None:
            # Merge missing metadata into the existing row; never duplicate it.
            conn.execute(
                """UPDATE bank_entries SET
                    correct_answer = CASE WHEN correct_answer = '' THEN ? ELSE correct_answer END,
                    explanation = CASE WHEN explanation = '' THEN ? ELSE explanation END,
                    question_latex = CASE WHEN question_latex = '' THEN ? ELSE question_latex END,
                    options_json = CASE WHEN options_json = '{}' THEN ? ELSE options_json END,
                    kp_ids_json = CASE WHEN kp_ids_json = '[]' THEN ? ELSE kp_ids_json END,
                    error_tags_json = CASE WHEN error_tags_json = '[]' THEN ? ELSE error_tags_json END,
                    bookmarked = MAX(bookmarked, ?),
                    updated_at = ?
                   WHERE id = ?""",
                (
                    str(correct_answer or ""),
                    str(explanation or ""),
                    str(question_latex or ""),
                    json.dumps(clean_options, ensure_ascii=False),
                    json.dumps(clean_kp, ensure_ascii=False),
                    json.dumps(clean_tags, ensure_ascii=False),
                    int(bool(bookmarked)),
                    moment,
                    existing["id"],
                ),
            )
            row = conn.execute("SELECT * FROM bank_entries WHERE id = ?", (existing["id"],)).fetchone()
            review = conn.execute("SELECT * FROM bank_reviews WHERE entry_id = ?", (existing["id"],)).fetchone()
            entry = _row_to_entry(row, review, moment)
            if report_merge:
                entry["_merged"] = True
            return entry

        conn.execute(
            """INSERT INTO bank_entries
               (id, child_id, question_hash, question, question_latex, options_json,
                correct_answer, explanation, question_type, subject, grade_band,
                kp_ids_json, error_tags_json, difficulty, source, source_ref,
                bookmarked, mastered, attempt_count, correct_count, last_result,
                created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, '', ?, ?)""",
            (
                entry_id,
                child,
                digest,
                text,
                str(question_latex or ""),
                json.dumps(clean_options, ensure_ascii=False),
                str(correct_answer or ""),
                str(explanation or ""),
                str(question_type or "short"),
                str(subject or ""),
                str(grade_band or ""),
                json.dumps(clean_kp, ensure_ascii=False),
                json.dumps(clean_tags, ensure_ascii=False),
                str(difficulty or "medium"),
                str(source or "manual"),
                str(source_ref or ""),
                int(bool(bookmarked)),
                moment,
                moment,
            ),
        )
        # New entries are immediately eligible for practice (due now).
        conn.execute(
            """INSERT INTO bank_reviews
               (entry_id, child_id, due_at, interval_days, ease, streak, lapses,
                review_count, last_review_at, last_rating, version)
               VALUES (?, ?, ?, 1, 2.5, 0, 0, 0, NULL, '', 0)""",
            (entry_id, child, moment),
        )
        row = conn.execute("SELECT * FROM bank_entries WHERE id = ?", (entry_id,)).fetchone()
        review = conn.execute("SELECT * FROM bank_reviews WHERE entry_id = ?", (entry_id,)).fetchone()
        return _row_to_entry(row, review, moment)


_BANK_CARD_SUBJECT_RE = re.compile(
    r"^(?:sxp-)?(math|physics|chemistry|biology|geography|chinese|english|history|politics)-"
)


def _bank_card_subject(value: str) -> str:
    match = _BANK_CARD_SUBJECT_RE.match(str(value or "").strip().lower())
    return match.group(1) if match else ""


def _reconcile_bank_entries(conn: sqlite3.Connection, child: str, moment: float) -> None:
    """Repair legacy bank metadata written before subject/card locking.

    - Generated entries from the old auto-subject bug can carry ``math`` for a
      chemistry topic (e.g. 空气的组成); re-infer only when ``source_ref`` is
      present and the deterministic keyword signal is clear.
    - Imported mistakes can contain a cross-subject card id/title; remove the
      mismatched card id and re-align under the entry subject.
    No-op when nothing is suspicious, so normal list calls stay cheap.
    """
    try:
        rows = conn.execute(
            "SELECT id, subject, source, source_ref, question, kp_ids_json, updated_at "
            "FROM bank_entries WHERE child_id = ?",
            (child,),
        ).fetchall()
    except sqlite3.Error:
        return
    changed_any = False
    for row in rows:
        subject = str(row["subject"] or "").strip().lower()
        source = str(row["source"] or "").strip().lower()
        source_ref = str(row["source_ref"] or "").strip()
        question = str(row["question"] or "").strip()
        new_subject = subject
        if source == "generated" and source_ref:
            try:
                from deeptutor.agents.homework_reader.reader_cleanup import infer_subject

                inferred = str(infer_subject(source_ref, question) or "").strip().lower()
            except Exception:  # noqa: BLE001 — inference is optional
                inferred = ""
            if inferred and inferred != "other" and inferred != subject:
                new_subject = inferred
        kp_ids = _loads(row["kp_ids_json"], [])
        if not isinstance(kp_ids, list):
            kp_ids = []
        new_kp_ids: list[str] = []
        kp_changed = False
        bad_cards: list[str] = []
        for item in kp_ids:
            text = str(item).strip()
            if not text:
                continue
            card_subject = _bank_card_subject(text)
            generic_only = False
            if card_subject and source == "mistake" and any(word in question for word in ("为什么", "说明", "解释")):
                from deeptutor.services.knowledge_cards.match import generic_prompt_overlap
                from deeptutor.services.knowledge_cards.store import get_card
                info = get_card(text) or {}
                generic_only = generic_prompt_overlap(question, str(info.get("title") or ""))
            if generic_only or (card_subject and new_subject and card_subject != new_subject):
                bad_cards.append(text)
                kp_changed = True
                continue
            new_kp_ids.append(text)
        if bad_cards:
            try:
                from deeptutor.services.knowledge_cards.runtime_context import (
                    align_card_id,
                )
                from deeptutor.services.knowledge_cards.store import get_card

                old_titles = set()
                for card_id in bad_cards:
                    info = get_card(card_id) or {}
                    title = str(info.get("title") or info.get("name") or "").strip()
                    if title:
                        old_titles.add(title)
                if old_titles:
                    new_kp_ids = [x for x in new_kp_ids if x not in old_titles]
                aligned = str(align_card_id(question, new_subject) or "").strip()
                if aligned:
                    new_kp_ids = [aligned] + [x for x in new_kp_ids if x != aligned]
                    info = get_card(aligned) or {}
                    title = str(info.get("title") or info.get("name") or "").strip()
                    if title and title not in new_kp_ids:
                        new_kp_ids.append(title)
            except Exception:  # noqa: BLE001 — keep removing wrong card id even if lookup fails
                pass
        if new_subject != subject or kp_changed:
            conn.execute(
                "UPDATE bank_entries SET subject = ?, kp_ids_json = ?, updated_at = ? WHERE id = ?",
                (
                    new_subject,
                    json.dumps(new_kp_ids, ensure_ascii=False),
                    max(moment, float(row["updated_at"] or 0)),
                    row["id"],
                ),
            )
            changed_any = True
    if changed_any:
        try:
            conn.commit()
        except sqlite3.Error:
            pass


def list_bank_entries(
    child_id: str,
    *,
    source: str = "",
    subject: str = "",
    kp: str = "",
    bookmarked: bool | None = None,
    due_only: bool = False,
    include_mastered: bool = True,
    query: str = "",
    limit: int = 100,
    offset: int = 0,
    now: float | None = None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    moment = time.time() if now is None else now
    where = ["b.child_id = ?"]
    params: list[Any] = [child]
    if source:
        where.append("b.source = ?")
        params.append(str(source))
    if subject:
        where.append("(b.subject = ? OR (b.source = 'mistake' AND b.question LIKE '请一步一步讲这道题：%读图要求：%'))")
        params.append(str(subject))
    if bookmarked is not None:
        where.append("b.bookmarked = ?")
        params.append(int(bool(bookmarked)))
    if not include_mastered:
        where.append("b.mastered = 0")
    if due_only:
        where.append("b.mastered = 0 AND r.due_at IS NOT NULL AND r.due_at <= ?")
        params.append(moment)
    if query.strip():
        where.append("(b.question LIKE ? OR b.correct_answer LIKE ?)")
        needle = f"%{query.strip()}%"
        params.extend([needle, needle])
    clause = " AND ".join(where)
    limit = max(1, min(int(limit or 100), 500))
    offset = max(0, int(offset or 0))
    sql = (
        "SELECT b.*, r.entry_id AS _review_entry FROM bank_entries b "
        "LEFT JOIN bank_reviews r ON r.entry_id = b.id "
        f"WHERE {clause} ORDER BY b.bookmarked DESC, b.updated_at DESC"
    )
    with closing(connect(home)) as conn:
        _reconcile_bank_entries(conn, child, moment)
        if kp or subject:
            # kp_ids are stored as JSON; filter in Python so pagination and the
            # total count stay consistent across multiple knowledge points.
            all_rows = conn.execute(sql, params).fetchall()  # noqa: S608
            matched = [
                row for row in all_rows
                for _, actual_subject, points in [_bank_question_view(row)]
                if (not kp or kp in points) and (not subject or subject == actual_subject)
            ]
            total = len(matched)
            rows = matched[offset : offset + limit]
        else:
            rows = conn.execute(f"{sql} LIMIT ? OFFSET ?", (*params, limit, offset)).fetchall()  # noqa: S608
            total_row = conn.execute(
                f"SELECT COUNT(*) AS n FROM bank_entries b LEFT JOIN bank_reviews r ON r.entry_id = b.id WHERE {clause}",  # noqa: S608
                params,
            ).fetchone()
            total = int(total_row["n"] if total_row else 0)
        items: list[dict[str, Any]] = []
        for row in rows:
            review = conn.execute(
                "SELECT * FROM bank_reviews WHERE entry_id = ?", (row["id"],)
            ).fetchone()
            items.append(_row_to_entry(row, review, moment))
    return {"items": items, "total": total}


def get_bank_entry(
    child_id: str,
    entry_id: str,
    *,
    now: float | None = None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    with closing(connect(home)) as conn:
        row = conn.execute(
            "SELECT * FROM bank_entries WHERE id = ? AND child_id = ?",
            (str(entry_id), child),
        ).fetchone()
        if row is None:
            return None
        review = conn.execute("SELECT * FROM bank_reviews WHERE entry_id = ?", (row["id"],)).fetchone()
        return _row_to_entry(row, review, now)


def update_bank_entry(
    child_id: str,
    entry_id: str,
    *,
    bookmarked: bool | None = None,
    mastered: bool | None = None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    sets: list[str] = []
    params: list[Any] = []
    if bookmarked is not None:
        sets.append("bookmarked = ?")
        params.append(int(bool(bookmarked)))
    if mastered is not None:
        sets.append("mastered = ?")
        params.append(int(bool(mastered)))
    if not sets:
        return get_bank_entry(child, entry_id, home=home)
    sets.append("updated_at = ?")
    params.append(time.time())
    with _tx(home) as conn:
        cur = conn.execute(
            f"UPDATE bank_entries SET {', '.join(sets)} WHERE id = ? AND child_id = ?",  # noqa: S608
            (*params, str(entry_id), child),
        )
        if cur.rowcount == 0:
            return None
    return get_bank_entry(child, entry_id, home=home)


def delete_bank_entry(
    child_id: str,
    entry_id: str,
    *,
    home: str | os.PathLike | None = None,
) -> bool:
    child = resolve_child(child_id)
    with _tx(home) as conn:
        cur = conn.execute(
            "DELETE FROM bank_entries WHERE id = ? AND child_id = ?",
            (str(entry_id), child),
        )
        return cur.rowcount > 0


def record_bank_review(
    child_id: str,
    entry_id: str,
    *,
    correct: bool,
    user_answer: str = "",
    rating: str = "",
    now: float | None = None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any] | None:
    """Persist one graded review and advance the SM-2-style schedule."""
    from deeptutor.services.practice.scheduler import Rating, schedule

    child = resolve_child(child_id)
    moment = time.time() if now is None else now
    chosen = str(rating or "").strip().lower()
    if chosen not in {"again", "hard", "good", "easy"}:
        chosen = "good" if correct else "again"
    with _tx(home) as conn:
        row = conn.execute(
            "SELECT * FROM bank_entries WHERE id = ? AND child_id = ?",
            (str(entry_id), child),
        ).fetchone()
        if row is None:
            return None
        review = conn.execute("SELECT * FROM bank_reviews WHERE entry_id = ?", (entry_id,)).fetchone()
        state = {
            "interval_days": float(review["interval_days"]) if review else 1.0,
            "ease": float(review["ease"]) if review else 2.5,
            "streak": int(review["streak"]) if review else 0,
            "lapses": int(review["lapses"]) if review else 0,
            "review_count": int(review["review_count"]) if review else 0,
            "last_review_at": review["last_review_at"] if review else None,
            "version": int(review["version"]) if review else 0,
        }
        next_state = schedule(state, chosen, moment)  # type: ignore[arg-type]
        attempts = int(row["attempt_count"] or 0) + 1
        corrects = int(row["correct_count"] or 0) + (1 if correct else 0)
        # A wrong answer on a previously mastered item re-opens it; only an
        # active correct streak of 3 promotes it back to mastered.
        if correct and int(next_state["streak"]) >= 3:
            mastered = 1
        elif correct:
            mastered = int(row["mastered"])
        else:
            mastered = 0
        conn.execute(
            """UPDATE bank_entries SET
                attempt_count = ?, correct_count = ?, last_result = ?,
                mastered = ?, updated_at = ?
               WHERE id = ?""",
            (
                attempts,
                corrects,
                "correct" if correct else "incorrect",
                mastered,
                moment,
                entry_id,
            ),
        )
        conn.execute(
            """INSERT INTO bank_reviews
               (entry_id, child_id, due_at, interval_days, ease, streak, lapses,
                review_count, last_review_at, last_rating, version)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(entry_id) DO UPDATE SET
                due_at = excluded.due_at,
                interval_days = excluded.interval_days,
                ease = excluded.ease,
                streak = excluded.streak,
                lapses = excluded.lapses,
                review_count = excluded.review_count,
                last_review_at = excluded.last_review_at,
                last_rating = excluded.last_rating,
                version = excluded.version""",
            (
                entry_id,
                child,
                float(next_state["due_at"]),
                float(next_state["interval_days"]),
                float(next_state["ease"]),
                int(next_state["streak"]),
                int(next_state["lapses"]),
                int(next_state["review_count"]),
                moment,
                chosen,
                int(next_state["version"]),
            ),
        )
        updated = conn.execute("SELECT * FROM bank_entries WHERE id = ?", (entry_id,)).fetchone()
        updated_review = conn.execute(
            "SELECT * FROM bank_reviews WHERE entry_id = ?", (entry_id,)
        ).fetchone()
        entry = _row_to_entry(updated, updated_review, moment)
    entry["review_result"] = {
        "correct": bool(correct),
        "user_answer": str(user_answer or "")[:2000],
        "rating": chosen,
    }
    return entry


def bank_stats(
    child_id: str,
    *,
    now: float | None = None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    moment = time.time() if now is None else now
    with closing(connect(home)) as conn:
        total = conn.execute(
            "SELECT COUNT(*) AS n FROM bank_entries WHERE child_id = ?", (child,)
        ).fetchone()["n"]
        mastered = conn.execute(
            "SELECT COUNT(*) AS n FROM bank_entries WHERE child_id = ? AND mastered = 1",
            (child,),
        ).fetchone()["n"]
        bookmarked = conn.execute(
            "SELECT COUNT(*) AS n FROM bank_entries WHERE child_id = ? AND bookmarked = 1",
            (child,),
        ).fetchone()["n"]
        due = conn.execute(
            """SELECT COUNT(*) AS n FROM bank_entries b
               JOIN bank_reviews r ON r.entry_id = b.id
               WHERE b.child_id = ? AND b.mastered = 0 AND r.due_at <= ?""",
            (child, moment),
        ).fetchone()["n"]
        attempts = conn.execute(
            "SELECT COALESCE(SUM(attempt_count), 0) AS a, COALESCE(SUM(correct_count), 0) AS c FROM bank_entries WHERE child_id = ?",
            (child,),
        ).fetchone()
        by_source = {
            row["source"]: int(row["n"])
            for row in conn.execute(
                "SELECT source, COUNT(*) AS n FROM bank_entries WHERE child_id = ? GROUP BY source",
                (child,),
            ).fetchall()
        }
        by_subject = {
            row["subject"]: int(row["n"])
            for row in conn.execute(
                "SELECT subject, COUNT(*) AS n FROM bank_entries WHERE child_id = ? GROUP BY subject",
                (child,),
            ).fetchall()
        }
    total_attempts = int(attempts["a"] or 0)
    total_correct = int(attempts["c"] or 0)
    return {
        "total": int(total),
        "mastered": int(mastered),
        "bookmarked": int(bookmarked),
        "due": int(due),
        "attempts": total_attempts,
        "correct": total_correct,
        "accuracy": round(total_correct / total_attempts, 3) if total_attempts else None,
        "by_source": by_source,
        "by_subject": by_subject,
    }


# ── Study plans ───────────────────────────────────────────────────────────


def create_plan(
    child_id: str,
    *,
    title: str,
    goal: str = "",
    subject: str = "",
    grade_band: str = "",
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    name = str(title or goal or "学习计划").strip()[:120] or "学习计划"
    plan_id = f"plan_{uuid4().hex[:12]}"
    moment = time.time()
    with _tx(home) as conn:
        conn.execute(
            """INSERT INTO plans (id, child_id, title, goal, subject, grade_band, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)""",
            (plan_id, child, name, str(goal or ""), str(subject or ""), str(grade_band or ""), moment, moment),
        )
    plan = get_plan(child, plan_id, home=home)
    assert plan is not None
    return plan


def list_plans(
    child_id: str,
    *,
    status: str = "",
    home: str | os.PathLike | None = None,
) -> list[dict[str, Any]]:
    child = resolve_child(child_id)
    where = ["p.child_id = ?"]
    params: list[Any] = [child]
    if status:
        where.append("p.status = ?")
        params.append(str(status))
    with closing(connect(home)) as conn:
        rows = conn.execute(
            f"SELECT p.*, (SELECT COUNT(*) FROM plan_objectives o WHERE o.plan_id = p.id) AS objective_count "  # noqa: S608
            f"FROM plans p WHERE {' AND '.join(where)} ORDER BY p.updated_at DESC",
            params,
        ).fetchall()
    return [dict(row) for row in rows]


def get_plan(
    child_id: str,
    plan_id: str,
    *,
    home: str | os.PathLike | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    with closing(connect(home)) as conn:
        row = conn.execute(
            "SELECT * FROM plans WHERE id = ? AND child_id = ?", (str(plan_id), child)
        ).fetchone()
        if row is None:
            return None
        objectives = conn.execute(
            "SELECT * FROM plan_objectives WHERE plan_id = ? ORDER BY position ASC, created_at ASC",
            (str(plan_id),),
        ).fetchall()
    plan = dict(row)
    plan["objectives"] = [dict(item) for item in objectives]
    return plan


def delete_plan(
    child_id: str,
    plan_id: str,
    *,
    home: str | os.PathLike | None = None,
) -> bool:
    child = resolve_child(child_id)
    with _tx(home) as conn:
        cur = conn.execute(
            "DELETE FROM plans WHERE id = ? AND child_id = ?", (str(plan_id), child)
        )
        return cur.rowcount > 0


def add_objective(
    plan_id: str,
    child_id: str,
    *,
    title: str,
    subject: str = "",
    knowledge_type: str = "concept",
    node_id: str = "",
    module_title: str = "",
    source: str = "manual",
    position: int | None = None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    clean = str(title or "").strip()
    if not clean:
        raise ValueError("objective title is required")
    objective_id = f"obj_{uuid4().hex[:12]}"
    moment = time.time()
    with _tx(home) as conn:
        if position is None:
            row = conn.execute(
                "SELECT COALESCE(MAX(position), -1) AS m FROM plan_objectives WHERE plan_id = ?",
                (str(plan_id),),
            ).fetchone()
            position = int(row["m"] if row else -1) + 1
        conn.execute(
            """INSERT INTO plan_objectives
               (id, plan_id, child_id, position, module_title, node_id, title, subject,
                knowledge_type, status, source, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)""",
            (
                objective_id,
                str(plan_id),
                child,
                int(position),
                str(module_title or ""),
                str(node_id or ""),
                clean,
                str(subject or ""),
                str(knowledge_type or "concept"),
                str(source or "manual"),
                moment,
                moment,
            ),
        )
        row = conn.execute("SELECT * FROM plan_objectives WHERE id = ?", (objective_id,)).fetchone()
    return dict(row)


def update_objective(
    child_id: str,
    objective_id: str,
    *,
    status: str | None = None,
    node_id: str | None = None,
    title: str | None = None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    sets: list[str] = []
    params: list[Any] = []
    if status is not None:
        if status not in {"pending", "learning", "mastered", "skipped"}:
            raise ValueError("invalid objective status")
        sets.append("status = ?")
        params.append(status)
    if node_id is not None:
        sets.append("node_id = ?")
        params.append(str(node_id))
    if title is not None:
        sets.append("title = ?")
        params.append(str(title))
    if not sets:
        return None
    sets.append("updated_at = ?")
    params.append(time.time())
    with _tx(home) as conn:
        cur = conn.execute(
            f"UPDATE plan_objectives SET {', '.join(sets)} WHERE id = ? AND child_id = ?",  # noqa: S608
            (*params, str(objective_id), child),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM plan_objectives WHERE id = ?", (str(objective_id),)
        ).fetchone()
    return dict(row) if row else None


def add_objective_event_placeholder() -> None:  # pragma: no cover - reserved
    return None

def review_snapshot(child_id: str, version=None, data=None, home=None):
    """Compare-and-swap the desktop cache across WebView origin changes."""
    import json
    child = resolve_child(child_id)
    with _tx(home) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS tutor_review_cache (child TEXT PRIMARY KEY, version INTEGER NOT NULL, body TEXT NOT NULL)")
        if data is not None:
            body = json.dumps(data, ensure_ascii=False)
            if len(body.encode()) > 16 * 1024 * 1024:
                raise ValueError("学习记录已超出容量")
            if version == 0:
                result = conn.execute("INSERT OR IGNORE INTO tutor_review_cache VALUES (?,1,?)", (child, body))
            else:
                result = conn.execute("UPDATE tutor_review_cache SET body=?, version=version+1 WHERE child=? AND version=?", (body, child, version))
            if result.rowcount != 1:
                return {"conflict": True}
            return {"version": version + 1}
        row = conn.execute("SELECT version,body FROM tutor_review_cache WHERE child=?", (child,)).fetchone()
        return {"version": row[0], "data": json.loads(row[1])} if row else {"version": 0, "data": None}
