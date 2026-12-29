"""Audio-level QC for generated narration clips.

Borrowed from fframes' audio-analysis workflow: measure every narration clip,
flag silent / overly quiet / clipped clips and large per-scene level gaps, and
record the report next to the lesson without ever blocking generation.

The check is fail-open: no ffmpeg, an undecodable clip, or missing audio simply
skips that clip. Pure metric computation is separated from decoding so tests
can feed synthetic PCM/WAV data without external processes.
"""

from __future__ import annotations

import io
import math
import os
import re
import shutil
import subprocess  # nosec B404 - fixed argv, local pipe
import sys
import wave
from array import array
from dataclasses import dataclass
from typing import Any, Mapping

SAMPLE_RATE = 16_000
SILENCE_DBFS = -50.0
QUIET_GAP_DB = 8.0
CLIP_PEAK_DBFS = -1.0
MIN_CLIP_SECONDS = 0.20
FAST_CHARS_PER_SECOND = 6.5
SLOW_CHARS_PER_SECOND = 1.0
MIN_RATE_CHARS = 8
MAX_DIAGNOSTICS = 8

#: RMS window used for silence/clipping estimates (20 ms at 16 kHz).
_WINDOW_SAMPLES = SAMPLE_RATE // 50


@dataclass(frozen=True)
class ClipAudioStats:
    seconds: float
    peak_dbfs: float
    rms_dbfs: float
    silence_ratio: float
    clipped_ratio: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "seconds": round(self.seconds, 3),
            "peak_dbfs": round(self.peak_dbfs, 1),
            "rms_dbfs": round(self.rms_dbfs, 1),
            "silence_ratio": round(self.silence_ratio, 3),
            "clipped_ratio": round(self.clipped_ratio, 4),
        }


@dataclass
class AudioQCReport:
    stats: dict[str, ClipAudioStats]
    diagnostics: list[dict[str, Any]]

    @property
    def ok(self) -> bool:
        return not any(d.get("severity") == "error" for d in self.diagnostics)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "clips": {key: value.as_dict() for key, value in self.stats.items()},
            "diagnostics": self.diagnostics,
        }


def _dbfs(value: float) -> float:
    """Decibels relative to full scale; silence maps to the floor."""
    if value <= 1e-9:
        return -120.0
    return 20.0 * math.log10(min(1.0, value))


def _decode_wav(audio: bytes) -> tuple[list[float], int] | None:
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            channels = max(1, wav.getnchannels())
            width = wav.getsampwidth()
            rate = wav.getframerate()
            frames = wav.readframes(wav.getnframes())
    except Exception:  # noqa: BLE001 - not a WAV / truncated
        return None
    if width == 1:
        values = [(b - 128) / 128.0 for b in frames]
    elif width == 2:
        pcm = array("h")
        pcm.frombytes(frames[: len(frames) - len(frames) % 2])
        if sys.byteorder != "little":
            pcm.byteswap()
        values = [sample / 32768.0 for sample in pcm]
    elif width == 4:
        pcm = array("i")
        pcm.frombytes(frames[: len(frames) - len(frames) % 4])
        if sys.byteorder != "little":
            pcm.byteswap()
        values = [sample / 2147483648.0 for sample in pcm]
    else:
        return None
    if channels > 1:
        # Mono mix: decode-to-mono already done by ffmpeg; WAV fallback folds
        # interleaved channels so tests and local WAV clips get the same scale.
        values = [
            sum(values[i : i + channels]) / channels
            for i in range(0, len(values) - channels + 1, channels)
        ]
    return values, rate


def decode_pcm(audio: bytes, *, sample_rate: int = SAMPLE_RATE) -> list[float] | None:
    """Decode compressed audio bytes to mono floats via ffmpeg; fail-open."""
    if not audio:
        return None
    wav = _decode_wav(audio)
    if wav is not None:
        values, rate = wav
        if rate == sample_rate:
            return values
        # Simple resample is unnecessary for level metrics; keep values.
        return values
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    try:
        proc = subprocess.run(  # nosec B603 - fixed args, bytes through stdin
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                "pipe:0",
                "-f",
                "s16le",
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "pipe:1",
            ],
            input=audio,
            capture_output=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    pcm = array("h")
    pcm.frombytes(proc.stdout[: len(proc.stdout) - len(proc.stdout) % 2])
    if sys.byteorder != "little":
        pcm.byteswap()
    return [sample / 32768.0 for sample in pcm]


def analyze_samples(samples: list[float], *, sample_rate: int = SAMPLE_RATE) -> ClipAudioStats:
    """Compute duration, peak/RMS dBFS, silence and clipping ratios."""
    total = len(samples)
    if total == 0:
        return ClipAudioStats(0.0, -120.0, -120.0, 1.0, 0.0)
    peak = max(abs(value) for value in samples)
    mean_square = sum(value * value for value in samples) / total
    rms = math.sqrt(mean_square)
    window = max(1, min(_WINDOW_SAMPLES, total))
    silence_threshold = 10.0 ** (SILENCE_DBFS / 20.0)
    silent_windows = 0
    windows = 0
    clipped = 0
    for index in range(0, total, window):
        chunk = samples[index : index + window]
        if not chunk:
            continue
        windows += 1
        chunk_rms = math.sqrt(sum(value * value for value in chunk) / len(chunk))
        if chunk_rms < silence_threshold:
            silent_windows += 1
        clipped += sum(1 for value in chunk if abs(value) >= 0.999)
    return ClipAudioStats(
        seconds=total / float(sample_rate or SAMPLE_RATE),
        peak_dbfs=_dbfs(peak),
        rms_dbfs=_dbfs(rms),
        silence_ratio=silent_windows / max(1, windows),
        clipped_ratio=clipped / float(total),
    )


