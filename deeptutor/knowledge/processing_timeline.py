"""Projection of local indexing progress into user-facing stages.

The durable indexing journal and progress snapshot already carry the truth;
this module only turns them into four stable steps for the UI. It performs no
state transitions and never starts or retries work.
"""

from __future__ import annotations

from datetime import datetime
import time
from typing import Any

STALL_AFTER_SECONDS = 20 * 60


def _number(value: Any) -> int | float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    return None


def _stage(stage_id: str, status: str, detail: str = "") -> dict[str, Any]:
    return {"id": stage_id, "status": status, "detail": detail}


def _progress_detail(progress: dict[str, Any]) -> str:
    message = progress.get("message_key") or progress.get("message")
    if not isinstance(message, str):
        return ""
    params = progress.get("message_params")
    if isinstance(params, dict):
        for key, value in params.items():
            message = message.replace("{{" + str(key) + "}}", str(value))
    return message.strip()


def _progress_timestamp(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _run_document_rows(run: dict[str, Any]) -> list[dict[str, Any]]:
    documents = run.get("documents")
    if not isinstance(documents, dict):
        return []
    rows: list[dict[str, Any]] = []
    for name in sorted(documents):
        doc = documents.get(name)
        if not isinstance(doc, dict):
            continue
        row: dict[str, Any] = {"name": str(name), "status": str(doc.get("status") or "unknown")}
        for key in ("reason", "detail"):
            value = doc.get(key)
            if value:
                row[key] = str(value)
        rows.append(row)
    return rows


def build_processing_timeline(
    *,
    run: dict[str, Any] | None = None,
    progress: dict[str, Any] | None = None,
    status: str = "",
    now: float | None = None,
) -> dict[str, Any]:
    """Combine the durable run with the latest progress snapshot.

    Returns an ``idle`` object when neither source contains work, so callers
    can render nothing instead of a fake progress screen.
    """
    run = run if isinstance(run, dict) else None
    progress = progress if isinstance(progress, dict) else {}
    now = time.time() if now is None else float(now)
    run_state = str((run or {}).get("state") or "").lower()
    phase = str((run or {}).get("phase") or "").lower()
    progress_stage = str(progress.get("stage") or "").lower()
    status = str(status or "").lower()

    run_terminal = run_state in {"completed", "failed", "cancelled", "interrupted", "partial"}
    progress_live = progress_stage in {
        "initializing",
        "starting",
        "processing_documents",
        "processing_file",
    }
    active = run_state == "running" or (not run_terminal and progress_live)
    failed = run_state == "failed" or (
        not run_terminal and (progress_stage == "error" or status == "error")
    )
    cancelled = run_state == "cancelled"
    interrupted = run_state == "interrupted"
    partial = run_state == "partial"
    completed = run_state == "completed" or (
        not run_terminal and progress_stage == "completed"
    )

    if not (active or failed or cancelled or interrupted or partial or completed):
        return {"state": "idle", "active": False, "stages": [], "files": []}

    state = (
        "running"
        if active
        else "failed"
        if failed
        else "cancelled"
        if cancelled
        else "interrupted"
        if interrupted
        else "partial"
        if partial
        else "completed"
    )

    message = _progress_detail(progress)
    current_doc = str((run or {}).get("current_document") or progress.get("file_name") or "")
    total_docs = _number(progress.get("total"))
    current = _number(progress.get("current"))
    progress_percent = _number(progress.get("progress_percent") or progress.get("percent"))
    if progress_percent is None and total_docs and current is not None:
        progress_percent = round(float(current) / float(total_docs) * 100)
    if progress_percent is not None:
        progress_percent = max(0, min(100, int(progress_percent)))

    save = _stage(
        "save",
        "pending",
        f"{total_docs} file(s)" if total_docs else "",
    )
    parse = _stage("parse", "pending")
    index = _stage("index", "pending")
    ready = _stage("ready", "pending")

    if active:
        save["status"] = "done"
        if phase in ("", "preflight", "parsing"):
            parse["status"] = "running"
            parse["detail"] = current_doc or message
        else:
            parse["status"] = "done"
        if phase in ("embedding", "verifying"):
            index["status"] = "running"
            phase_current = _number((run or {}).get("phase_current"))
            phase_total = _number((run or {}).get("phase_total"))
            if phase_current is not None and phase_total:
                index["detail"] = f"{int(phase_current)}/{int(phase_total)}"
            elif message:
                index["detail"] = message
            elif phase == "verifying":
                index["detail"] = "Verifying the published index"
        elif phase == "parsing":
            index["status"] = "pending"
        if not parse["detail"] and message and parse["status"] == "running":
            parse["detail"] = message
    elif completed or partial:
        for item in (save, parse, index, ready):
            item["status"] = "done"
        if partial:
            ready["detail"] = "Some files could not be indexed; the rest are searchable."
    elif failed or interrupted or cancelled:
        save["status"] = "done"
        failed_stage = "parse"
        error_text = str((run or {}).get("error") or progress.get("error") or message or "")
        error_code = str((run or {}).get("error_code") or progress.get("error_code") or "")
        lowered = f"{error_code} {error_text}".casefold()
        if phase in ("embedding", "verifying"):
            failed_stage = "index"
            parse["status"] = "done"
        elif phase in ("", "preflight"):
            if error_code == "embedding_failed" or any(
                token in lowered for token in ("embedding", "vector", "subscription")
            ):
                failed_stage = "index"
            else:
                failed_stage = "parse"
        elif phase == "parsing":
            failed_stage = "parse"
        else:
            if any(token in lowered for token in ("embedding", "vector", "index")):
                failed_stage = "index"
                parse["status"] = "done"
        terminal = "failed" if failed or interrupted else "cancelled"
        if failed_stage == "index" and phase in ("", "preflight"):
            # Embedding connectivity is checked before parsing starts; make
            # the failed step point at the index stage rather than claiming
            # the document parser failed.
            parse["status"] = "skipped"
            parse["detail"] = "Skipped because the embedding check failed before parsing."
            index["status"] = terminal
        elif failed_stage == "parse":
            parse["status"] = terminal
        else:
            index["status"] = terminal

    warning = ""
    stalled_seconds = 0.0
    if active:
        last_progress = _number((run or {}).get("last_progress_at"))
        if last_progress is None:
            last_progress = _progress_timestamp(progress.get("timestamp"))
        if last_progress is not None:
            stalled_seconds = max(0.0, now - float(last_progress))
            if stalled_seconds >= STALL_AFTER_SECONDS:
                warning = "no_recent_progress"
    error = str((run or {}).get("error") or progress.get("error") or "").strip()
    if not error and failed:
        error = message or "Processing failed."

    task_id = str((run or {}).get("task_id") or progress.get("task_id") or "")
    return {
        "state": state,
        "active": active,
        "partial": partial,
        "task_id": task_id,
        "action": str((run or {}).get("action") or ""),
        "phase": phase,
        "phase_current": _number((run or {}).get("phase_current")),
        "phase_total": _number((run or {}).get("phase_total")),
        "progress_percent": progress_percent,
        "current_document": current_doc,
        "message": message,
        "error": error,
        "error_code": str((run or {}).get("error_code") or progress.get("error_code") or ""),
        "cancel_requested": bool(
            (run or {}).get("cancel_requested") or progress.get("cancel_requested")
        ),
        "can_cancel": bool(active and task_id and not (run or {}).get("cancel_requested")),
        "warning": warning,
        "stalled_seconds": int(stalled_seconds) if warning else 0,
        "started_at": (run or {}).get("started_at"),
        "finished_at": (run or {}).get("finished_at"),
        "last_progress_at": (run or {}).get("last_progress_at"),
        "stages": [save, parse, index, ready],
        "files": _run_document_rows(run or {}),
    }


__all__ = ["STALL_AFTER_SECONDS", "build_processing_timeline"]
