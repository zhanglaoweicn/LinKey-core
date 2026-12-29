"""Post-lesson self-check and retell gate for micro-lessons."""

from __future__ import annotations

from deeptutor.services import micro_lesson_checks as checks
from deeptutor.services.k12_study import evidence, sessions


CARD = {
    "id": "math-009",
    "subject": "math",
    "grade": "七年级上",
    "title": "解一元一次方程：合并同类项与移项",
    "review": "seed",
    "key_points": ["移项要变号", "合并同类项只加减系数"],
    "hints_ladder": ["先把含 x 的项移到一边"],
    "teaching_steps": [
        {"step": "移项", "detail": "跨过等号要变号"},
        {"step": "合并同类项", "detail": "把系数相加减"},
        {"step": "系数化为 1", "detail": "两边同除以系数"},
    ],
    "example_problems": [
        {
            "question": "解方程：3x + 7 = 32 - 2x",
            "answer": "x = 5",
            "steps": ["移项", "合并", "系数化 1", "验算"],
            "check": "代入验算：左=右=22",
        },
        {
            "question": "解方程：4x + 3x = 21",
            "answer": "x = 3",
            "check": "代入验算：7×3=21",
        },
    ],
}


def test_build_lesson_checks_exposes_examples_and_retell() -> None:
    payload = checks.build_lesson_checks(CARD)
    assert payload["card_id"] == "math-009"
    assert len(payload["checks"]) == 2
    assert payload["checks"][0]["prompt"] == "解方程：3x + 7 = 32 - 2x"
    assert payload["checks"][0]["answer"] == "x = 5"
    assert payload["checks"][0]["hint"] == "先把含 x 的项移到一边"
    assert "移项" in payload["retell"]["prompt"]
    assert "跨过等号要变号" in payload["retell"]["reference"]
    assert payload["retell"]["points"] == ["移项要变号", "合并同类项只加减系数"]


def test_build_lesson_checks_skips_incomplete_examples() -> None:
    card = {
        "id": "math-x",
        "title": "测试",
        "example_problems": [
            {"question": "只有题目"},
            {"answer": "只有答案"},
            {"question": "完整", "answer": "x=1"},
        ],
    }
    payload = checks.build_lesson_checks(card)
    assert [c["prompt"] for c in payload["checks"]] == ["完整"]


def test_resolve_lesson_card_handles_builtin_and_cloud(monkeypatch) -> None:
    monkeypatch.setattr(
        checks, "get_card", lambda cid, home=None: CARD if cid == "math-009" else None
    )
    card, cid = checks.resolve_lesson_card("builtin_math-009")
    assert cid == "math-009" and card is CARD
    card, cid = checks.resolve_lesson_card("cloud_math-009_standard")
    assert cid == "math-009" and card is CARD
    assert checks.resolve_lesson_card("bad id!") == (None, "")


def test_self_check_records_retrieval_evidence_and_session_event(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        checks, "resolve_lesson_card", lambda turn_id, home=None: (CARD, CARD["id"])
    )
    session = sessions.create_session(
        {
            "child_id": "kid-1",
            "mode": "full",
            "subject": "math",
            "node_id": "math-009",
            "node_title": CARD["title"],
            "budget_min": 30,
        },
        home=tmp_path,
    )
    result = checks.record_self_check(
        "builtin_math-009",
        {
            "child_id": "kid-1",
            "kind": "check",
            "check_id": "example-1",
            "correct": True,
            "hints_level": 0,
        },
        home=tmp_path,
    )
    assert result["ok"] is True
    assert result["recorded"] is True
    assert result["session_logged"] is True
    assert result["session_id"] == session["id"]
    assert result["record"]["evidence_type"] == "retrieval"
    assert result["record"]["result"] == "correct"
    assert result["record"]["source"] == "micro_lesson_self_check"
    assert result["self_reported"] is True
    assert result["record"]["self_reported"] is True
    assert result["counted"] is False

    records = evidence.list_evidence("kid-1", node_id="math-009", home=tmp_path)
    assert records[0]["evidence_type"] == "retrieval"
    assert records[0]["self_reported"] is True
    assert records[0]["counts_as_evidence"] is False
    events = sessions.get_session(session["id"], home=tmp_path)["events"]
    answer_events = [item for item in events if item["kind"] == "answer"]
    assert answer_events and answer_events[0]["payload"]["self_reported"] is True


