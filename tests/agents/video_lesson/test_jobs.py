"""Durable video-lesson job journal: lifecycle, metadata, stale recovery."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import time

from deeptutor.agents.video_lesson.jobs import JobStore


def _store(root: Path) -> JobStore:
    return JobStore(root / "jobs.sqlite3")


def test_create_and_read_queued_job():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(Path(tmp))
        job_id = store.create(turn_id="turn-1", session_id="sess-1", meta={"question_id": "q1"})
        job = store.get(job_id)
        assert job is not None
        assert job["turn_id"] == "turn-1"
        assert job["session_id"] == "sess-1"
        assert job["status"] == "queued"
        assert job["progress"] == 0
        assert job["meta"] == {"question_id": "q1"}


def test_update_running_progress_and_message():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(Path(tmp))
        job_id = store.create(turn_id="turn-1")
        store.update(job_id, status="running", stage="generating", progress=0.4, message="writing")
        job = store.get(job_id)
        assert job is not None
        assert job["status"] == "running"
        assert job["stage"] == "generating"
        assert job["progress"] == 0.4
        assert job["message"] == "writing"


def test_finish_sets_done_and_meta():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(Path(tmp))
        job_id = store.create(turn_id="turn-1")
        store.finish(job_id, message="ok", meta={"duration_s": 42.5, "cache_hit": "miss"})
        job = store.get(job_id)
        assert job is not None
        assert job["status"] == "done"
        assert job["progress"] == 1.0
        assert job["error"] == ""
        assert job["meta"]["duration_s"] == 42.5


def test_fail_and_cancel():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(Path(tmp))
        failed = store.create(turn_id="turn-fail")
        store.fail(failed, "boom")
        assert store.get(failed)["status"] == "failed"  # type: ignore[index]
        assert store.get(failed)["error"] == "boom"  # type: ignore[index]

        cancelled = store.create(turn_id="turn-cancel")
        store.cancel(cancelled)
        assert store.get(cancelled)["status"] == "cancelled"  # type: ignore[index]


def test_recent_orders_by_updated_at():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(Path(tmp))
        first = store.create(turn_id="first")
        second = store.create(turn_id="second")
        time.sleep(0.01)
        store.update(first, stage="generating")
        recent = store.recent(limit=5)
        assert [item["id"] for item in recent][:2] == [first, second]


def test_recover_stale_marks_old_running_jobs_interrupted():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        store = _store(root)
        job_id = store.create(turn_id="stale")
        store.update(job_id, status="running", stage="generating")
        conn = sqlite3.connect(root / "jobs.sqlite3")
        try:
            conn.execute("UPDATE jobs SET updated_at = 0 WHERE id = ?", (job_id,))
            conn.commit()
        finally:
            conn.close()
        assert store.recover_stale(older_than_s=60) == 1
        job = store.get(job_id)
        assert job is not None
        assert job["status"] == "interrupted"
        assert "app restarted" in job["error"]


def test_recover_stale_leaves_fresh_running_jobs():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(Path(tmp))
        job_id = store.create(turn_id="fresh")
        store.update(job_id, status="running", stage="generating")
        assert store.recover_stale(older_than_s=3600) == 0
        assert store.get(job_id)["status"] == "running"  # type: ignore[index]


def test_invalid_status_is_rejected():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(Path(tmp))
        job_id = store.create(turn_id="turn-1")
        try:
            store.update(job_id, status="nonsense")
        except ValueError:
            pass
        else:
            raise AssertionError("invalid status must raise")


def test_progress_is_clamped():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(Path(tmp))
        job_id = store.create(turn_id="turn-1")
        store.update(job_id, progress=2.5)
        assert store.get(job_id)["progress"] == 1.0  # type: ignore[index]
        store.update(job_id, progress=-1)
        assert store.get(job_id)["progress"] == 0.0  # type: ignore[index]
