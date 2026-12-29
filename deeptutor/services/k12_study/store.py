"""SQLite storage for the K12 evidence, mastery, daily-session and report loop.

The module deliberately lives beside the existing K12 services instead of
replacing the per-mistake store or the learning-journal JSONL.  It owns only
the new node-level evidence ledger, structured study sessions and their event
stream, all under ``<runtime home>/data/k12_study.sqlite3``.
"""

from __future__ import annotations

from contextlib import closing
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any


def db_path(home: str | os.PathLike | None = None) -> Path:
    base = Path(home or os.environ.get("DEEPTUTOR_HOME") or ".")
    path = base / "data" / "k12_study.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;

CREATE TABLE IF NOT EXISTS nodes (
    child_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    mastery_level INTEGER NOT NULL DEFAULT 0,
    evidence_state TEXT NOT NULL DEFAULT 'none',
    last_touched REAL,
    next_review_at REAL,
    profile_status TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (child_id, node_id)
);

CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    child_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    evidence_type TEXT NOT NULL,
    result TEXT NOT NULL,
    outcome REAL NOT NULL DEFAULT 0,
    hints_level INTEGER NOT NULL DEFAULT 0,
    independence TEXT NOT NULL DEFAULT 'unknown',
    retell_passed INTEGER,
    manual_confirmed INTEGER NOT NULL DEFAULT 0,
    self_reported INTEGER NOT NULL DEFAULT 0,
    assessment_mode TEXT NOT NULL DEFAULT '',
    counts_as_evidence INTEGER NOT NULL DEFAULT 1,
    profile_status TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    source_id TEXT NOT NULL DEFAULT '',
    session_id TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_k12_evidence_node
    ON evidence(child_id, node_id, created_at);
CREATE INDEX IF NOT EXISTS idx_k12_evidence_child_time
    ON evidence(child_id, created_at);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    child_id TEXT NOT NULL,
    date TEXT NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    subject TEXT NOT NULL DEFAULT '',
    node_id TEXT NOT NULL DEFAULT '',
    node_title TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT '',
    budget_min INTEGER NOT NULL DEFAULT 30,
    started_at REAL NOT NULL,
    ended_at REAL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_k12_sessions_child_date
    ON sessions(child_id, date);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    child_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    node_id TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_k12_events_session
    ON events(session_id, id);
CREATE INDEX IF NOT EXISTS idx_k12_events_child_time
    ON events(child_id, created_at);
"""


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns introduced after the first database was created."""
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(evidence)").fetchall()
    }
    if "self_reported" not in columns:
        conn.execute(
            "ALTER TABLE evidence ADD COLUMN self_reported INTEGER NOT NULL DEFAULT 0"
        )
        conn.commit()


def connect(home: str | os.PathLike | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(home), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    _migrate(conn)
    return conn


def json_loads(value: Any, default: Any) -> Any:
    try:
        if isinstance(value, (bytes, bytearray)):
            value = value.decode("utf-8", "replace")
        parsed = json.loads(value) if isinstance(value, str) else value
        return default if parsed is None else parsed
    except (TypeError, ValueError):
        return default


def json_dumps(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, separators=(",", ":"))


def now_ts() -> float:
    return time.time()


__all__ = [
    "connect",
    "db_path",
    "json_dumps",
    "json_loads",
    "now_ts",
]
