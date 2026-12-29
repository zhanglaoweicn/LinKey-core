"""Watch progress + lesson context for micro-lessons."""

from __future__ import annotations

import json
from pathlib import Path

from deeptutor.services import lesson_context, lesson_progress
from deeptutor.services.mistakes.models import Mistake
from deeptutor.services.mistakes.store import MistakeStore


def test_progress_open_progress_and_auto_complete(tmp_path):
    res = lesson_progress.record_progress(
        "builtin_math-003",
        {"child_id": "kid-1", "card_id": "math-003", "action": "open", "duration_s": 110},
        home=tmp_path,
    )
    assert res["ok"] is True
    assert res["record"]["plays"] == 1
    assert res["record"]["completed"] is False

    # Below 60% of 110s -> not completed yet.
    res = lesson_progress.record_progress(
        "builtin_math-003",
        {"child_id": "kid-1", "card_id": "math-003", "position_s": 30},
        home=tmp_path,
    )
    assert res["record"]["completed"] is False
    assert res["record"]["max_position_s"] == 30

    # Reaching the threshold (66s) completes the lesson.
    res = lesson_progress.record_progress(
        "builtin_math-003",
        {"child_id": "kid-1", "card_id": "math-003", "position_s": 70},
        home=tmp_path,
    )
    assert res["record"]["completed"] is True
    assert res["record"]["completed_at"] > 0

    # Other child stays isolated; a smaller progress report keeps completion.
    lesson_progress.record_progress(
        "builtin_math-003",
        {"child_id": "kid-2", "card_id": "math-003", "position_s": 5},
        home=tmp_path,
    )
    lesson_progress.record_progress(
        "builtin_math-003",
        {"child_id": "kid-1", "card_id": "math-003", "position_s": 10},
        home=tmp_path,
    )
    kid1 = lesson_progress.list_progress("kid-1", home=tmp_path)
    kid2 = lesson_progress.list_progress("kid-2", home=tmp_path)
    assert kid1["builtin_math-003"]["completed"] is True
    assert kid2["builtin_math-003"]["completed"] is False
    assert lesson_progress.record_progress("bad id!", {}, home=tmp_path)["ok"] is False


def _write_question_lesson(home: Path, turn_id: str, card_id: str) -> None:
    base = home / "data" / "user" / "workspace" / "chat" / "video_lesson" / turn_id / "artifacts"
    base.mkdir(parents=True, exist_ok=True)
    (base / "lesson.html").write_text("<html></html>", encoding="utf-8")
    (base / "meta.json").write_text(
        json.dumps(
            {
                "title": "有理数加法例题",
                "question": "计算 (-7)+3-(-5)",
                "card_id": card_id,
                "duration_s": 95,
                "question_type": "计算",
                "subject": "math",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_lesson_context_outline_questions_and_mistakes(tmp_path):
    lesson_progress.record_progress(
        "builtin_math-003",
        {"child_id": "kid-ctx", "card_id": "math-003", "action": "complete"},
        home=tmp_path,
    )
    _write_question_lesson(tmp_path, "q-turn-1", "math-003")
    MistakeStore(home=tmp_path).add(
        Mistake(
            child_id="kid-ctx",
            card_id="math-003",
            question_text="计算 (-5)+3",
            subject="math",
        )
    )
    # Local-only lesson map keeps the test independent of the cloud service.
    ctx = lesson_context.build_lesson_context(
        "math-003",
        turn_id="builtin_math-003",
        child_id="kid-ctx",
        lesson_map={
            "math-003": {
                "turn_id": "builtin_math-003",
                "duration_s": 110,
                "source": "local",
            }
        },
        home=tmp_path,
    )
    assert ctx["ok"] is True
    assert ctx["kp"]["id"] == "math-003"
    assert ctx["kp"]["subject"] == "math"
    items = [item for group in ctx["outline"] for item in group["items"]]
    current = next(item for item in items if item["id"] == "math-003")
    assert current["current"] is True
    assert current["has_lesson"] is True
    assert current["turn_id"] == "builtin_math-003"
    assert current["completed"] is True
    assert ctx["progress_summary"]["with_lesson"] >= 1
    assert ctx["questions"] and ctx["questions"][0]["turn_id"] == "q-turn-1"
    assert ctx["questions"][0]["duration_s"] == 95
    assert ctx["mistakes"] and ctx["mistakes"][0]["question_text"] == "计算 (-5)+3"


def test_lesson_context_unknown_card_fails_closed(tmp_path):
    res = lesson_context.build_lesson_context(
        "no-such-card", child_id="kid-x", lesson_map={}, home=tmp_path
    )
    assert res["ok"] is False