def analyze_audio(audio: bytes, *, sample_rate: int = SAMPLE_RATE) -> ClipAudioStats | None:
    # WAV decoding preserves the native rate. Use it for seconds and silence windows.
    wav = _decode_wav(audio) if audio.startswith(b"RIFF") else None
    if wav is not None:
        values, rate = wav
        return analyze_samples(values, sample_rate=rate)
    samples = decode_pcm(audio, sample_rate=sample_rate)
    if samples is None:
        return None
    return analyze_samples(samples, sample_rate=sample_rate)


def _scene_map(spec: Mapping[str, Any] | None) -> dict[str, int]:
    out: dict[str, int] = {}
    if not isinstance(spec, Mapping):
        return out
    for index, scene in enumerate(spec.get("scenes") or []):
        if not isinstance(scene, Mapping):
            continue
        voice = str(scene.get("voice") or "")
        if voice:
            out[voice] = index + 1
    return out


_LATIN_WORD = re.compile(r"[A-Za-z0-9]+")


def _speech_units(text: str) -> float:
    """Approximate spoken load: CJK chars count 1, Latin/number words 1.5."""
    raw = str(text or "")
    words = len(_LATIN_WORD.findall(raw))
    cjk = sum(1 for ch in _LATIN_WORD.sub("", raw) if ch.isalnum())
    return cjk + words * 1.5


def analyze_narration(
    clips: Mapping[str, Any], spec: Mapping[str, Any] | None = None
) -> AudioQCReport:
    """Measure each clip with audio and return advisory diagnostics.

    Diagnostic levels are always ``warn``: audio level hints are useful for
    manual review but should not trigger an expensive lesson rewrite.
    """
    scene_by_voice = _scene_map(spec)
    stats: dict[str, ClipAudioStats] = {}
    for clip_id, clip in clips.items():
        audio = getattr(clip, "audio", None)
        if not audio:
            continue
        measured = analyze_audio(bytes(audio))
        if measured is not None:
            stats[str(clip_id)] = measured
    if not stats:
        return AudioQCReport({}, [])

    diagnostics: list[dict[str, Any]] = []

    def add(clip_id: str, message: str) -> None:
        if len(diagnostics) >= MAX_DIAGNOSTICS:
            return
        scene = scene_by_voice.get(clip_id, 0)
        diagnostics.append(
            {
                "severity": "warn",
                "code": "audio-qc",
                "path": f"scene {scene}:{clip_id}" if scene else f"clip:{clip_id}",
                "message": message,
            }
        )

    voiced_rms = [
        item.rms_dbfs for item in stats.values() if item.silence_ratio < 0.95 and item.rms_dbfs > -90
    ]
    voiced_rms.sort()
    median_rms = voiced_rms[len(voiced_rms) // 2] if voiced_rms else None

    for clip_id, item in stats.items():
        scene = scene_by_voice.get(clip_id, 0)
        where = f"第{scene}幕" if scene else f"旁白 {clip_id}"
        if item.seconds < MIN_CLIP_SECONDS:
            add(clip_id, f"{where}音频过短（{item.seconds:.2f}s），可能没有完整读出。")
        if item.silence_ratio >= 0.90:
            add(clip_id, f"{where}音频几乎静音（静音占比 {item.silence_ratio:.0%}）。")
            continue
        if item.peak_dbfs <= -35.0:
            add(clip_id, f"{where}音量过低（峰值 {item.peak_dbfs:.1f} dBFS）。")
        if item.peak_dbfs > CLIP_PEAK_DBFS and item.clipped_ratio > 0.002:
            add(
                clip_id,
                f"{where}出现削波（峰值 {item.peak_dbfs:.1f} dBFS，削波样本 {item.clipped_ratio:.2%}）。",
            )
        clip = clips.get(clip_id)
        text = str(getattr(clip, "text", "") or "")
        chars = _speech_units(text)
        if chars >= MIN_RATE_CHARS and item.seconds > 0:
            rate = chars / item.seconds
            if rate > FAST_CHARS_PER_SECOND:
                add(
                    clip_id,
                    f"{where}语速偏快（{rate:.1f} 单位/秒，{item.seconds:.1f}s 讲约 {chars:g} 单位）。",
                )
            elif rate < SLOW_CHARS_PER_SECOND:
                add(
                    clip_id,
                    f"{where}语速偏慢（{rate:.1f} 单位/秒，{item.seconds:.1f}s 讲约 {chars:g} 单位）。",
                )
        if median_rms is not None and item.rms_dbfs < median_rms - QUIET_GAP_DB:
            add(
                clip_id,
                f"{where}明显比其他旁白小 {median_rms - item.rms_dbfs:.1f} dB（RMS {item.rms_dbfs:.1f} dBFS）。",
            )
    return AudioQCReport(stats, diagnostics)


__all__ = [
    "AudioQCReport",
    "ClipAudioStats",
    "analyze_audio",
    "analyze_narration",
    "analyze_samples",
    "decode_pcm",
]
