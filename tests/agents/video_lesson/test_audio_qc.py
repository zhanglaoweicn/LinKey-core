"""Audio-level QC: synthetic PCM/WAV measurements and integration diagnostics."""

from __future__ import annotations

import io
import math
import struct
import wave
from types import SimpleNamespace

from deeptutor.agents.video_lesson import audio_qc


def _wav(seconds: float, amplitude: float, frequency: float = 440.0) -> bytes:
    rate = audio_qc.SAMPLE_RATE
    frames = int(seconds * rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        for index in range(frames):
            value = amplitude * math.sin(2 * math.pi * frequency * index / rate)
            wav.writeframesraw(struct.pack("<h", int(max(-1.0, min(1.0, value)) * 32767)))
    return buf.getvalue()


def test_analyze_samples_reports_levels_silence_and_clipping() -> None:
    rate = 1000
    tone = [0.5 * math.sin(2 * math.pi * 20 * i / rate) for i in range(rate)]
    stats = audio_qc.analyze_samples(tone, sample_rate=rate)
    assert abs(stats.seconds - 1.0) < 1e-6
    assert -7.0 < stats.peak_dbfs < -5.5
    assert -10.5 < stats.rms_dbfs < -8.0
    assert stats.silence_ratio == 0.0
    assert stats.clipped_ratio == 0.0

    silent = audio_qc.analyze_samples([0.0] * rate, sample_rate=rate)
    assert silent.peak_dbfs == -120.0
    assert silent.silence_ratio == 1.0

    clipped = audio_qc.analyze_samples([1.0, -1.0] * (rate // 2), sample_rate=rate)
    assert clipped.peak_dbfs == 0.0
    assert clipped.clipped_ratio == 1.0


def test_wav_decode_does_not_need_ffmpeg(monkeypatch) -> None:
    monkeypatch.setattr(audio_qc.shutil, "which", lambda _name: None)
    data = _wav(0.4, 0.25)
    samples = audio_qc.decode_pcm(data)
    assert samples is not None and len(samples) == int(0.4 * audio_qc.SAMPLE_RATE)
    stats = audio_qc.analyze_audio(data)
    assert stats is not None
    assert stats.silence_ratio == 0.0
    assert -14.0 < stats.peak_dbfs < -11.0


def test_analyze_narration_flags_silent_quiet_and_missing_audio() -> None:
    clips = {
        "s1": SimpleNamespace(audio=_wav(0.8, 0.4)),
        "s2": SimpleNamespace(audio=_wav(0.8, 0.015)),
        "s3": SimpleNamespace(audio=_wav(0.8, 0.0)),
        "s4": SimpleNamespace(audio=None),
    }
    spec = {
        "scenes": [
            {"voice": "s1"},
            {"voice": "s2"},
            {"voice": "s3"},
            {"voice": "s4"},
        ]
    }
    report = audio_qc.analyze_narration(clips, spec)
    assert set(report.stats) == {"s1", "s2", "s3"}
    codes = [item["path"] for item in report.diagnostics]
    assert "scene 2:s2" in codes
    assert "scene 3:s3" in codes
    assert all(item["severity"] == "warn" for item in report.diagnostics)
    assert report.ok is True
    data = report.to_dict()
    assert data["clips"]["s3"]["silence_ratio"] == 1.0


def test_analyze_narration_no_audio_is_noop() -> None:
    report = audio_qc.analyze_narration({"s1": SimpleNamespace(audio=None)}, {})
    assert report.stats == {}
    assert report.diagnostics == []


def test_analyze_narration_flags_fast_and_slow_speech() -> None:
    # 20 chars in 1.6 s -> 12.5 chars/s (too fast); 10 chars in 10 s -> 1.0 (borderline)
    clips = {
        "fast": SimpleNamespace(audio=_wav(1.6, 0.4), text="一二三四五六七八九十一二三四五六七八九十"),
        "slow": SimpleNamespace(audio=_wav(12.0, 0.4), text="一二三四五六七八九十"),
    }
    spec = {"scenes": [{"voice": "fast"}, {"voice": "slow"}]}
    report = audio_qc.analyze_narration(clips, spec)
    messages = " ".join(item["message"] for item in report.diagnostics)
    assert "语速偏快" in messages
    assert "语速偏慢" in messages


def test_mixed_chinese_and_latin_words_do_not_overcount_speech_rate() -> None:
    # Spoken in ~2 s: 9 CJK chars + one Latin word -> ~5 units/s, not 8+.
    clips = {"s1": SimpleNamespace(audio=_wav(2.0, 0.4), text="这是 AgentPlan 语音合成测试。")}
    report = audio_qc.analyze_narration(clips, {"scenes": [{"voice": "s1"}]})
    assert not any("语速偏快" in item["message"] for item in report.diagnostics)