def test_self_reported_checks_do_not_raise_mastery(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        checks, "resolve_lesson_card", lambda turn_id, home=None: (CARD, CARD["id"])
    )
    for index in range(6):
        result = checks.record_self_check(
            "builtin_math-009",
            {
                "child_id": "kid-self",
                "kind": "check",
                "check_id": "example-1" if index % 2 == 0 else "example-2",
                "correct": True,
                "hints_level": 0,
            },
            home=tmp_path,
        )
        assert result["ok"] is True
        assert result["counted"] is False

    node = evidence.get_node("kid-self", "math-009", home=tmp_path)
    assert node is not None
    assert node["node"]["mastery_level"] == 1
    assert node["node"]["evidence_state"] == "activity"
    assert all(item["self_reported"] for item in node["evidence"])


def test_hinted_self_check_is_marked_assisted(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        checks, "resolve_lesson_card", lambda turn_id, home=None: (CARD, CARD["id"])
    )
    result = checks.record_self_check(
        "builtin_math-009",
        {
            "child_id": "kid-2",
            "kind": "check",
            "check_id": "example-2",
            "correct": False,
            "hints_level": 1,
        },
        home=tmp_path,
    )
    assert result["record"]["independence"] == "light_support"
    assert result["record"]["result"] == "incorrect"


def test_retell_falls_back_to_evidence_without_session(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        checks, "resolve_lesson_card", lambda turn_id, home=None: (CARD, CARD["id"])
    )
    result = checks.record_self_check(
        "builtin_math-009",
        {"child_id": "kid-3", "kind": "retell", "quality": "full", "text": "先移项再合并"},
        home=tmp_path,
    )
    assert result["ok"] is True
    assert result["via"] == "evidence"
    records = evidence.list_evidence("kid-3", node_id="math-009", home=tmp_path)
    assert records[0]["evidence_type"] == "explanation"
    assert records[0]["retell_passed"] is True


def test_retell_uses_active_session_and_rejects_bad_payloads(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        checks, "resolve_lesson_card", lambda turn_id, home=None: (CARD, CARD["id"])
    )
    session = sessions.create_session(
        {
            "child_id": "kid-4",
            "mode": "full",
            "subject": "math",
            "node_id": "math-009",
            "budget_min": 20,
        },
        home=tmp_path,
    )
    result = checks.record_self_check(
        "builtin_math-009",
        {"child_id": "kid-4", "kind": "retell", "quality": "partial", "text": "讲了移项"},
        home=tmp_path,
    )
    assert result["via"] == "session_event"
    assert result["session_id"] == session["id"]
    events = sessions.get_session(session["id"], home=tmp_path)["events"]
    assert any(item["kind"] == "retell" for item in events)

    bad_quality = checks.record_self_check(
        "builtin_math-009",
        {"child_id": "kid-4", "kind": "retell", "quality": "great"},
        home=tmp_path,
    )
    assert bad_quality["ok"] is False
    bad_check = checks.record_self_check(
        "builtin_math-009",
        {"child_id": "kid-4", "kind": "check", "check_id": "missing", "correct": True},
        home=tmp_path,
    )
    assert bad_check["ok"] is False
    bad_correct = checks.record_self_check(
        "builtin_math-009",
        {"child_id": "kid-4", "kind": "check", "check_id": "example-1", "correct": "yes"},
        home=tmp_path,
    )
    assert bad_correct["ok"] is False
