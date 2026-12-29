"""Presentation-only projection of indexing progress into user-facing stages."""

from __future__ import annotations

from deeptutor.knowledge.processing_timeline import (
    STALL_AFTER_SECONDS,
    build_processing_timeline,
)


def _statuses(timeline: dict) -> dict[str, str]:
    return {stage["id"]: stage["status"] for stage in timeline["stages"]}


def test_parsing_phase_marks_parse_running_and_index_pending() -> None:
    timeline = build_processing_timeline(
        run={
            "task_id": "task-1",
            "state": "running",
            "phase": "parsing",
            "current_document": "book.pdf",
            "last_progress_at": 100.0,
            "documents": {"book.pdf": {"status": "parsing"}},
        },
        progress={"stage": "processing_file", "message": "Parsing book.pdf", "total": 1, "current": 0},
        now=110.0,
    )
    assert timeline["state"] == "running"
    assert timeline["active"] is True
    assert _statuses(timeline) == {
        "save": "done",
        "parse": "running",
        "index": "pending",
        "ready": "pending",
    }
    assert timeline["stages"][1]["detail"] == "book.pdf"
    assert timeline["can_cancel"] is True
    assert timeline["files"] == [{"name": "book.pdf", "status": "parsing"}]


def test_embedding_phase_completes_parse_and_reports_batch_progress() -> None:
    timeline = build_processing_timeline(
        run={
            "task_id": "task-1",
            "state": "running",
            "phase": "embedding",
            "phase_current": 2,
            "phase_total": 5,
            "last_progress_at": 100.0,
        },
        progress={"stage": "processing_documents", "total": 1, "current": 0},
        now=101.0,
    )
    assert _statuses(timeline) == {
        "save": "done",
        "parse": "done",
        "index": "running",
        "ready": "pending",
    }
    assert timeline["stages"][2]["detail"] == "2/5"


def test_completed_and_partial_states_finish_all_stages() -> None:
    completed = build_processing_timeline(
        run={"state": "completed", "phase": "verifying", "usable_version": "version-2"},
        progress={"stage": "completed"},
    )
    assert completed["state"] == "completed"
    assert set(_statuses(completed).values()) == {"done"}
    assert completed["can_cancel"] is False

    partial = build_processing_timeline(
        run={"state": "partial", "phase": "verifying", "usable_version": "version-2"},
        progress={"stage": "completed"},
    )
    assert partial["state"] == "partial"
    assert partial["partial"] is True
    assert set(_statuses(partial).values()) == {"done"}
    assert "Some files" in partial["stages"][3]["detail"]


def test_failure_marks_the_stage_that_was_running() -> None:
    parse_failed = build_processing_timeline(
        run={"state": "failed", "phase": "parsing", "error": "parser failed"},
        progress={"stage": "error"},
    )
    assert _statuses(parse_failed) == {
        "save": "done",
        "parse": "failed",
        "index": "pending",
        "ready": "pending",
    }
    assert parse_failed["error"] == "parser failed"

    index_failed = build_processing_timeline(
        run={"state": "failed", "phase": "embedding", "error": "embedding failed"},
        progress={"stage": "error"},
    )
    assert _statuses(index_failed) == {
        "save": "done",
        "parse": "done",
        "index": "failed",
        "ready": "pending",
    }


def test_old_running_progress_warns_only_after_stall_threshold() -> None:
    run = {
        "task_id": "task-1",
        "state": "running",
        "phase": "parsing",
        "last_progress_at": 1000.0,
    }
    fresh = build_processing_timeline(run=run, now=1000.0 + STALL_AFTER_SECONDS - 1)
    assert fresh["warning"] == ""
    stalled = build_processing_timeline(run=run, now=1000.0 + STALL_AFTER_SECONDS)
    assert stalled["warning"] == "no_recent_progress"
    assert stalled["stalled_seconds"] == STALL_AFTER_SECONDS


def test_idle_and_cancelled_timelines_do_not_invent_work() -> None:
    idle = build_processing_timeline(run=None, progress={}, status="ready")
    assert idle["state"] == "idle"
    assert idle["active"] is False
    assert idle["stages"] == []

    cancelled = build_processing_timeline(
        run={"state": "cancelled", "phase": "embedding"},
        progress={"stage": "error"},
    )
    assert cancelled["state"] == "cancelled"
    assert _statuses(cancelled) == {
        "save": "done",
        "parse": "done",
        "index": "cancelled",
        "ready": "pending",
    }


def test_preflight_embedding_failure_points_at_index_not_parser() -> None:
    timeline = build_processing_timeline(
        run={
            "state": "failed",
            "phase": "preflight",
            "error_code": "embedding_failed",
            "error": "Embedding provider returned HTTP 400 InvalidSubscription",
        },
        progress={"stage": "error"},
    )
    assert _statuses(timeline) == {
        "save": "done",
        "parse": "skipped",
        "index": "failed",
        "ready": "pending",
    }
