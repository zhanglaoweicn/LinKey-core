"""Per-scene checkpoint (step question) contract, metadata sidecar and page label."""

from __future__ import annotations

from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.meta import write_meta
from deeptutor.agents.video_lesson.runtime import write_page


def _spec(checkpoint: dict | None) -> dict:
    scene = {
        "voice": "s1",
        "heading": "椭圆的光学性质",
        "blocks": [{"type": "text", "text": "光线从 F1 出发。"}],
    }
    if checkpoint is not None:
        scene["checkpoint"] = checkpoint
    return {
        "title": "t",
        "narration": [{"id": "s1", "text": "光线从 F1 出发。"}],
        "scenes": [scene],
    }


def test_valid_checkpoint_is_normalized_and_accepts_letter_answer() -> None:
    normalized = normalize_lesson_spec(
        _spec(
            {
                "question": "反射光线一定经过哪个点？",
                "options": ["F1", "F2", "顶点", "中心"],
                "answer": "B",
                "hint": "想想椭圆的定义。",
                "explain": "椭圆上一点到两焦点距离之和为定值。",
            }
        )
    )
    assert normalized.spec is not None
    checkpoint = normalized.spec["scenes"][0]["checkpoint"]
    assert checkpoint["answer"] == 1
    assert checkpoint["options"] == ["F1", "F2", "顶点", "中心"]
    assert checkpoint["hint"].startswith("想想")
    assert checkpoint["explain"]


def test_invalid_checkpoint_is_dropped_but_scene_survives() -> None:
    normalized = normalize_lesson_spec(
        _spec({"question": "?", "options": ["只有一项"], "answer": 2})
    )
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert "checkpoint" not in scene
    assert scene["blocks"]
    assert "checkpoint-dropped" in [d.code for d in normalized.diagnostics]

    normalized = normalize_lesson_spec(
        _spec({"question": "?", "options": ["A", "B"], "answer": 9})
    )
    assert "checkpoint" not in normalized.spec["scenes"][0]
    assert "checkpoint-dropped" in [d.code for d in normalized.diagnostics]


def test_meta_persists_sanitized_checkpoints(tmp_path) -> None:
    path = tmp_path / "meta.json"
    write_meta(
        path,
        title="t",
        question="q",
        subject="math",
        duration_s=60,
        language="zh",
        checkpoints=[
            {
                "scene_index": 1,
                "scene": 2,
                "frame": 450,
                "start_s": 15,
                "title": "第二步",
                "question": "为什么？",
                "options": ["因为 A", "因为 B"],
                "answer": 1,
                "explain": "B 正确。",
            },
            {"question": "", "options": ["x", "y"], "answer": 0},  # dropped
        ],
    )
    import json

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["checkpoints"] == [
        {
            "scene_index": 1,
            "scene": 2,
            "frame": 450,
            "start_s": 15,
            "title": "第二步",
            "question": "为什么？",
            "options": ["因为 A", "因为 B"],
            "answer": 1,
            "explain": "B 正确。",
        }
    ]


def test_generated_lesson_page_carries_ai_origin_note(tmp_path) -> None:
    bundle = tmp_path / "bundle.js"
    bundle.write_text("console.log(1);", encoding="utf-8")
    page = write_page(
        bundle,
        tmp_path / "lesson.html",
        title="测试课",
        language="zh-CN",
        limits=["忽略空气阻力"],
    )
    html = page.read_text(encoding="utf-8")
    assert "内容均为 AI 生成" in html
    assert "lk-ai-note" in html
    assert "lk-cp-overlay" not in html  # no checkpoints → no overlay markup


def test_generated_lesson_page_embeds_checkpoint_auto_pause(tmp_path) -> None:
    bundle = tmp_path / "bundle.js"
    bundle.write_text("console.log(1);", encoding="utf-8")
    page = write_page(
        bundle,
        tmp_path / "lesson.html",
        title="测试课",
        language="zh-CN",
        checkpoints=[
            {
                "scene_index": 1,
                "scene": 2,
                "frame": 450,
                "question": "反射光线经过哪个点？",
                "options": ["F1", "F2"],
                "answer": 1,
                "explain": "经过另一焦点。",
            }
        ],
        turn_id="turn_abc",
    )
    html = page.read_text(encoding="utf-8")
    assert "lk-cp-overlay" in html
    assert "__LK_CHECKPOINTS__" in html
    assert "turn_abc" in html
    assert "反射光线经过哪个点？" in html
    assert "addEventListener('frameupdate'" in html
    # The page is format()-rendered; guard against accidental brace expansion.
    assert "@@NOPE@@" not in html


def test_generated_lesson_page_hides_teacher_review_by_default(tmp_path, monkeypatch) -> None:
    bundle = tmp_path / "bundle.js"
    bundle.write_text("console.log(1);", encoding="utf-8")
    monkeypatch.delenv("LINKEY_ENABLE_TEACHER_REVIEW", raising=False)
    page = write_page(
        bundle,
        tmp_path / "lesson.html",
        title="测试课",
        language="zh-CN",
        turn_id="turn_review",
    )
    html = page.read_text(encoding="utf-8")
    assert "lk-review-panel" not in html
    assert "__LK_REVIEW__" not in html
    assert "location.search.indexOf('review=1')" not in html
    assert "@@NOPE@@" not in html


