"""Word-level speech marks: estimation, edge-tts boundaries, beats and voice roundtrip."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

from deeptutor.agents.video_lesson import narration
from deeptutor.agents.video_lesson.beats import measured_frames_from_marks, stamp_beats
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.narration import (
    Clip,
    clips_from_voice_module,
    estimate,
    voice_module,
)
from deeptutor.agents.video_lesson.probe import probe_workdir


def test_estimate_produces_ordered_marks_covering_the_clip() -> None:
    clip = estimate("先看结论。再看为什么！", "zh")
    assert clip.marks
    assert [m["text"] for m in clip.marks][:2] == ["先", "看"]
    ats = [int(m["at"]) for m in clip.marks]
    ends = [int(m["end"]) for m in clip.marks]
    assert ats == sorted(ats)
    assert all(0 <= at < end <= clip.frames for at, end in zip(ats, ends))
    assert any(m["text"] == "再" for m in clip.marks)


def test_voice_module_roundtrips_marks() -> None:
    clip = estimate("先看结论。", "zh")
    module = voice_module({"s1": clip})
    data = json.loads(module.split("=", 1)[1].strip().rstrip(";"))
    assert data["s1"]["marks"] == clip.marks
    parsed = clips_from_voice_module(module)
    assert parsed["s1"].marks == clip.marks


def test_speak_collects_word_boundaries(monkeypatch) -> None:
    class FakeCommunicate:
        def __init__(self, text: str, voice: str) -> None:
            self.text = text

        async def stream(self):
            yield {"type": "audio", "data": b"\x00" * 6000}
            yield {"type": "SentenceBoundary", "offset": 0, "text": "你好世界。"}
            yield {"type": "WordBoundary", "offset": 0, "duration": 1_000_000, "text": "你好"}
            yield {"type": "WordBoundary", "offset": 2_000_000, "duration": 1_000_000, "text": "世界"}

    monkeypatch.setitem(sys.modules, "edge_tts", SimpleNamespace(Communicate=FakeCommunicate))
    clip = asyncio.run(narration.speak("你好世界。", "zh-CN-Test"))
    # 6000 bytes at 6000 bytes/s = 1s = 30 frames. 2_000_000 ticks = 0.2s = 6 frames.
    assert clip.frames == 30
    assert [m["text"] for m in clip.marks] == ["你好", "世界"]
    assert clip.marks[0]["at"] == 0
    assert clip.marks[1]["at"] == 6
    assert clip.marks[1]["end"] >= clip.marks[1]["at"] + 1


def test_measured_frames_from_marks_beats_captions() -> None:
    text = "先看焦点。再看半径。"
    marks = [
        {"at": 0, "end": 10, "text": "先看焦点"},
        {"at": 22, "end": 34, "text": "再看半径"},
    ]
    beats = [
        {"say": "先看焦点。", "reveal": [0]},
        {"say": "再看半径。", "reveal": [1]},
    ]
    clip = Clip(text=text, frames=60, captions=[(0, text)], marks=marks)
    # Only ONE caption: sentence-boundary matching cannot split it, marks can.
    assert measured_frames_from_marks(beats, clip.marks, clip.frames) == [0, 22]

    spec = normalize_lesson_spec(
        {
            "title": "t",
            "narration": [{"id": "s1", "text": text}],
            "scenes": [
                {
                    "voice": "s1",
                    "heading": "h",
                    "blocks": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}],
                    "beats": beats,
                }
            ],
        }
    ).spec
    assert spec is not None
    diagnostics = stamp_beats(spec, {"s1": clip})
    scene = spec["scenes"][0]
    lead = 10
    assert scene["beats"][0]["atFrames"] == lead + 0
    assert scene["beats"][1]["atFrames"] == lead + 22
    assert "beat-timing-from-marks" in [d.code for d in diagnostics]


def test_probe_validates_marks_gracefully() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "Lesson.tsx").write_text(
            'import spec from "./lesson-spec.json";\n'
            'import {SpecLesson} from "./scene_spec";\n'
            "export const Lesson = () => <SpecLesson spec={spec} />;\n",
            encoding="utf-8",
        )
        (root / "scene_spec.tsx").write_text(
            "export function buildScenes() { return []; }\n"
            "export const SpecLesson = () => null;\n",
            encoding="utf-8",
        )
        (root / "kit.tsx").write_text(
            "export const Stage = () => null;\nexport const Scenes = () => null;\n",
            encoding="utf-8",
        )
        (root / "china_outline.json").write_text("{}", encoding="utf-8")
        spec = {
            "scenes": [
                {"voice": "s1", "frames": 90, "blocks": [{"type": "text", "text": "a"}]}
            ]
        }
        (root / "lesson-spec.json").write_text(json.dumps(spec), encoding="utf-8")
        # Bad order + out-of-range mark: warnings only, never fails the build.
        voice = (
            'export const VOICE = {"s1":{"text":"a","frames":90,'
            '"captions":[{"at":0,"text":"a"}],'
            '"marks":[{"at":30,"end":40,"text":"a"},{"at":10,"end":20,"text":"b"},'
            '{"at":80,"end":120,"text":"c"}]}};\n'
        )
        (root / "voice.ts").write_text(voice, encoding="utf-8")
        report = probe_workdir(root, spec)
        codes = [d.code for d in report.diagnostics]
        assert report.ok
        assert "mark-order" in codes
        assert "mark-out-of-range" in codes
