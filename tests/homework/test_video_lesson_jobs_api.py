"""Read-only video-lesson job journal endpoint.

Covers: route ordering, empty/missing journal, recent ordering, status filter,
invalid status, and the response projection (no meta_json / no session_id).
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import tempfile

from deeptutor.agents.video_lesson.jobs import JobStore
from deeptutor.api.routers.homework import list_video_lesson_jobs, router


def _home(root: Path) -> Path:
    home = root / "home"
    jobs = home / "data" / "user" / "workspace" / "chat" / "video_lesson" / "jobs.sqlite3"
    jobs.parent.mkdir(parents=True, exist_ok=True)
    return home


def _call(**kwargs):
    return asyncio.run(list_video_lesson_jobs(**kwargs))


def test_jobs_route_is_declared_before_turn_id():
    paths = [getattr(route, "path", "") for route in router.routes]
    jobs = paths.index("/homework/video-lessons/jobs")
    detail = paths.index("/homework/video-lessons/{turn_id}")
    assert jobs < detail


def test_stats_route_is_declared_before_turn_id():
    paths = [getattr(route, "path", "") for route in router.routes]
    stats = paths.index("/homework/video-lessons/stats")
    detail = paths.index("/homework/video-lessons/{turn_id}")
    assert stats < detail


def test_missing_journal_returns_empty_without_creating_it():
    with tempfile.TemporaryDirectory() as tmp:
        home = _home(Path(tmp))
        old = os.environ.get("DEEPTUTOR_HOME")
        os.environ["DEEPTUTOR_HOME"] = str(home)
        try:
            result = _call(limit=5)
        finally:
            if old is None:
                os.environ.pop("DEEPTUTOR_HOME", None)
            else:
                os.environ["DEEPTUTOR_HOME"] = old
        assert result == {"ok": True, "jobs": []}
        db = home / "data" / "user" / "workspace" / "chat" / "video_lesson" / "jobs.sqlite3"
        assert not db.exists()


def test_recent_jobs_are_projected_and_ordered():
    with tempfile.TemporaryDirectory() as tmp:
        home = _home(Path(tmp))
        store = JobStore(
            home / "data" / "user" / "workspace" / "chat" / "video_lesson" / "jobs.sqlite3"
        )
        first = store.create(turn_id="turn-a", session_id="sess-a")
        second = store.create(turn_id="turn-b", session_id="sess-b")
        store.finish(first, meta={"duration_s": 12.5, "cache_hit": "miss"})
        store.fail(second, "boom")
        old = os.environ.get("DEEPTUTOR_HOME")
        os.environ["DEEPTUTOR_HOME"] = str(home)
        try:
            result = _call(limit=5)
        finally:
            if old is None:
                os.environ.pop("DEEPTUTOR_HOME", None)
            else:
                os.environ["DEEPTUTOR_HOME"] = old

        assert result["ok"] is True
        jobs = result["jobs"]
        assert [job["id"] for job in jobs] == [second, first]
        done = jobs[1]
        assert done["status"] == "done"
        assert done["progress"] == 1.0
        assert done["duration_s"] == 12.5
        assert done["meta"] == {"duration_s": 12.5, "cache_hit": "miss"}
        assert "meta_json" not in done
        assert "session_id" not in done  # 不把会话标识暴露给页面


def test_status_filter_and_invalid_status():
    with tempfile.TemporaryDirectory() as tmp:
        home = _home(Path(tmp))
        store = JobStore(
            home / "data" / "user" / "workspace" / "chat" / "video_lesson" / "jobs.sqlite3"
        )
        ok = store.create(turn_id="ok")
        store.finish(ok)
        bad = store.create(turn_id="bad")
        store.fail(bad, "nope")
        old = os.environ.get("DEEPTUTOR_HOME")
        os.environ["DEEPTUTOR_HOME"] = str(home)
        try:
            failed = _call(limit=5, status="failed")
            invalid = _call(status="nonsense")
        finally:
            if old is None:
                os.environ.pop("DEEPTUTOR_HOME", None)
            else:
                os.environ["DEEPTUTOR_HOME"] = old

        assert [job["id"] for job in failed["jobs"]] == [bad]
        assert invalid["ok"] is False
        assert invalid["jobs"] == []
