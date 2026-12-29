"""Narration timing and the generated voice module, without calling the TTS service."""

from __future__ import annotations

import asyncio

from deeptutor.agents.video_lesson import narration
from deeptutor.agents.video_lesson.narration import Clip, NarrationLine, estimate, voice_module


def test_estimate_spaces_captions_by_sentence() -> None:
    clip = estimate("先看结论。再看为什么！", "zh")
    assert [text for _, text in clip.captions] == ["先看结论。", "再看为什么！"]
    assert clip.captions[0][0] == 0 < clip.captions[1][0] < clip.frames
    assert clip.audio is None


def test_narrate_falls_back_to_captions_when_speech_fails(monkeypatch) -> None:
    async def broken(text: str, voice: str) -> Clip:
        raise RuntimeError("offline")

    monkeypatch.setattr(narration, "speak", broken)
    cache: dict = {}
    clips = asyncio.run(narration.narrate([NarrationLine("s1", "一句话。")], "zh", cache))
    assert clips["s1"].audio is None and clips["s1"].captions
    # 失败的估算 clip 不进 cache：否则后续修复轮会一直复用静音版本。
    assert "一句话。" not in cache


def test_narrate_retries_a_previously_failed_line(monkeypatch) -> None:
    async def broken(text: str, voice: str) -> Clip:
        raise RuntimeError("offline")

    monkeypatch.setattr(narration, "speak", broken)
    cache: dict = {}
    lines = [NarrationLine("s1", "一句话。")]
    first = asyncio.run(narration.narrate(lines, "zh", cache))
    assert first["s1"].audio is None

    async def working(text: str, voice: str) -> Clip:
        return Clip(text, 30, [(0, text)], b"ID3")

    monkeypatch.setattr(narration, "speak", working)
    second = asyncio.run(narration.narrate(lines, "zh", cache))
    assert second["s1"].audio == b"ID3"
    assert "一句话。" in cache


def test_voice_module_inlines_audio() -> None:
    module = voice_module(
        {"s1": Clip("a。", 30, [(0, "a。")], b"ID3"), "s2": estimate("b。", "zh")}
    )
    assert module.startswith("export const VOICE = ")
    assert '"src": "data:audio/mpeg;base64,SUQz"' in module
    assert module.count('"src"') == 1


def _tts(monkeypatch, **config) -> None:
    from types import SimpleNamespace

    from deeptutor.services.config import provider_runtime

    monkeypatch.setattr(
        provider_runtime, "resolve_tts_runtime_config", lambda: SimpleNamespace(**config)
    )


def test_settings_edge_voice_is_used_for_its_language(monkeypatch) -> None:
    _tts(monkeypatch, provider_name="edge", voice="en-US-AndrewMultilingualNeural")
    assert narration._configured_voice("en") == "en-US-AndrewMultilingualNeural"
    assert narration._configured_voice("zh") is None


def test_settings_edge_voice_matches_languages_beyond_zh_and_en(monkeypatch) -> None:
    _tts(monkeypatch, provider_name="edge", voice="fr-FR-DeniseNeural")
    assert narration._configured_voice("fr") == "fr-FR-DeniseNeural"
    assert narration._configured_voice("en") is None

    _tts(monkeypatch, provider_name="edge", voice="en-US-AndrewMultilingualNeural")
    assert narration._configured_voice("fr") is None
    assert narration._configured_voice("pt") is None


def test_non_edge_tts_settings_keep_the_default_voice(monkeypatch) -> None:
    _tts(monkeypatch, provider_name="openai", voice="alloy")
    assert narration._configured_voice("en") is None


def test_settings_tts_provider_is_used_before_edge(monkeypatch) -> None:
    async def settings(text: str) -> Clip:
        return Clip(text, 30, [(0, text)], b"SETTINGS")

    async def edge(text: str, voice: str) -> Clip:
        raise AssertionError("Edge must not be called when the Settings provider works")

    monkeypatch.setattr(narration, "_settings_provider", lambda: "openai")
    monkeypatch.setattr(narration, "speak_with_settings", settings)
    monkeypatch.setattr(narration, "speak", edge)
    clips = asyncio.run(narration.narrate([NarrationLine("s1", "One line.")], "en"))
    assert clips["s1"].audio == b"SETTINGS"


def test_settings_tts_failure_falls_back_to_edge(monkeypatch) -> None:
    async def settings(text: str) -> Clip:
        raise RuntimeError("provider down")

    async def edge(text: str, voice: str) -> Clip:
        return Clip(text, 30, [(0, text)], b"EDGE")

    monkeypatch.setattr(narration, "_settings_provider", lambda: "openai")
    monkeypatch.setattr(narration, "speak_with_settings", settings)
    monkeypatch.setattr(narration, "speak", edge)
    monkeypatch.setattr(narration.importlib.util, "find_spec", lambda name: object())
    clips = asyncio.run(narration.narrate([NarrationLine("s1", "One line.")], "en"))
    assert clips["s1"].audio == b"EDGE"


