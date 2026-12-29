"""Local storage overview and conservative retention cleanup."""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import time

from deeptutor.services.storage_maintenance import (
    auto_prune_temp,
    cleanup_storage,
    storage_overview,
)


def _age(path: Path, days: float) -> None:
    stamp = time.time() - days * 86400
    os.utime(path, (stamp, stamp))


def _seed_home(base: Path) -> dict[str, Path]:
    data = base / "data"
    tmp_job = data / "read_jobs" / "old-job"
    tmp_job.mkdir(parents=True)
    (tmp_job / "page.json").write_text("{}", encoding="utf-8")
    _age(tmp_job, 20)
    fresh_job = data / "read_jobs" / "fresh-job"
    fresh_job.mkdir(parents=True)
    (fresh_job / "page.json").write_text("{}", encoding="utf-8")

    video = data / "user" / "workspace" / "chat" / "video_lesson"
    video.mkdir(parents=True)
    lessons = []
    for i in range(7):
        lesson = video / f"turn_{i}"
        lesson.mkdir()
        (lesson / "lesson.html").write_text("x" * 100, encoding="utf-8")
        _age(lesson, 10 - i)  # turn_6 is newest
        lessons.append(lesson)
    cache = video / "_cache" / "reuse-key"
    cache.mkdir(parents=True)
    (cache / "lesson.html").write_text("cached" * 20, encoding="utf-8")

    backups = base / "backups"
    backups.mkdir()
    backup_files = []
    for i in range(4):
        f = backups / f"LinKey-backup-2026120{i}-000000.zip"
        f.write_text("zip", encoding="utf-8")
        _age(f, 10 - i)
        backup_files.append(f)

    db = data / "user" / "chat_history.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE sessions (id TEXT PRIMARY KEY, updated_at REAL, created_at REAL);
        CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, content TEXT);
        CREATE TABLE turns (id TEXT PRIMARY KEY, session_id TEXT);
        CREATE TABLE turn_events (id INTEGER PRIMARY KEY, turn_id TEXT, payload TEXT);
        """
    )
    old_ts = time.time() - 60 * 86400
    new_ts = time.time() - 1 * 86400
    conn.executemany(
        "INSERT INTO sessions VALUES (?, ?, ?)",
        [("old", old_ts, old_ts), ("new", new_ts, new_ts)],
    )
    conn.executemany("INSERT INTO messages VALUES (?, ?, ?)", [(1, "old", "q"), (2, "new", "q")])
    conn.executemany("INSERT INTO turns VALUES (?, ?)", [("t-old", "old"), ("t-new", "new")])
    conn.executemany(
        "INSERT INTO turn_events VALUES (?, ?, ?)",
        [(1, "t-old", "x" * 2000), (2, "t-new", "y" * 2000)],
    )
    conn.commit()
    conn.close()
    return {
        "old_job": tmp_job,
        "fresh_job": fresh_job,
        "lessons": lessons,
        "backups": backup_files,
        "db": db,
    }


def test_storage_overview_reports_buckets(tmp_path: Path) -> None:
    paths = _seed_home(tmp_path)
    info = storage_overview(tmp_path)
    assert info["ok"] is True
    assert info["video_lessons"]["count"] == 7
    assert info["video_lessons"]["bytes"] >= 700
    assert info["chat_history"]["bytes"] > 0
    assert info["total_bytes"] > 0
    keys = {item["key"] for item in info["items"]}
    assert {"data", "video_lessons", "chat_history", "logs", "backups"} <= keys


def test_cleanup_storage_dry_run_changes_nothing(tmp_path: Path) -> None:
    paths = _seed_home(tmp_path)
    report = cleanup_storage(
        tmp_path,
        scope="safe",
        keep_recent_lessons=2,
        keep_backups=1,
        event_retention_days=30,
        dry_run=True,
    )
    assert report["ok"] is True and report["dry_run"] is True
    assert report["freed_bytes"] > 0
    assert all(path.exists() for path in paths["lessons"])
    assert all(path.exists() for path in paths["backups"])
    assert paths["old_job"].exists()


def test_safe_cleanup_only_removes_temp_and_preserves_user_content(tmp_path: Path) -> None:
    paths = _seed_home(tmp_path)
    report = cleanup_storage(
        tmp_path,
        scope="safe",
        keep_recent_lessons=2,
        keep_backups=1,
        temp_retention_days=7,
        event_retention_days=30,
    )
    assert report["ok"] is True and report["freed_bytes"] > 0
    assert not paths["old_job"].exists()
    assert paths["fresh_job"].exists()
    # Generated lessons, backups and chat events are user-controlled: safe
    # cleanup must not trim them even when retention arguments are supplied.
    assert all(path.exists() for path in paths["lessons"])
    assert all(path.exists() for path in paths["backups"])
    conn = sqlite3.connect(paths["db"])
    try:
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 2
        events = sorted(row[0] for row in conn.execute("SELECT turn_id FROM turn_events").fetchall())
        assert events == ["t-new", "t-old"]
    finally:
        conn.close()


def test_explicit_cleanup_respects_caller_retention(tmp_path: Path) -> None:
    paths = _seed_home(tmp_path)
    # Explicit video lesson cleanup without a count is a no-op.
    noop = cleanup_storage(tmp_path, scope="video_lessons")
    assert noop["removed"] == {} and all(path.exists() for path in paths["lessons"])
    # Explicit requests with a retention value perform only the requested trim.
    report = cleanup_storage(tmp_path, scope="video_lessons", keep_recent_lessons=2)
    assert report["ok"] is True and report["freed_bytes"] > 0
    assert paths["lessons"][-1].exists() and paths["lessons"][-2].exists()
    assert not paths["lessons"][0].exists()
    cache = tmp_path / "data" / "user" / "workspace" / "chat" / "video_lesson" / "_cache"
    assert cache.is_dir()
    assert all(path.exists() for path in paths["backups"])
    backups = cleanup_storage(tmp_path, scope="backups", keep_backups=1)
    assert backups["freed_bytes"] > 0 and paths["backups"][-1].exists() and not paths["backups"][0].exists()
    events = cleanup_storage(tmp_path, scope="chat_events", event_retention_days=30)
    assert events["ok"] is True
    conn = sqlite3.connect(paths["db"])
    try:
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 2
        rows = [row[0] for row in conn.execute("SELECT turn_id FROM turn_events").fetchall()]
        assert rows == ["t-new"]
    finally:
        conn.close()
    cleared = cleanup_storage(tmp_path, scope="video_lessons", keep_recent_lessons=0)
    assert cleared["freed_bytes"] > 0
    assert not any(path.exists() for path in paths["lessons"])
    assert not cache.exists()


def test_auto_prune_temp_only_touches_stale_temp(tmp_path: Path) -> None:
    paths = _seed_home(tmp_path)
    report = auto_prune_temp(tmp_path, days=7)
    assert report["entries"] >= 1
    assert not paths["old_job"].exists()
    assert paths["fresh_job"].exists()
    assert all(path.exists() for path in paths["lessons"])
    assert paths["db"].exists()
