"""Lesson plan artifact, scene edits and voice-module reuse."""

from __future__ import annotations

import base64
import json

from deeptutor.agents.video_lesson.lesson_plan import (
    apply_scene_edit,
    describe_plan,
    plan_from_spec,
    validate_plan,
)
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.narration import (
    Clip,
    clips_from_voice_module,
    voice_module,
)


def _spec(scene_count: int = 2) -> dict:
    narration = []
    scenes = []
    for i in range(scene_count):
        sid = f"s{i + 1}"
        narration.append({"id": sid, "text": f"第{i + 1}幕旁白，先看条件再推结论。"})
        scenes.append(
            {
                "voice": sid,
                "frames": 300,
                "heading": f"第{i + 1}幕标题",
                "kicker": "探究新知",
                "blocks": [
                    {"type": "text", "text": f"第{i + 1}幕正文"},
                    {"type": "formula", "latex": "x^2+1=2"},
                ],
            }
        )
    return {"title": "测试微课", "summary": "一句话总结", "narration": narration, "scenes": scenes}


def test_plan_from_spec_exposes_editable_outline():
    spec = normalize_lesson_spec(_spec()).spec
    plan = plan_from_spec(spec, language="zh")
    assert plan["scene_count"] == 2
    assert plan["title"] == "测试微课"
    assert plan["spec_sha256"].startswith("sha256:")
    first = plan["scenes"][0]
    assert first["scene_id"] == "s1"
    assert first["index"] == 1
    assert first["title"] == "第1幕标题"
    assert first["purpose"] == "探究新知"
    assert first["voiceover"] == "第1幕旁白，先看条件再推结论。"
    assert first["block_types"] == ["text", "formula"]
    assert "x^2+1=2" in first["visual_description"]
    assert "第1幕标题" in describe_plan(plan)


def test_plan_visual_summary_never_contains_base64_payload():
    data_uri = "data:image/png;base64," + "A" * 200
    spec = normalize_lesson_spec(
        {
            "title": "t",
            "narration": [{"id": "s1", "text": "这一句旁白足够长可以朗读。"}],
            "scenes": [
                {
                    "voice": "s1",
                    "heading": "h",
                    "blocks": [
                        {
                            "type": "labeled",
                            "base": {"src": data_uri, "prompt": "细胞结构"},
                            "parts": [{"label": "细胞核", "where": "center"}],
                        }
                    ],
                }
            ],
        }
    ).spec
    plan = plan_from_spec(spec)
    encoded = json.dumps(plan, ensure_ascii=False)
    assert "base64" not in encoded
    assert "A" * 100 not in encoded
    assert "细胞核" in plan["scenes"][0]["visual_description"]


def test_validate_plan_reports_errors_and_warnings():
    plan = plan_from_spec(normalize_lesson_spec(_spec()).spec)
    assert validate_plan(plan) == [] or all(d["severity"] != "error" for d in validate_plan(plan))
    broken = plan_from_spec(
        normalize_lesson_spec(_spec(1)).spec
    )
    broken["scenes"][0]["voiceover"] = ""
    codes = {d["code"] for d in validate_plan(broken)}
    assert "empty-voiceover" in codes
    assert "scene-count" in codes


def test_apply_scene_edit_updates_narration_and_invalidates_beats():
    spec = normalize_lesson_spec(_spec()).spec
    spec["scenes"][0]["beats"] = [{"say": "旧旁白", "reveal": [0]}]
    updated, changes = apply_scene_edit(
        spec, scene="2", voiceover="改过的第二幕旁白，重新讲一遍。", heading="新标题"
    )
    assert {c["field"] for c in changes} == {"voiceover", "heading"}
    assert updated["scenes"][1]["heading"] == "新标题"
    assert updated["narration"][1]["text"] == "改过的第二幕旁白，重新讲一遍。"
    # 另一幕不受影响
    assert updated["narration"][0]["text"] == spec["narration"][0]["text"]
    # 改旁白的幕 beats 被清掉（由 stamp_beats 重建）
    updated2, _ = apply_scene_edit(
        spec, scene=1, voiceover="只改第一幕的旁白文本。"
    )
    assert "beats" not in updated2["scenes"][0]

    # scene_id / narration id 也可定位
    updated3, changes3 = apply_scene_edit(spec, scene="s1", kicker="新标签")
    assert changes3[0]["field"] == "kicker"
    assert updated3["scenes"][0]["kicker"] == "新标签"


def test_apply_scene_edit_rejects_bad_input():
    spec = normalize_lesson_spec(_spec()).spec
    for kwargs in ({"scene": 9}, {"scene": "missing"}, {"scene": 1, "voiceover": "   "}):
        try:
            apply_scene_edit(spec, **kwargs)
        except ValueError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"expected ValueError for {kwargs}")


def test_voice_module_roundtrip_preserves_audio_and_captions():
    audio = b"ID3-fake-mp3-bytes"
    clips = {
        "s1": Clip(
            text="第一幕旁白",
            frames=120,
            captions=[(0, "第一幕"), (60, "旁白")],
            audio=audio,
        ),
        "s2": Clip(text="第二幕旁白", frames=90, captions=[(0, "第二幕")]),
    }
    source = voice_module(clips)
    parsed = clips_from_voice_module(source)
    assert parsed["s1"].audio == audio
    assert parsed["s1"].frames == 120
    assert parsed["s1"].captions == [(0, "第一幕"), (60, "旁白")]
    assert parsed["s2"].audio is None
    assert parsed["s2"].text == "第二幕旁白"
    # 空/损坏输入失败开放
    assert clips_from_voice_module("") == {}
    assert clips_from_voice_module("export const VOICE = {broken") == {}
    assert base64.b64decode(source.split("base64,", 1)[1].split('"', 1)[0]) == audio