def test_settings_tts_failure_is_circuit_broken_for_the_lesson(monkeypatch) -> None:
    calls = {"settings": 0, "edge": 0}

    async def settings(text: str) -> Clip:
        calls["settings"] += 1
        raise RuntimeError("resource not entitled")

    async def edge(text: str, voice: str) -> Clip:
        calls["edge"] += 1
        return Clip(text, 30, [(0, text)], b"EDGE")

    monkeypatch.setattr(narration, "_settings_provider", lambda: "volcengine_speech")
    monkeypatch.setattr(narration, "speak_with_settings", settings)
    monkeypatch.setattr(narration, "speak", edge)
    monkeypatch.setattr(narration.importlib.util, "find_spec", lambda name: object())
    lines = [NarrationLine(f"s{i}", f"Line {i}.") for i in range(1, 6)]
    clips = asyncio.run(narration.narrate(lines, "en"))
    assert calls["settings"] == 1
    assert calls["edge"] == 5
    assert all(clips[f"s{i}"].audio == b"EDGE" for i in range(1, 6))


def test_edge_settings_leave_narration_to_edge(monkeypatch) -> None:
    _tts(monkeypatch, provider_name="edge", voice="en-US-AvaNeural")
    assert narration._settings_provider() is None


def test_settings_pcm_preserves_input_rate_and_channels(monkeypatch):
    from deeptutor.agents.video_lesson import narration

    calls = []

    async def synthesize(*args, **kwargs):
        return b"\0" * 3200, "audio/pcm;rate=16000;channels=2"

    async def convert(args, data):
        calls.append(args)
        return b"\0" * 4800

    monkeypatch.setattr("deeptutor.services.voice.synthesize_speech", synthesize)
    monkeypatch.setattr(narration, "_ffmpeg", convert)
    asyncio.run(narration.speak_with_settings("Hello"))
    assert calls[0][:8] == ["-f", "s16le", "-ar", "16000", "-ac", "2", "-i", "pipe:0"]


def test_ffmpeg_is_killed_and_reaped_when_cancelled(monkeypatch):
    from deeptutor.agents.video_lesson import narration

    class Process:
        returncode = None
        killed = waited = False

        async def communicate(self, data):
            raise asyncio.CancelledError

        def kill(self):
            self.killed = True

        async def wait(self):
            self.waited = True

    proc = Process()

    async def create(*args, **kwargs):
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", create)

    async def check():
        try:
            await narration._ffmpeg([], b"audio")
        except asyncio.CancelledError:
            pass
        else:
            raise AssertionError("cancellation was swallowed")

    asyncio.run(check())
    assert proc.killed and proc.waited


def test_lesson_limits_requests_keeps_original_math_and_reuses_audio(monkeypatch):
    calls = []
    active = peak = 0

    async def synth(text, *, strip_markdown):
        nonlocal active, peak
        assert strip_markdown
        calls.append(text)
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0.005)
        active -= 1
        return b"audio", "audio/mpeg"

    async def convert(args, data):
        return bytes(4800)

    monkeypatch.setattr(narration, "_settings_provider", lambda: "volcengine_speech")
    monkeypatch.setattr(narration.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr("deeptutor.services.voice.synthesize_speech", synth)
    monkeypatch.setattr(narration, "_ffmpeg", convert)
    lines = [NarrationLine(str(i), f"第{i}步。$x^2$。再试试。再试试。") for i in range(4)]
    lines.append(NarrationLine("again", lines[0].text))
    clips = asyncio.run(narration.narrate(lines, "zh"))
    assert 1 < peak <= 4
    assert len(calls) == 12
    assert clips["again"].audio == clips["0"].audio
    assert [s for _, s in clips["0"].captions] == ["第0步。", "$x^2$。", "再试试。", "再试试。"]


def test_failed_sentence_cancels_siblings(monkeypatch):
    import pytest
    stopped = []

    async def synth(text, **kwargs):
        if text == "失败。":
            await asyncio.sleep(0)
            raise RuntimeError("unavailable")
        try:
            await asyncio.sleep(10)
        finally:
            stopped.append(text)

    monkeypatch.setattr("deeptutor.services.voice.synthesize_speech", synth)

    async def run():
        with pytest.raises(RuntimeError):
            await narration.speak_with_settings("失败。取消。排队。")
        assert "取消。" in stopped
        assert not (asyncio.all_tasks() - {asyncio.current_task()})

    asyncio.run(run())
