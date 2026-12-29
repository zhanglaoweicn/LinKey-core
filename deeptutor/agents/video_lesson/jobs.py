"""Durable per-job journal for video lesson generation.

This is the persistence foundation for a future resumable queue: every generation
creates a row, records queued/running, and ends as done/failed/cancelled. On a
fresh process, rows left ``running`` by a killed app are marked ``interrupted``.

It is intentionally *not* a worker queue yet: the current turn is still the
worker. The journal gives durable history, crash diagnosis, and a place for the
UI/retry layer to attach later. SQLite only; no server dependency.

Privacy: callers should store only job metadata (duration, cache hit, stage),
never question text or learner content.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import time
import uuid
from typing import Any, Iterator, Mapping

STATUSES = {"queued", "running", "done", "failed", "cancelled", "interrupted"}


class JobStore:
    """Small SQLite journal; one connection per operation, safe across threads."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init(self) -> None:
        with self._connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    turn_id TEXT NOT NULL DEFAULT '',
                    session_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    stage TEXT NOT NULL DEFAULT '',
                    progress REAL NOT NULL DEFAULT 0,
                    message TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS jobs_updated ON jobs(updated_at DESC)"
            )

    @staticmethod
    def _clamp_progress(value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        return min(1.0, max(0.0, number))

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        data = dict(row)
        try:
            data["meta"] = json.loads(data.pop("meta_json") or "{}")
        except (json.JSONDecodeError, TypeError):
            data["meta"] = {}
        return data

    def create(
        self,
        *,
        turn_id: str = "",
        session_id: str = "",
        job_id: str | None = None,
        status: str = "queued",
        stage: str = "queued",
        meta: Mapping[str, Any] | None = None,
    ) -> str:
        job_id = job_id or f"{turn_id or 'job'}-{uuid.uuid4().hex[:10]}"
        now = time.time()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO jobs
                    (id, turn_id, session_id, status, stage, progress, message,
                     error, meta_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 0, '', '', ?, ?, ?)
                """,
                (
                    job_id,
                    str(turn_id or ""),
                    str(session_id or ""),
                    status if status in STATUSES else "queued",
                    str(stage or "queued"),
                    json.dumps(dict(meta or {}), ensure_ascii=False),
                    now,
                    now,
                ),
            )
        return job_id

    def update(
        self,
        job_id: str,
        *,
        status: str | None = None,
        stage: str | None = None,
        progress: float | None = None,
        message: str | None = None,
        error: str | None = None,
        meta: Mapping[str, Any] | None = None,
    ) -> None:
        sets: list[str] = []
        values: list[Any] = []
        if status is not None:
            if status not in STATUSES:
                raise ValueError(f"invalid job status: {status}")
            sets.append("status = ?")
            values.append(status)
        if stage is not None:
            sets.append("stage = ?")
            values.append(str(stage))
        if progress is not None:
            sets.append("progress = ?")
            values.append(self._clamp_progress(progress))
        if message is not None:
            sets.append("message = ?")
            values.append(str(message))
        if error is not None:
            sets.append("error = ?")
            values.append(str(error))
        if meta is not None:
            sets.append("meta_json = ?")
            values.append(json.dumps(dict(meta), ensure_ascii=False))
        if not sets:
            return
        sets.append("updated_at = ?")
        values.append(time.time())
        values.append(job_id)
        with self._connection() as conn:
            cursor = conn.execute(
                f"UPDATE jobs SET {', '.join(sets)} WHERE id = ?",
                values,
            )
            if cursor.rowcount == 0:
                raise KeyError(f"job not found: {job_id}")

    def finish(
        self,
        job_id: str,
        *,
        message: str = "",
        meta: Mapping[str, Any] | None = None,
    ) -> None:
        self.update(
            job_id,
            status="done",
            stage="done",
            progress=1.0,
            message=message,
            error="",
            meta=meta,
        )

    def fail(
        self,
        job_id: str,
        error: str,
        *,
        status: str = "failed",
    ) -> None:
        self.update(job_id, status=status, error=str(error)[:1000])

    def cancel(self, job_id: str) -> None:
        self.fail(job_id, "cancelled", status="cancelled")

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row(row)

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 200))
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._row(row) for row in rows if row is not None]

    def recover_stale(self, older_than_s: float = 6 * 3600) -> int:
        """Mark queued/running rows from a killed process as interrupted."""
        cutoff = time.time() - max(0.0, float(older_than_s))
        with self._connection() as conn:
            cursor = conn.execute(
                """
                UPDATE jobs
                   SET status = 'interrupted',
                       error = 'app restarted before the job finished',
                       updated_at = ?
                 WHERE status IN ('queued', 'running') AND updated_at < ?
                """,
                (time.time(), cutoff),
            )
            return cursor.rowcount


__all__ = ["JobStore", "STATUSES"]
