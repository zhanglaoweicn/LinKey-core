"""Pure timeline compiler: scene lengths, starts, cues, and diagnostics."""

from __future__ import annotations

from deeptutor.agents.video_lesson.narration import Clip
from deeptutor.agents.video_lesson.timeline import (
    CAPTION_TOP,
    compile_lesson_timeline,
    estimate_block_height,
    estimate_content_bottom,
)


def _spec(scenes):
    return {
        "title": "t",
        "narration": [{"id": scene["voice"], "text": scene["voice"]} for scene in scenes],
        "scenes": scenes,
    }


def test_two_scenes_timing_and_cues():
    spec = _spec([
        {"voice": "s1", "frames": 180, "heading": "one", "blocks": [{"type": "text", "text": "a"}]},
        {"voice": "s2", "frames": 200, "heading": "two", "blocks": [{"type": "text", "text": "b"}]},
    ])
    clips = {
        "s1": Clip("a", 90, [(0, "a"), (45, "b")], b"x"),
        "s2": Clip("c", 150, [(0, "c")], b"y"),
    }
    timeline = compile_lesson_timeline(spec, clips)
    assert timeline.fps == 30
    assert [scene.start_ms for scene in timeline.scenes] == [0, 6000]
    # scene 1: max(180, 10 + 90 + 20) = 180; scene 2: max(200, 10 + 150 + 20) = 200
    assert [scene.duration_ms for scene in timeline.scenes] == [6000, 6667]
    assert timeline.total_ms == 12667
    # cues are offset by LEAD (10 frames = 333 ms) and the scene's start
    assert [cue.at_ms for cue in timeline.cues] == [333, 1833, 6333]
    assert not timeline.diagnostics


def test_missing_clip_is_an_error_and_uses_planned_frames():
    spec = _spec([{"voice": "s1", "frames": 180, "blocks": [{"type": "text", "text": "a"}]}])
    timeline = compile_lesson_timeline(spec, {})
    assert timeline.scenes[0].duration_ms == 6000
    assert timeline.scenes[0].audio_frames == 0
    assert "missing-narration" in [item.code for item in timeline.diagnostics]
    assert timeline.error_messages()


def test_longer_audio_extends_the_scene():
    spec = _spec([{"voice": "s1", "frames": 60, "blocks": [{"type": "text", "text": "a"}]}])
    clips = {"s1": Clip("a", 200, [(0, "a")], b"x")}
    timeline = compile_lesson_timeline(spec, clips)
    assert timeline.scenes[0].duration_ms == round((10 + 200 + 20) * 1000 / 30)
    assert "scene-extended" in [item.code for item in timeline.diagnostics]


def test_silent_clip_marks_estimated_duration():
    spec = _spec([{"voice": "s1", "frames": 180, "blocks": [{"type": "text", "text": "a"}]}])
    clips = {"s1": Clip("a", 90, [(0, "a")], None)}
    timeline = compile_lesson_timeline(spec, clips)
    estimated = [item for item in timeline.diagnostics if item.code == "estimated-duration"]
    assert estimated
    assert estimated[0].severity == "warn"


def test_long_cue_warns_when_the_window_is_too_short_to_split():
    # A 100-char cue with a 30-frame window cannot be split (max_pieces=1),
    # so the diagnostic must still surface it.
    spec = _spec([{"voice": "s1", "frames": 40, "blocks": [{"type": "text", "text": "a"}]}])
    clips = {"s1": Clip("a", 30, [(0, "甲" * 100)], b"x")}
    timeline = compile_lesson_timeline(spec, clips)
    assert "long-cue" in [item.code for item in timeline.diagnostics]


def test_to_dict_is_stable_and_json_ready():
    spec = _spec([{"voice": "s1", "frames": 180, "blocks": [{"type": "text", "text": "a"}]}])
    clips = {"s1": Clip("a", 90, [(0, "a")], b"x")}
    data = compile_lesson_timeline(spec, clips).to_dict()
    assert data["schema"] == "linkey.lessonTimeline"
    assert data["version"] == 1
    assert data["compiler"] == "linkey-lesson-timeline"
    assert data["scenes"][0]["voice"] == "s1"
    assert data["scenes"][0]["content_bottom_px"] > 0
    assert data["cues"][0]["text"] == "a"


def test_block_heights_match_the_renderer_rules():
    assert estimate_block_height({"type": "text", "text": "a" * 120}) == 256
    assert estimate_block_height({"type": "formula", "latex": "x=1"}) == 130
    assert estimate_block_height({"type": "bullets", "items": ["a", "b", "c"]}) == 212
    assert estimate_block_height({"type": "geometry"}) == 500


def test_layout_fits_for_a_short_scene():
    scene = {"voice": "s1", "heading": "h", "blocks": [{"type": "text", "text": "short"}]}
    assert estimate_content_bottom(scene) < CAPTION_TOP
    timeline = compile_lesson_timeline(_spec([scene]), {"s1": Clip("a", 90, [(0, "a")], b"x")})
    assert "layout-overflow" not in [item.code for item in timeline.diagnostics]
    assert timeline.scenes[0].content_bottom_px < CAPTION_TOP


def test_layout_overflow_warns_for_a_dense_scene():
    scene = {
        "voice": "s1",
        "heading": "dense",
        "blocks": [{"type": "text", "text": "字" * 120} for _ in range(4)],
    }
    assert estimate_content_bottom(scene) > CAPTION_TOP
    timeline = compile_lesson_timeline(_spec([scene]), {"s1": Clip("a", 90, [(0, "a")], b"x")})
    codes = [item.code for item in timeline.diagnostics]
    assert "layout-overflow" in codes or "layout-overflow-critical" in codes
    assert timeline.scenes[0].content_bottom_px > CAPTION_TOP
