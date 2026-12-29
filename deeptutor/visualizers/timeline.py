"""Deterministic historical timeline payload validation."""

from __future__ import annotations

import json
import math
import re
from typing import Any

MAX_STR = 240
_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _text(value: Any, limit: int = MAX_STR) -> str:
    return str(value or "").strip()[:limit]


def validate_timeline_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "timeline":
        return False, None, 'payload.kind must be "timeline"'

    raw_events = data.get("events")
    if not isinstance(raw_events, list) or not (1 <= len(raw_events) <= 24):
        return False, None, "events must be an array of 1..24 items"
    events: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw_events):
        if not isinstance(item, dict):
            return False, None, f"events[{index}] must be an object"
        label = _text(item.get("label"), 80)
        if not label:
            return False, None, f"events[{index}].label is required"
        start_raw = item.get("start_year", item.get("year"))
        if not _finite(start_raw):
            return False, None, f"events[{index}].start_year must be a number (negative = BCE)"
        start_year = int(round(float(start_raw)))
        end_raw = item.get("end_year")
        end_year = start_year
        if end_raw is not None:
            if not _finite(end_raw):
                return False, None, f"events[{index}].end_year must be a number"
            end_year = int(round(float(end_raw)))
            if end_year < start_year:
                return False, None, f"events[{index}].end_year must be >= start_year"
        if not start_year or not end_year:
            return False, None, "Historical dates have no year zero. Use -1 for 1 BCE and 1 for 1 CE."
        event_id = _text(item.get("id"), 40)
        if event_id and not _ID_RE.fullmatch(event_id):
            return False, None, f"events[{index}].id has unsafe characters"
        if not event_id:
            event_id = f"e{index + 1}"
        if event_id in seen_ids:
            return False, None, f"events[{index}].id duplicates {event_id!r}"
        seen_ids.add(event_id)
        importance_raw = item.get("importance", 2)
        if not _finite(importance_raw) or not (1 <= int(importance_raw) <= 3):
            return False, None, f"events[{index}].importance must be 1, 2 or 3"
        events.append({
            "id": event_id,
            "label": label,
            "start_year": start_year,
            "end_year": end_year,
            "description": _text(item.get("description"), 320),
            "category": _text(item.get("category"), 24),
            "importance": int(importance_raw),
        })
    events.sort(key=lambda event: (event["start_year"], event["end_year"], event["id"]))

    eras: list[dict[str, Any]] = []
    raw_eras = data.get("eras") or []
    if not isinstance(raw_eras, list) or len(raw_eras) > 8:
        return False, None, "eras must be an array of at most 8 ranges"
    for index, item in enumerate(raw_eras):
        if not isinstance(item, dict):
            return False, None, f"eras[{index}] must be an object"
        label = _text(item.get("label"), 80)
        if not label:
            return False, None, f"eras[{index}].label is required"
        start_raw = item.get("start_year")
        end_raw = item.get("end_year")
        if not _finite(start_raw) or not _finite(end_raw):
            return False, None, f"eras[{index}] needs numeric start_year and end_year"
        if not round(start_raw) or not round(end_raw):
            return False, None, "Historical eras cannot start or end in year zero."
        if int(round(float(end_raw))) < int(round(float(start_raw))):
            return False, None, f"eras[{index}].end_year must be >= start_year"
        eras.append({
            "label": label,
            "start_year": int(round(float(start_raw))),
            "end_year": int(round(float(end_raw))),
            "color": _text(item.get("color"), 24),
        })
    eras.sort(key=lambda era: (era["start_year"], era["end_year"]))

    orientation = str(data.get("orientation") or "horizontal").strip().lower()
    if orientation not in ("horizontal", "vertical"):
        return False, None, 'orientation must be "horizontal" or "vertical"'

    min_year = min(
        [event["start_year"] for event in events]
        + [era["start_year"] for era in eras]
    )
    max_year = max(
        [event["end_year"] for event in events]
        + [era["end_year"] for era in eras]
    )
    result = {
        "kind": "timeline",
        "title": _text(data.get("title"), 160),
        "caption": _text(data.get("caption")),
        "orientation": orientation,
        "events": events,
        "eras": eras,
        "computed": {
            "min_year": min_year,
            "max_year": max_year,
            "event_count": len(events),
        },
    }
    return True, result, ""


__all__ = ["validate_timeline_payload"]
