"""Local content feedback store for seed-stage lesson quality operations."""

from __future__ import annotations

from deeptutor.services import content_feedback


def test_submit_and_list_feedback(tmp_path) -> None:
    created = content_feedback.submit_feedback(
        {
            "child_id": "kid-1",
            "target_type": "video_lesson",
            "target_id": "builtin_math-009",
            "card_id": "math-009",
            "lesson_title": "解一元一次方程",
            "category": "wrong_answer",
            "message": "例题答案写成 x=6 了",
        },
        home=tmp_path,
    )
    assert created["ok"] is True
    item = created["item"]
    assert item["id"].startswith("cfb_")
    assert item["category"] == "wrong_answer"
    assert item["status"] == "open"
    assert item["target_id"] == "builtin_math-009"

    listed = content_feedback.list_feedback(target_id="builtin_math-009", home=tmp_path)
    assert listed["ok"] is True
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == item["id"]

    by_other_target = content_feedback.list_feedback(
        target_id="builtin_math-010", home=tmp_path
    )
    assert by_other_target["total"] == 0


def test_feedback_validation(tmp_path) -> None:
    assert content_feedback.submit_feedback(
        {"target_id": "builtin_x", "category": "nonsense"}, home=tmp_path
    )["ok"] is False
    assert content_feedback.submit_feedback(
        {"category": "unclear"}, home=tmp_path
    )["ok"] is False
    assert content_feedback.submit_feedback(
        {"target_id": "builtin_x", "category": "other", "message": ""}, home=tmp_path
    )["ok"] is False
    ok = content_feedback.submit_feedback(
        {"target_type": "other", "category": "other", "message": "页面打不开"},
        home=tmp_path,
    )
    assert ok["ok"] is True


def test_feedback_stats_and_resolve(tmp_path) -> None:
    first = content_feedback.submit_feedback(
        {
            "target_id": "builtin_math-009",
            "lesson_title": "解方程",
            "category": "wrong_content",
            "message": "移项没变号",
        },
        home=tmp_path,
    )["item"]
    content_feedback.submit_feedback(
        {
            "target_id": "builtin_math-009",
            "lesson_title": "解方程",
            "category": "unclear",
        },
        home=tmp_path,
    )
    content_feedback.submit_feedback(
        {
            "target_id": "builtin_math-010",
            "lesson_title": "有理数",
            "category": "unclear",
        },
        home=tmp_path,
    )

    stats = content_feedback.feedback_stats(home=tmp_path)
    assert stats["ok"] is True
    assert stats["total"] == 3
    assert stats["open"] == 3
    assert stats["by_category"]["unclear"] == 2
    assert stats["by_category"]["wrong_content"] == 1
    assert stats["by_target"][0]["target_id"] == "builtin_math-009"
    assert stats["by_target"][0]["open"] == 2
    assert stats["latest_at_iso"]

    resolved = content_feedback.resolve_feedback(
        first["id"], status="resolved", note="已重生成", home=tmp_path
    )
    assert resolved["ok"] is True
    assert resolved["item"]["status"] == "resolved"
    assert resolved["item"]["resolver_note"] == "已重生成"

    stats_after = content_feedback.feedback_stats(home=tmp_path)
    assert stats_after["open"] == 2
    assert stats_after["resolved"] == 1

    missing = content_feedback.resolve_feedback("cfb_missing", home=tmp_path)
    assert missing["ok"] is False
