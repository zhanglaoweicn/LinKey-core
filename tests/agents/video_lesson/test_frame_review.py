"""Keyframe visual review helpers: selection, contact sheet, fail-open review."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from deeptutor.agents.video_lesson import frame_review


def test_select_scene_frames_picks_one_midpoint_per_scene() -> None:
    scenes = [
        {"start": 0, "duration": 300},
        {"start": 300, "duration": 450},
        {"start": 750, "duration": 300},
    ]
    frames = frame_review.select_scene_frames(scenes, total_frames=1050)
    assert len(frames) == 3
    assert frames[0] == 180
    assert frames[1] == 570
    assert frames[2] == 930


def test_select_scene_frames_caps_many_scenes_and_falls_back() -> None:
    scenes = [{"start": i * 100, "duration": 100} for i in range(12)]
    frames = frame_review.select_scene_frames(scenes, total_frames=1200)
    assert len(frames) == frame_review.MAX_FRAMES
    assert frames == sorted(set(frames))
    assert all(0 <= f < 1200 for f in frames)

    fallback = frame_review.select_scene_frames([], total_frames=301)
    assert len(fallback) == 6
    assert fallback[0] == 0 and fallback[-1] == 300


def test_normalize_visual_issues_bounds_and_defaults() -> None:
    issues = frame_review.normalize_visual_issues({
        "ok": False,
        "issues": [
            {
                "severity": "error",
                "scene": 2,
                "frame": 450,
                "problem": "公式被裁掉了一半",
                "suggested_change": "缩小字号",
            },
            {"severity": "weird", "problem": "字号略小"},
            {"problem": ""},
            "bad",
        ],
    })
    assert len(issues) == 2
    assert issues[0]["severity"] == "error"
    assert issues[0]["scene"] == 2 and issues[0]["frame"] == 450
    assert issues[1]["severity"] == "warn"
    assert issues[1]["scene"] == 0 and issues[1]["frame"] == -1
    assert frame_review.normalize_visual_issues({"issues": "bad"}) == []


def test_summarize_spec_for_visual_contains_scene_text_and_formula() -> None:
    summary = frame_review.summarize_spec_for_visual({
        "title": "一元一次方程",
        "narration": [{"id": "s1", "text": "移项要变号。"}],
        "scenes": [{
            "voice": "s1",
            "heading": "移项",
            "blocks": [
                {"type": "text", "text": "左右两边同时减"},
                {"type": "formula", "latex": "3x + 7 = 32 - 2x"},
            ],
        }],
    })
    assert "一元一次方程" in summary
    assert "移项" in summary
    assert "3x + 7 = 32 - 2x" in summary
    assert "移项要变号" in summary


def test_write_contact_sheet_and_review_contact_sheet(tmp_path: Path) -> None:
    from PIL import Image

    images = []
    for frame in (100, 400):
        path = tmp_path / f"f{frame}.png"
        Image.new("RGB", (640, 360), (255, 255, 255)).save(path)
        images.append((frame, path))
    sheet = frame_review.write_contact_sheet(
        images, tmp_path / "contact.png", [{"start": 0, "duration": 500}]
    )
    assert sheet is not None and sheet.is_file()

    captured: dict = {}

    async def fake_complete(prompt: str, **kwargs):
        captured["prompt"] = prompt
        captured["kwargs"] = kwargs
        return json.dumps({
            "ok": False,
            "issues": [{
                "severity": "error",
                "scene": 1,
                "frame": 400,
                "problem": "插图与知识点无关",
                "suggested_change": "换成矢量图元",
            }],
        }, ensure_ascii=False)

    issues, skipped = asyncio.run(
        frame_review.review_contact_sheet(
            sheet,
            summary="第1幕 标题：移项 旁白：移项要变号",
            complete=fake_complete,
            timeout=2,
        )
    )
    assert skipped == ""
    assert issues[0]["problem"] == "插图与知识点无关"
    assert captured["kwargs"]["image_data"]
    assert "移项要变号" in captured["prompt"]


def test_review_contact_sheet_bad_json_and_timeout_skip(tmp_path: Path) -> None:
    image = tmp_path / "sheet.png"
    image.write_bytes(b"not-a-real-png")

    async def bad_complete(prompt: str, **kwargs):
        return "not json"

    issues, skipped = asyncio.run(
        frame_review.review_contact_sheet(
            image, summary="x", complete=bad_complete, timeout=1
        )
    )
    assert issues == [] and skipped == "bad-json"

    async def slow_complete(prompt: str, **kwargs):
        await asyncio.sleep(1)

    issues, skipped = asyncio.run(
        frame_review.review_contact_sheet(
            image, summary="x", complete=slow_complete, timeout=0.05
        )
    )
    assert issues == [] and skipped == "timeout"
    assert asyncio.run(
        frame_review.review_contact_sheet(tmp_path / "missing.png", summary="x")
    ) == ([], "no-image")


def test_select_review_frames_uses_early_and_late_for_short_lessons() -> None:
    scenes = [
        {"start": 0, "duration": 300},
        {"start": 300, "duration": 300},
    ]
    frames = frame_review.select_review_frames(scenes, total_frames=600)
    assert frames == [75, 225, 375, 525]
    # Many scenes keep the one-midpoint-per-scene budget.
    many = [{"start": i * 100, "duration": 100} for i in range(12)]
    assert frame_review.select_review_frames(many, total_frames=1200) == (
        frame_review.select_scene_frames(many, total_frames=1200)
    )
