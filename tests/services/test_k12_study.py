"""Regression tests for the K12 study closure services.

Covers course profiles (题构/判分/证据门槛), node-level evidence & L0-L4 mastery,
structured daily sessions, and the self-contained daily report HTML.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from deeptutor.services.k12_study import course_profiles, evidence, report, sessions


def test_course_profile_presets_and_advisory_default(tmp_path):
    math = course_profiles.resolve_course_profile("math", home=tmp_path)
    assert math["profile_status"] == "active"
    assert math["authorization"] == "authoritative"
    assert math["default_assessment_blueprint"]["total"] == 10
    assert math["default_assessment_blueprint"]["mix"] == {
        "objective": 6,
        "short_answer": 3,
        "proof": 1,
    }
    assert "proof" in math["evidence_requirements"]["manual_confirm_modes"]

    unknown = course_profiles.resolve_course_profile("astronomy", home=tmp_path)
    assert unknown["profile_status"] == "needs_confirmation"
    assert unknown["authorization"] == "advisory"
    assert unknown["default_assessment_blueprint"]["total"] == 10

    chinese = course_profiles.resolve_course_profile("语文", home=tmp_path)
    assert chinese["subject"] == "chinese"
    assert chinese["authorization"] == "advisory"


def test_course_profile_update_validates_and_persists(tmp_path):
    with pytest.raises(course_profiles.CourseProfileError):
        course_profiles.update_course_profile(
            "english",
            {"default_assessment_blueprint": {"total": 10, "mix": {"objective": 4}}},
            home=tmp_path,
        )

    updated = course_profiles.update_course_profile(
        "english",
        {"profile_status": "active"},
        home=tmp_path,
    )
    assert updated["authorization"] == "authoritative"
    # A fresh resolve reads the override file, not just the in-memory value.
    again = course_profiles.resolve_course_profile("english", home=tmp_path)
    assert again["profile_status"] == "active"
    saved = json.loads(
        (tmp_path / "data" / "user" / "settings" / "course_profiles.json").read_text(
            encoding="utf-8"
        )
    )
    assert "english" in saved["profiles"]


def test_evidence_mastery_state_machine_and_gates(tmp_path):
    base = {"child_id": "child-a", "node_id": "math-001", "subject": "math"}

    activity = evidence.record_evidence({**base, "evidence_type": "activity"}, home=tmp_path)
    assert activity["counted"] is False
    assert activity["node"]["mastery_level"] == 1
    assert activity["node"]["evidence_state"] == "activity"

    for _ in range(3):
        result = evidence.record_evidence(
            {**base, "evidence_type": "retrieval", "result": "correct"},
            home=tmp_path,
        )
    assert result["node"]["mastery_level"] == 2
    assert result["node"]["evidence_state"] == "pending_retest"

    # A hinted record does not satisfy the independent retest gate.
    hinted = evidence.record_evidence(
        {**base, "evidence_type": "retrieval", "result": "correct", "hints_level": 3},
        home=tmp_path,
    )
    assert hinted["counted"] is True
    assert hinted["node"]["mastery_level"] == 2

    for _ in range(2):
        result = evidence.record_evidence(
            {**base, "evidence_type": "retrieval", "result": "correct"},
            home=tmp_path,
        )
    assert result["node"]["mastery_level"] == 2
    result = evidence.record_evidence(
        {**base, "evidence_type": "explanation", "result": "passed", "retell_passed": True},
        home=tmp_path,
    )
    assert result["node"]["mastery_level"] == 3
    assert result["node"]["evidence_state"] == "verified"

    # Delayed retest failure drops L3 to L2, keeps the historical records.
    result = evidence.record_evidence(
        {**base, "evidence_type": "delayed_retest", "result": "incorrect"},
        home=tmp_path,
    )
    assert result["node"]["mastery_level"] == 2
    assert result["node"]["evidence_state"] == "pending_retest"

    result = evidence.record_evidence(
        {**base, "evidence_type": "transfer", "result": "passed"},
        home=tmp_path,
    )
    assert result["node"]["mastery_level"] == 4
    assert result["node"]["evidence_state"] == "verified"

    # L4 is not automatically downgraded by a later failed delayed retest.
    result = evidence.record_evidence(
        {**base, "evidence_type": "delayed_retest", "result": "incorrect"},
        home=tmp_path,
    )
    assert result["node"]["mastery_level"] == 4


def test_self_reported_records_only_touch_l1(tmp_path):
    base = {"child_id": "child-self", "node_id": "math-003", "subject": "math"}
    for _ in range(5):
        result = evidence.record_evidence(
            {
                **base,
                "evidence_type": "retrieval",
                "result": "correct",
                "self_reported": True,
            },
            home=tmp_path,
        )
        assert result["counted"] is False
        assert result["self_reported"] is True
    explanation = evidence.record_evidence(
        {
            **base,
            "evidence_type": "explanation",
            "result": "passed",
            "retell_passed": True,
            "self_reported": True,
        },
        home=tmp_path,
    )
    assert explanation["counted"] is False
    assert explanation["node"]["mastery_level"] == 1
    assert explanation["node"]["evidence_state"] == "activity"


def test_report_stats_exclude_self_reported_answers():
    stats = report._event_answer_stats(
        [
            {
                "kind": "answer",
                "payload": {"correct": True, "hints_level": 0, "self_reported": True},
            },
            {
                "kind": "answer",
                "payload": {"correct": True, "hints_level": 0},
            },
        ]
    )
    assert stats["answers"] == 2
    assert stats["self_reported_answers"] == 1
    assert stats["independent_correct"] == 1
    assert stats["correct"] == 1


def test_evidence_manual_confirmation_and_advisory_courses(tmp_path):
    base = {"child_id": "child-b", "node_id": "math-002", "subject": "math"}
    unconfirmed = evidence.record_evidence(
        {
            **base,
            "evidence_type": "retrieval",
            "result": "correct",
            "assessment_mode": "proof",
            "manual_confirmed": False,
        },
        home=tmp_path,
    )
    assert unconfirmed["counted"] is False
    assert unconfirmed["manual_confirmation_required"] is True
    assert unconfirmed["node"] is None

    confirmed = evidence.record_evidence(
        {
            **base,
            "evidence_type": "retrieval",
            "result": "correct",
            "assessment_mode": "proof",
            "manual_confirmed": True,
        },
        home=tmp_path,
    )
    assert confirmed["counted"] is True
    assert confirmed["node"]["mastery_level"] == 1

    advisory = evidence.record_evidence(
        {
            "child_id": "child-b",
            "node_id": "chinese-001",
            "subject": "chinese",
            "evidence_type": "retrieval",
            "result": "correct",
        },
        home=tmp_path,
    )
    assert advisory["advisory"] is True
    assert advisory["counted"] is False
    assert advisory["node"] is None


def test_daily_session_lifecycle_events_and_resume(tmp_path):
    session = sessions.create_session(
        {
            "child_id": "child-c",
            "mode": "full",
            "subject": "math",
            "node_id": "math-001",
            "node_title": "一元一次方程",
            "budget_min": 50,
        },
        home=tmp_path,
    )
    assert session["status"] == "active"
    assert session["stage"] == "warmup"
    assert session["next_step"]["stage"] == "warmup"

    sessions.log_event(
        session["id"],
        {
            "kind": "answer",
            "payload": {
                "question": "2x=4",
                "correct": True,
                "hint_level": 0,
                "seconds": 55,
            },
        },
        home=tmp_path,
    )
    sessions.log_event(
        session["id"],
        {"kind": "retell", "payload": {"quality": "full"}},
        home=tmp_path,
    )
    sessions.log_event(
        session["id"],
        {"kind": "aha", "payload": {"detail": "移项就是两边同减"}},
        home=tmp_path,
    )

    with pytest.raises(ValueError):
        sessions.advance_stage(
            session["id"],
            {"completed_stage": "lesson"},
            home=tmp_path,
        )
    with pytest.raises(ValueError):
        sessions.log_event(session["id"], {"kind": "unknown"}, home=tmp_path)

    current = sessions.get_current_session("child-c", home=tmp_path)
    assert current is not None
    assert current["id"] == session["id"]
    assert current["is_today"] is True
    assert current["status"] == "active"

    for expected in ("lesson", "retell", "practice", "quiz", "closure"):
        advanced = sessions.advance_stage(
            session["id"],
            {"completed_stage": current["stage"]},
            home=tmp_path,
        )
        current = advanced
        assert current["stage"] == expected
    done = sessions.advance_stage(
        session["id"],
        {"completed_stage": "closure"},
        home=tmp_path,
    )
    assert done["status"] == "completed"
    assert done["stage"] == "done"
    assert all(step["state"] == "done" for step in done["steps"])


def test_daily_report_is_specific_self_contained_and_protective(tmp_path):
    session = sessions.create_session(
        {"child_id": "child-d", "mode": "full", "subject": "math", "budget_min": 30},
        home=tmp_path,
    )
    sessions.log_event(
        session["id"],
        {
            "kind": "answer",
            "payload": {"correct": True, "hint_level": 0, "seconds": 55},
        },
        home=tmp_path,
    )
    sessions.log_event(
        session["id"],
        {"kind": "retell", "payload": {"quality": "full"}},
        home=tmp_path,
    )
    sessions.log_event(
        session["id"],
        {"kind": "aha", "payload": {"detail": "把未知数移到同一边"}},
        home=tmp_path,
    )
    evidence.record_evidence(
        {
            "child_id": "child-d",
            "node_id": "math-001",
            "subject": "math",
            "evidence_type": "activity",
        },
        home=tmp_path,
    )

    data = report.build_daily_report("child-d", home=tmp_path)
    assert data["has_data"] is True
    assert data["learning"]["independent_correct"] == 1
    assert data["learning"]["retell"]["full"] == 1
    assert data["highlights"]
    assert all(item["basis"] for item in data["highlights"])
    assert data["next_steps"]
    assert data["next_steps"][0]["action"] and data["next_steps"][0]["why"]

    html = report.render_report_html(data)
    assert "<!doctype html>" in html.lower()
    assert "切到家长版" in html
    assert "http://" not in html and "https://" not in html
    assert "<script src" not in html and "<link " not in html
    for banned in report.BANNED_WORDS:
        assert banned not in html

    # A day with no learning activity produces a truthful empty report.
    empty = report.build_daily_report("child-d", "2020-01-01", home=tmp_path)
    assert empty["has_data"] is False
    assert "没有学习记录" in empty["summary"]
    empty_html = report.render_report_html(empty)
    for banned in report.BANNED_WORDS:
        assert banned not in empty_html


def test_routes_are_registered():
    from deeptutor.api.routers.homework import router

    paths = {getattr(route, "path", "") for route in router.routes}
    expected = {
        "/learning/course-profiles",
        "/learning/evidence",
        "/learning/mastery",
        "/learning/sessions",
        "/learning/sessions/current",
        "/learning/sessions/{session_id}/stage",
        "/learning/sessions/{session_id}/events",
        "/learning/report/daily",
    }
    assert expected.issubset(paths)

def test_session_retell_records_explanation_evidence_for_node(tmp_path):
    session = sessions.create_session(
        {
            "child_id": "child-e",
            "mode": "full",
            "subject": "math",
            "node_id": "math-001",
            "node_title": "一元一次方程",
        },
        home=tmp_path,
    )
    sessions.log_event(
        session["id"],
        {"kind": "retell", "payload": {"quality": "full"}},
        home=tmp_path,
    )
    records = evidence.list_evidence("child-e", node_id="math-001", home=tmp_path)
    assert len(records) == 1
    assert records[0]["evidence_type"] == "explanation"
    assert records[0]["retell_passed"] is True
    assert records[0]["source"] == "daily_session_retell"

def test_training_answer_mirrors_into_active_session_and_report(tmp_path):
    session = sessions.create_session(
        {"child_id": "child-f", "mode": "full", "subject": "math"},
        home=tmp_path,
    )
    event = sessions.log_answer_for_active_session(
        "child-f",
        subject="math",
        item_id="mistake-1",
        correct=True,
        hints_level=0,
        question_text="2x=4",
        home=tmp_path,
    )
    assert event is not None
    assert event["kind"] == "answer"
    assert event["session_id"] == session["id"]
    data = report.build_daily_report("child-f", home=tmp_path)
    assert data["learning"]["answer_count"] == 1
    assert data["learning"]["independent_correct"] == 1
    assert any("独立答对" in h["text"] for h in data["highlights"])


def test_old_evidence_table_gets_self_reported_column(tmp_path):
    import sqlite3

    from deeptutor.services.k12_study import store

    db_path = tmp_path / "data" / "k12_study.sqlite3"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """CREATE TABLE evidence (
            id TEXT PRIMARY KEY,
            child_id TEXT NOT NULL,
            node_id TEXT NOT NULL,
            subject TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            evidence_type TEXT NOT NULL,
            result TEXT NOT NULL,
            outcome REAL NOT NULL DEFAULT 0,
            hints_level INTEGER NOT NULL DEFAULT 0,
            independence TEXT NOT NULL DEFAULT 'unknown',
            retell_passed INTEGER,
            manual_confirmed INTEGER NOT NULL DEFAULT 0,
            assessment_mode TEXT NOT NULL DEFAULT '',
            counts_as_evidence INTEGER NOT NULL DEFAULT 1,
            profile_status TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            source_id TEXT NOT NULL DEFAULT '',
            session_id TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at REAL NOT NULL
        )"""
    )
    conn.commit()
    conn.close()

    migrated = store.connect(tmp_path)
    try:
        columns = {row[1] for row in migrated.execute("PRAGMA table_info(evidence)")}
        assert "self_reported" in columns
    finally:
        migrated.close()

    result = evidence.record_evidence(
        {
            "child_id": "child-migrated",
            "node_id": "math-001",
            "subject": "math",
            "evidence_type": "retrieval",
            "result": "correct",
            "self_reported": True,
        },
        home=tmp_path,
    )
    assert result["counted"] is False
    assert result["node"]["mastery_level"] == 1
