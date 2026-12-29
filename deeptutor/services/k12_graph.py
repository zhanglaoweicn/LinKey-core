"""Local knowledge-graph adapter for the mistake/K12 diagnostic loop.

The optional external ``deeptutor.k12_kg`` package is not bundled in LinKey.
This adapter keeps the existing mistake payloads and prerequisite-gap events
working against the local knowledge cards + ``knowledge/kgraph`` files, and
fails open on every path so mistake ingestion is never blocked.
"""

from __future__ import annotations

from contextlib import closing
import time
from typing import Any

from deeptutor.services.k12_study import store as _k12_store
from deeptutor.services.knowledge_cards.runtime_context import align_card_id
from deeptutor.services.knowledge_cards.store import get_card


def anchor_knowledge_points(question_text: str, subject: str = "") -> list[str]:
    """Return a stable local knowledge-point label for a question, if matched."""
    try:
        card_id = align_card_id(question_text, subject)
        if not card_id:
            return []
        card = get_card(card_id) or {}
        title = str(card.get("title") or "").strip()
        return [title] if title else []
    except Exception:  # noqa: BLE001 — anchoring is best-effort
        return []


def _prereq_rows(card_id: str, card: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        from deeptutor.services import curriculum_context as cc

        for row in cc.prerequisites_of(
            card_id, depth=2, include_unreviewed=False
        ) or []:
            if not isinstance(row, dict):
                continue
            rid = str(row.get("id") or "").strip()
            if not rid or rid in seen:
                continue
            seen.add(rid)
            rows.append({
                "id": rid,
                "name": str(row.get("name") or rid),
                "relation": "prerequisite",
                "strength": str(row.get("strength") or ""),
                "depth": int(row.get("depth") or 1),
            })
    except Exception:  # noqa: BLE001 — graph context may be unavailable
        rows = []
    if rows:
        return rows[:6]
    # Fallback to the curated card's own prerequisite ids.
    for raw in card.get("prerequisites") or []:
        rid = str(raw.get("id") if isinstance(raw, dict) else raw or "").strip()
        if not rid or rid in seen:
            continue
        seen.add(rid)
        prereq_card = get_card(rid) or {}
        name = str(
            (raw.get("title") if isinstance(raw, dict) else "")
            or prereq_card.get("title")
            or rid
        ).strip()
        rows.append({
            "id": rid,
            "name": name,
            "relation": "prerequisite",
            "strength": "",
            "depth": 1,
        })
        if len(rows) >= 6:
            break
    return rows


def prereq_gap_event(
    child_id: str,
    question_text: str,
    knowledge_points: list[str] | None = None,
) -> dict[str, Any] | None:
    """Build a ``k12.prereq_gap`` payload when the matched card has prerequisites."""
    try:
        card_id = align_card_id(question_text)
        if not card_id and knowledge_points:
            first = str(knowledge_points[0] or "").strip()
            if first and get_card(first) is not None:
                card_id = first
        if not card_id:
            return None
        card = get_card(card_id) or {}
        prereqs = _prereq_rows(card_id, card)
        if not prereqs:
            return None
        return {
            "type": "k12.prereq_gap",
            "child_id": str(child_id or "default").strip() or "default",
            "question_text": str(question_text or "")[:200],
            "card_id": card_id,
            "card_title": str(card.get("title") or ""),
            "prereqs": prereqs,
            "created_at": time.time(),
        }
    except Exception:  # noqa: BLE001 — diagnostic event is best-effort
        return None


def emit_k12_event(event: dict[str, Any] | None) -> bool:
    """Persist a K12 diagnostic event in the local study events table."""
    if not isinstance(event, dict) or not event:
        return False
    try:
        child_id = str(event.get("child_id") or "default").strip() or "default"
        kind = str(event.get("type") or "k12.event").strip()[:60]
        node_id = str(event.get("card_id") or "").strip()[:120]
        with closing(_k12_store.connect()) as conn:
            conn.execute(
                """INSERT INTO events
                   (session_id, child_id, kind, node_id, subject, payload_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    "",
                    child_id,
                    kind,
                    node_id,
                    "",
                    _k12_store.json_dumps(event),
                    time.time(),
                ),
            )
            conn.commit()
        return True
    except Exception:  # noqa: BLE001 — event logging never blocks mistakes
        return False


def maybe_emit_prereq_gap_event(
    child_id: str,
    question_text: str,
    knowledge_points: list[str] | None = None,
) -> dict[str, Any] | None:
    event = prereq_gap_event(child_id, question_text, knowledge_points)
    if event is not None:
        emit_k12_event(event)
    return event


__all__ = [
    "anchor_knowledge_points",
    "emit_k12_event",
    "maybe_emit_prereq_gap_event",
    "prereq_gap_event",
]
