"""Local data retention and storage-usage accounting.

The desktop app keeps everything on the learner's machine: chat history, generated
video lessons, backups, logs and temporary read/job files.

Retention policy (2026-12-21):
* generated problem-solving courseware belongs to the user: no age/count-based
  deletion happens automatically, including in the default ``safe`` cleanup;
* ``storage_overview`` is read-only and reports the main storage buckets;
* ``cleanup_storage(scope="safe")`` only clears disposable temporary read/job
  files; deleting generated lessons/backups/chat events requires an explicit
  scope AND an explicit retention parameter supplied by the user;
* profiles, mistakes, practice records and settings are never touched;
* ``auto_prune_temp`` runs in the background at startup and only clears stale
  temporary directories older than the cutoff.

All functions accept an explicit ``home`` so tests and callers can point at a
sandbox directory instead of the real runtime home.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sqlite3
import time
from typing import Any

from deeptutor.runtime.home import get_runtime_home

#: Directories under ``data/`` that only hold disposable intermediate files.
_TEMP_DIRS = (
    ("read_jobs", Path("data") / "read_jobs"),
    ("read_streams", Path("data") / "read_streams"),
    ("debug_tail", Path("data") / "debug_tail"),
)


def _runtime_home(home: str | os.PathLike | None) -> Path:
    return Path(home) if home else Path(get_runtime_home())


def _path_size(path: Path) -> tuple[int, int]:
    """Return ``(bytes, files)`` below ``path``; missing paths are zero."""
    if not path.exists():
        return 0, 0
    if path.is_file():
        try:
            return path.stat().st_size, 1
        except OSError:
            return 0, 0
    total = 0
    files = 0
    for root, _dirs, names in os.walk(path):
        for name in names:
            try:
                st = os.stat(os.path.join(root, name))
            except OSError:
                continue
            total += st.st_size
            files += 1
    return total, files


def _video_lesson_root(home: Path) -> Path:
    return home / "data" / "user" / "workspace" / "chat" / "video_lesson"


def _lesson_dirs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    out: list[Path] = []
    for entry in root.iterdir():
        if entry.is_dir() and entry.name.startswith("turn_"):
            out.append(entry)
    return out


def storage_overview(home: str | os.PathLike | None = None) -> dict[str, Any]:
    """Credential-free storage summary for the settings page."""
    base = _runtime_home(home)
    data = base / "data"
    user = data / "user"
    video_root = _video_lesson_root(base)
    lessons = _lesson_dirs(video_root)
    video_bytes, video_files = _path_size(video_root)
    chat_db = user / "chat_history.db"
    logs = user / "logs"
    backups = base / "backups"
    knowledge_synced = base / "knowledge-synced"

    items = [
        {
            "key": "data",
            "label": "学习数据",
            "bytes": _path_size(data)[0],
            "path": str(data),
        },
        {
            "key": "video_lessons",
            "label": "生成课件",
            "bytes": video_bytes,
            "files": video_files,
            "count": len(lessons),
            "path": str(video_root),
        },
        {
            "key": "chat_history",
            "label": "对话数据库",
            "bytes": _path_size(chat_db)[0],
            "path": str(chat_db),
        },
        {
            "key": "logs",
            "label": "运行日志",
            "bytes": _path_size(logs)[0],
            "path": str(logs),
        },
        {
            "key": "backups",
            "label": "学习数据备份",
            "bytes": _path_size(backups)[0],
            "path": str(backups),
        },
        {
            "key": "knowledge_synced",
            "label": "旧知识快照",
            "bytes": _path_size(knowledge_synced)[0],
            "path": str(knowledge_synced),
        },
    ]
    total_bytes = _path_size(base)[0]
    return {
        "ok": True,
        "home": str(base),
        "total_bytes": total_bytes,
        "items": items,
        "video_lessons": {"count": len(lessons), "bytes": video_bytes},
        "chat_history": {"bytes": _path_size(chat_db)[0]},
    }


def _remove_path(path: Path, *, dry_run: bool) -> tuple[int, int]:
    """Delete a file/dir (or account it when dry-running). Returns (bytes, entries)."""
    size, files = _path_size(path)
    if dry_run:
        return size, max(1, files)
    try:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    except OSError:
        return 0, 0
    return size, 1


def _prune_temp(
    base: Path,
    *,
    days: int,
    dry_run: bool,
) -> tuple[int, int]:
    cutoff = time.time() - max(0, days) * 86400
    freed = 0
    removed = 0
    for _key, rel in _TEMP_DIRS:
        root = base / rel
        if not root.is_dir():
            continue
        # Old job/stream directories can contain nested batches; delete only
        # entries whose own mtime is stale so an in-flight job is untouched.
        try:
            entries = list(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.stat().st_mtime >= cutoff:
                    continue
            except OSError:
                continue
            size, count = _remove_path(entry, dry_run=dry_run)
            freed += size
            removed += count
    return freed, removed


def _prune_lessons(
    base: Path,
    *,
    keep: int,
    dry_run: bool,
) -> tuple[int, int]:
    root = _video_lesson_root(base)
    lessons = _lesson_dirs(root)

    def mtime(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    lessons.sort(key=mtime, reverse=True)
    freed = 0
    removed = 0
    for stale in lessons[max(0, keep) :]:
        size, count = _remove_path(stale, dry_run=dry_run)
        freed += size
        removed += count
    if keep == 0:
        # Deleting all generated lessons also clears the hidden exact-question
        # reuse cache, otherwise storage usage and "delete all" would disagree.
        cache = root / "_cache"
        if cache.is_dir():
            size, count = _remove_path(cache, dry_run=dry_run)
            freed += size
            removed += count
    return freed, removed


def _prune_backups(
    base: Path,
    *,
    keep: int,
    dry_run: bool,
) -> tuple[int, int]:
    root = base / "backups"
    if not root.is_dir():
        return 0, 0
    files = sorted(
        (p for p in root.glob("LinKey-backup-*.zip") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    freed = 0
    removed = 0
    for stale in files[max(0, keep) :]:
        size, count = _remove_path(stale, dry_run=dry_run)
        freed += size
        removed += count
    return freed, removed


def _prune_chat_events(
    base: Path,
    *,
    days: int,
    dry_run: bool,
) -> tuple[int, int, int]:
    """Trim old turn events while keeping sessions, messages and turns.

    Events are the trace/stream payloads behind old turns; keeping the session
    and message rows preserves conversation history and mistakes. Returns
    ``(freed_bytes, deleted_rows, before_bytes)``.
    """
    db_path = base / "data" / "user" / "chat_history.db"
    if not db_path.is_file():
        return 0, 0, 0
    before = db_path.stat().st_size
    cutoff = time.time() - max(1, days) * 86400
    deleted = 0
    try:
        conn = sqlite3.connect(str(db_path), timeout=10)
        try:
            has_events = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='turn_events'"
            ).fetchone()
            has_turns = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='turns'"
            ).fetchone()
            has_sessions = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
            ).fetchone()
            if not (has_events and has_turns and has_sessions):
                return 0, 0, before
            old_sessions = [
                row[0]
                for row in conn.execute(
                    "SELECT id FROM sessions WHERE COALESCE(updated_at, created_at) < ?",
                    (cutoff,),
                ).fetchall()
            ]
            if old_sessions:
                for i in range(0, len(old_sessions), 500):
                    chunk = old_sessions[i : i + 500]
                    marks = ",".join("?" * len(chunk))
                    turn_ids = [
                        row[0]
                        for row in conn.execute(
                            f"SELECT id FROM turns WHERE session_id IN ({marks})",
                            chunk,
                        ).fetchall()
                    ]
                    for j in range(0, len(turn_ids), 500):
                        tchunk = turn_ids[j : j + 500]
                        tmarks = ",".join("?" * len(tchunk))
                        count = conn.execute(
                            f"DELETE FROM turn_events WHERE turn_id IN ({tmarks})",
                            tchunk,
                        ).rowcount
                        deleted += max(0, int(count or 0))
                if not dry_run:
                    conn.commit()
            if deleted and not dry_run:
                conn.execute("VACUUM")
        finally:
            conn.close()
    except sqlite3.Error:
        return 0, 0, before
    if dry_run:
        # Estimate: events are the dominant payload; report before size as freed
        # potential only when rows would be deleted.
        return (before if deleted else 0), deleted, before
    after = db_path.stat().st_size
    return max(0, before - after), deleted, before


def cleanup_storage(
    home: str | os.PathLike | None = None,
    *,
    scope: str = "safe",
    keep_recent_lessons: int | None = None,
    keep_backups: int | None = None,
    temp_retention_days: int = 7,
    event_retention_days: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Clean disposable local data and return what would be/was freed.

    User-generated content is opt-in only: ``safe`` never touches generated
    lessons, backups or chat events. An explicit scope still needs an explicit
    retention value; omitting it leaves that category untouched.
    """
    base = _runtime_home(home)
    scope = str(scope or "safe").strip().lower()
    if scope not in {"safe", "all", "temp", "video_lessons", "chat_events", "backups"}:
        scope = "safe"
    do_temp = scope in {"safe", "temp", "all"}
    do_lessons = scope in {"video_lessons", "all"}
    do_backups = scope in {"backups", "all"}
    do_events = scope in {"chat_events", "all"}

    if keep_recent_lessons is not None:
        keep_recent_lessons = max(0, min(1000, int(keep_recent_lessons)))
    if keep_backups is not None:
        keep_backups = max(0, min(100, int(keep_backups)))
    temp_retention_days = max(0, min(3650, int(temp_retention_days)))
    if event_retention_days is not None:
        event_retention_days = max(1, min(3650, int(event_retention_days)))

    freed = 0
    removed: dict[str, Any] = {}
    skipped: list[str] = []
    if do_temp:
        bytes_, count = _prune_temp(base, days=temp_retention_days, dry_run=dry_run)
        freed += bytes_
        removed["temp"] = {"bytes": bytes_, "entries": count}
    if do_lessons:
        if keep_recent_lessons is None:
            skipped.append("video_lessons: retention not specified")
        else:
            bytes_, count = _prune_lessons(base, keep=keep_recent_lessons, dry_run=dry_run)
            freed += bytes_
            removed["video_lessons"] = {"bytes": bytes_, "entries": count}
    if do_backups:
        if keep_backups is None:
            skipped.append("backups: retention not specified")
        else:
            bytes_, count = _prune_backups(base, keep=keep_backups, dry_run=dry_run)
            freed += bytes_
            removed["backups"] = {"bytes": bytes_, "entries": count}
    if do_events:
        if event_retention_days is None:
            skipped.append("chat_events: retention not specified")
        else:
            bytes_, rows, before = _prune_chat_events(
                base, days=event_retention_days, dry_run=dry_run
            )
            freed += bytes_
            removed["chat_events"] = {
                "bytes": bytes_,
                "rows": rows,
                "db_before_bytes": before,
            }
    return {
        "ok": True,
        "scope": scope,
        "dry_run": dry_run,
        "freed_bytes": freed,
        "removed": removed,
        "skipped": skipped,
        "protected": ["video_lessons", "backups", "chat_events"],
    }


def auto_prune_temp(home: str | os.PathLike | None = None, *, days: int = 7) -> dict[str, Any]:
    """Startup-safe cleanup: only stale temporary read/job/debug files."""
    base = _runtime_home(home)
    freed, count = _prune_temp(base, days=days, dry_run=False)
    return {"ok": True, "freed_bytes": freed, "entries": count}


__all__ = ["auto_prune_temp", "cleanup_storage", "storage_overview"]
