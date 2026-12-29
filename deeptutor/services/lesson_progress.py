"""Local watch progress for micro-lessons / question lessons.

Only records "接触" facts (opened / watched seconds / completed), never
mastery: mastery stays in the K12 evidence ledger. Stored per child at
``<runtime home>/data/user/lesson_progress.json``:

```
{"children": {"default": {"<turn_id>": {
    "turn_id": "...", "card_id": "math-009",
    "opened_at": 0, "last_at": 0, "last_position_s": 0, "max_position_s": 0,
    "duration_s": 0, "plays": 1, "completed": false, "completed_at": 0
}}}}
```
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from deeptutor.runtime.home import get_runtime_home

_TURN_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_LOCK = threading.Lock()
#: Same lesson reopened within this window counts as one play session.
_PLAY_DEDUP_SECONDS = 120.0


def _path(home: str | os.PathLike | None = None) -> Path:
    return get_runtime_home(home) / "data" / "user" / "lesson_progress.json"


def _norm_child(child_id: Any) -> str:
    value = str(child_id or "").strip()[:80]
    return value or "default"


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _load(home: str | os.PathLike | None = None) -> dict[str, Any]:
    path = _path(home)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    children = raw.get("children")
    if not isinstance(children, dict):
        children = {}
    return {"children": children}


def _save(data: dict[str, Any], home: str | os.PathLike | None = None) -> None:
    path = _path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def list_progress(
    child_id: str = "default", *, home: str | os.PathLike | None = None
) -> dict[str, dict[str, Any]]:
    """All lesson progress records for one child, keyed by turn_id."""
    with _LOCK:
        data = _load(home)
    lessons = data["children"].get(_norm_child(child_id))
    if not isinstance(lessons, dict):
        return {}
    return {
        str(tid): dict(rec)
        for tid, rec in lessons.items()
        if isinstance(rec, dict)
    }


def record_progress(
    turn_id: str,
    payload: dict[str, Any] | None,
    *,
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    """Upsert watch progress for one lesson.

    ``action``: ``open`` (counts a play session), ``progress`` (default:
    update watched seconds), ``complete`` (mark completed now).
    Completion also triggers automatically when watched seconds reach
    ``min(45, max(8, 60% of duration))``; for lessons without a known
    duration the threshold is 30 seconds.
    """
    tid = str(turn_id or "").strip()
    if not _TURN_RE.fullmatch(tid):
        return {"ok": False, "error": "invalid lesson id"}
    body = payload if isinstance(payload, dict) else {}
    child_id = _norm_child(body.get("child_id"))
    card_id = str(body.get("card_id") or "").strip()[:80]
    action = str(body.get("action") or "progress").strip().lower()
    now = time.time()
    position_s = max(0.0, _as_float(body.get("position_s")))
    duration_s = max(0, _as_int(body.get("duration_s")))
    force_complete = action == "complete" or body.get("completed") is True

    with _LOCK:
        data = _load(home)
        children = data["children"]
        book = children.setdefault(child_id, {})
        if not isinstance(book, dict):
            book = {}
            children[child_id] = book
        old = book.get(tid)
        rec: dict[str, Any] = dict(old) if isinstance(old, dict) else {}
        opened_at = _as_float(rec.get("opened_at")) or now
        last_at = _as_float(rec.get("last_at"))
        plays = max(0, _as_int(rec.get("plays")))
        if action == "open" and (plays == 0 or now - last_at > _PLAY_DEDUP_SECONDS):
            plays += 1
        rec.update(
            {
                "turn_id": tid,
                "card_id": card_id or str(rec.get("card_id") or "")[:80],
                "opened_at": opened_at,
                "last_at": now,
                "last_position_s": round(position_s, 1),
                "max_position_s": round(
                    max(_as_float(rec.get("max_position_s")), position_s), 1
                ),
                "duration_s": duration_s or _as_int(rec.get("duration_s")),
                "plays": max(1, plays),
                "completed": bool(rec.get("completed") or False),
                "completed_at": _as_float(rec.get("completed_at")),
            }
        )
        if not rec["completed"]:
            if rec["duration_s"] > 0:
                threshold = min(max(rec["duration_s"] * 0.6, 8.0), 45.0)
            else:
                threshold = 30.0
            if force_complete or rec["max_position_s"] >= threshold:
                rec["completed"] = True
                rec["completed_at"] = now
        book[tid] = rec
        _save(data, home)
    return {"ok": True, "record": rec}


__all__ = ["list_progress", "record_progress"]
