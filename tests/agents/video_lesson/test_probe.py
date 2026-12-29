"""Static pre-build probe: files, voice module, captions, timeline errors."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile

from deeptutor.agents.video_lesson.probe import probe_workdir

SPEC = {
    "scenes": [
        {"voice": "s1", "frames": 90, "blocks": [{"type": "text", "text": "a"}]},
    ]
}


def _write(root: Path, name: str, text: str) -> None:
    (root / name).write_text(text, encoding="utf-8")


def _make_workdir(root: Path, *, voice: str | None = None, spec: dict | None = None) -> Path:
    _write(
        root,
        "Lesson.tsx",
        'import spec from "./lesson-spec.json";\n'
        'import {SpecLesson} from "./scene_spec";\n'
        "export const Lesson = () => <SpecLesson spec={spec} />;\n",
    )
    _write(
        root,
        "scene_spec.tsx",
        "export function buildScenes() { return []; }\n"
        "export const SpecLesson = () => null;\n",
    )
    _write(root, "kit.tsx", "export const Stage = () => null;\nexport const Scenes = () => null;\n")
    _write(root, "china_outline.json", "{}")
    _write(root, "lesson-spec.json", json.dumps(spec or SPEC, ensure_ascii=False))
    if voice is None:
        voice = (
            'export const VOICE = {"s1":{"text":"a","frames":90,'
            '"captions":[{"at":0,"text":"a"}]}};\n'
        )
    _write(root, "voice.ts", voice)
    return root


def _codes(report):
    return [item.code for item in report.diagnostics]


def test_valid_workdir_passes():
    with tempfile.TemporaryDirectory() as tmp:
        report = probe_workdir(_make_workdir(Path(tmp)), SPEC)
        assert report.ok
        assert not report.error_messages()


def test_missing_kit_is_an_error():
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_workdir(Path(tmp))
        (root / "kit.tsx").unlink()
        report = probe_workdir(root, SPEC)
        assert not report.ok
        assert "missing-file" in _codes(report)


def test_missing_voice_clip_is_an_error():
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_workdir(Path(tmp), voice='export const VOICE = {};\n')
        report = probe_workdir(root, SPEC)
        assert not report.ok
        assert "missing-voice-clip" in _codes(report)


def test_bad_lesson_entry_is_an_error():
    with tempfile.TemporaryDirectory() as tmp:
        root = _make_workdir(Path(tmp))
        _write(root, "Lesson.tsx", "export const Lesson = () => null;\n")
        report = probe_workdir(root, SPEC)
        assert not report.ok
        assert "bad-lesson-entry" in _codes(report)


def test_non_increasing_captions_warn():
    with tempfile.TemporaryDirectory() as tmp:
        voice = (
            'export const VOICE = {"s1":{"text":"a","frames":90,'
            '"captions":[{"at":20,"text":"a"},{"at":10,"text":"b"}]}};\n'
        )
        report = probe_workdir(_make_workdir(Path(tmp), voice=voice), SPEC)
        assert "caption-order" in _codes(report)


def test_timeline_errors_are_propagated():
    with tempfile.TemporaryDirectory() as tmp:
        report = probe_workdir(_make_workdir(Path(tmp)), SPEC, timeline_errors=["missing narration"])
        assert not report.ok
        assert "timeline" in _codes(report)


def test_unparseable_voice_is_an_error():
    with tempfile.TemporaryDirectory() as tmp:
        report = probe_workdir(_make_workdir(Path(tmp), voice="not a module\n"), SPEC)
        assert not report.ok
        assert "bad-voice" in _codes(report)


def test_empty_scene_warns():
    spec = {"scenes": [{"voice": "s1", "frames": 90, "blocks": []}]}
    with tempfile.TemporaryDirectory() as tmp:
        voice = (
            'export const VOICE = {"s1":{"text":"a","frames":90,'
            '"captions":[{"at":0,"text":"a"}]}};\n'
        )
        report = probe_workdir(_make_workdir(Path(tmp), voice=voice, spec=spec), spec)
        assert "empty-scene" in _codes(report)


def test_non_data_audio_src_warns():
    with tempfile.TemporaryDirectory() as tmp:
        voice = (
            'export const VOICE = {"s1":{"text":"a","frames":90,'
            '"captions":[{"at":0,"text":"a"}],"src":"https://example.test/a.mp3"}};\n'
        )
        report = probe_workdir(_make_workdir(Path(tmp), voice=voice), SPEC)
        assert "bad-audio-src" in _codes(report)


def test_voice_without_audio_warns():
    with tempfile.TemporaryDirectory() as tmp:
        voice = (
            'export const VOICE = {"s1":{"text":"a","frames":90,'
            '"captions":[{"at":0,"text":"a"}]}};\n'
        )
        report = probe_workdir(_make_workdir(Path(tmp), voice=voice), SPEC)
        assert report.ok
        assert "silent-voice" in _codes(report)