def test_generated_lesson_page_carries_review_annotation_mode(tmp_path, monkeypatch) -> None:
    bundle = tmp_path / "bundle.js"
    bundle.write_text("console.log(1);", encoding="utf-8")
    monkeypatch.setenv("LINKEY_ENABLE_TEACHER_REVIEW", "1")
    page = write_page(
        bundle,
        tmp_path / "lesson.html",
        title="测试课",
        language="zh-CN",
        turn_id="turn_review",
    )
    html = page.read_text(encoding="utf-8")
    assert "lk-review-panel" in html
    assert "__LK_REVIEW__" in html
    assert "review') !== '1'" in html
    assert "getCurrentFrame" in html
    assert "localStorage" in html
    assert "review=1" in html
    # review mode must suppress the checkpoint modal and intro card
    assert "location.search.indexOf('review=1')" in html
    assert "@@NOPE@@" not in html


def test_checkpoint_keeps_aligned_misconception_feedback() -> None:
    normalized = normalize_lesson_spec(
        _spec(
            {
                "question": "物块向右运动，摩擦力方向？",
                "options": ["向右", "向左", "没有摩擦力"],
                "answer": 1,
                "option_feedback": [
                    "摩擦力的方向与相对运动方向相反，不是与运动方向相同。",
                    "",
                    "只有接触面光滑或没有相对运动趋势时才可以忽略摩擦力。",
                ],
            }
        )
    )
    assert normalized.spec is not None
    checkpoint = normalized.spec["scenes"][0]["checkpoint"]
    assert checkpoint["answer"] == 1
    assert checkpoint["option_feedback"] == [
        "摩擦力的方向与相对运动方向相反，不是与运动方向相同。",
        "",
        "只有接触面光滑或没有相对运动趋势时才可以忽略摩擦力。",
    ]


def test_checkpoint_drops_misaligned_feedback_and_meta_persists_it(tmp_path) -> None:
    normalized = normalize_lesson_spec(
        _spec(
            {
                "question": "q",
                "options": ["A", "B", "C", "D"],
                "answer": 2,
                "option_feedback": ["only one", "only two"],
            }
        )
    )
    checkpoint = normalized.spec["scenes"][0]["checkpoint"]
    assert "option_feedback" not in checkpoint

    # Duplicate options that survive dedupe must also skip feedback: indexes shift.
    dup = normalize_lesson_spec(
        _spec(
            {
                "question": "q",
                "options": ["A", "A", "B"],
                "answer": 1,
                "option_feedback": ["wrong", "", "also wrong"],
            }
        )
    )
    if dup.spec and dup.spec["scenes"][0].get("checkpoint"):
        assert "option_feedback" not in dup.spec["scenes"][0]["checkpoint"]

    path = tmp_path / "meta.json"
    write_meta(
        path,
        title="t",
        question="q",
        subject="physics",
        duration_s=60,
        language="zh",
        checkpoints=[
            {
                "scene_index": 0,
                "scene": 1,
                "frame": 30,
                "question": "q",
                "options": ["A", "B"],
                "answer": 1,
                "option_feedback": ["把速度当成加速度", ""],
            }
        ],
    )
    import json

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["checkpoints"][0]["option_feedback"] == ["把速度当成加速度", ""]


def test_generated_page_embeds_option_feedback(tmp_path) -> None:
    bundle = tmp_path / "bundle.js"
    bundle.write_text("console.log(1);", encoding="utf-8")
    page = write_page(
        bundle,
        tmp_path / "lesson.html",
        title="测试课",
        language="zh-CN",
        checkpoints=[
            {
                "scene_index": 0,
                "scene": 1,
                "frame": 30,
                "question": "摩擦力方向？",
                "options": ["向右", "向左"],
                "answer": 1,
                "option_feedback": ["摩擦力与相对运动方向相反", ""],
            }
        ],
    )
    html = page.read_text(encoding="utf-8")
    assert "option_feedback" in html
    assert "摩擦力与相对运动方向相反" in html


def test_preserve_original_answer_after_deduplication():
    from deeptutor.agents.video_lesson.lesson_spec import _normalize_checkpoint
    check = _normalize_checkpoint({"question":"选出正确项","options":["甲","甲","乙"],"answer":"C"}, "q", [])
    assert check["answer"] == 1 and check["options"] == ["甲","乙"]


def test_opposite_orders_give_the_same_slope():
    from deeptutor.agents.video_lesson.lesson_spec import _normalize_checkpoint
    quiz = {"question":"求 AB 的斜率，哪种计算正确？", "answer":0,
            "options":["(5-(-3))/(0-2)=8/(-2)=-4", "(-3-5)/(2-0)=-8/2=-4","4"]}
    assert _normalize_checkpoint(quiz,"q",[]) is None
    quiz["options"][1] = "1/4"
    assert _normalize_checkpoint(quiz,"q",[])["answer"] == 0
