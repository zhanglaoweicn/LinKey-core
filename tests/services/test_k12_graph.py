"""Local knowledge-graph adapter used by mistake ingestion and prerequisite events."""

from __future__ import annotations

from deeptutor.services.k12_graph import (
    anchor_knowledge_points,
    maybe_emit_prereq_gap_event,
    prereq_gap_event,
)


def test_anchor_uses_local_card_title() -> None:
    points = anchor_knowledge_points("铁块浸没水中排开 200 立方厘米水，求浮力")
    assert points and "浮力" in points[0]


def test_prereq_gap_event_uses_local_reviewed_edge() -> None:
    event = prereq_gap_event(
        "kid-a", "调查周边环境中的生物时应该怎样做？", []
    )
    assert event is not None
    assert event["type"] == "k12.prereq_gap"
    assert event["card_id"] == "biology-002"
    assert event["prereqs"]
    assert event["prereqs"][0]["id"] == "biology-001"


def test_prereq_gap_event_emits_into_k12_study_events(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    event = maybe_emit_prereq_gap_event(
        "kid-a", "光合作用需要哪些条件？", []
    )
    assert event is not None and event["prereqs"]
    from deeptutor.services.k12_study import store as k12_store

    with k12_store.connect(tmp_path) as conn:
        rows = conn.execute(
            "SELECT child_id, kind, node_id, payload_json FROM events"
        ).fetchall()
    assert rows
    assert rows[0]["kind"] == "k12.prereq_gap"
    assert rows[0]["child_id"] == "kid-a"
    assert "biology-016" in rows[0]["node_id"] or "biology-016" in rows[0]["payload_json"]
