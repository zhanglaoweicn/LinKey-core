"""Static pre-build probe for a video lesson workdir.

The Remotion build is the expensive step. This probe checks the artifacts the
build will consume — fixed renderer files, lesson spec, generated ``voice.ts`` —
so missing narration, malformed captions, or an oversized inline audio track fail
with a precise message instead of a generic build error.

Pure: standard library only; no Node/Remotion execution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

VOICE_PREFIX = "export const VOICE = "
VOICE_WARN_CHARS = 6_000_000      # ~4.5 MB of base64 audio; player still works, but slow
VOICE_ERROR_CHARS = 20_000_000    # ~15 MB; a lesson this size is almost certainly wrong
SPEC_WARN_BYTES = 200_000


@dataclass(frozen=True)
class ProbeDiagnostic:
    severity: str  # info | warn | error
    code: str
    message: str
    path: str | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
        }
        if self.path:
            data["path"] = self.path
        return data


@dataclass
class ProbeReport:
    diagnostics: list[ProbeDiagnostic] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(item.severity == "error" for item in self.diagnostics)

    def error_messages(self) -> list[str]:
        return [item.message for item in self.diagnostics if item.severity == "error"]

    def warning_messages(self) -> list[str]:
        return [item.message for item in self.diagnostics if item.severity == "warn"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "diagnostics": [item.as_dict() for item in self.diagnostics],
        }


def _diag(
    diagnostics: list[ProbeDiagnostic],
    severity: str,
    code: str,
    message: str,
    path: str | None = None,
) -> None:
    diagnostics.append(ProbeDiagnostic(severity, code, message, path))


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _parse_voice_module(text: str) -> dict[str, Any] | None:
    index = text.find(VOICE_PREFIX)
    if index < 0:
        return None
    payload = text[index + len(VOICE_PREFIX):].strip().rstrip(";").strip()
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def probe_workdir(
    source_dir: Path,
    spec: Mapping[str, Any],
    *,
    timeline_errors: Sequence[str] = (),
) -> ProbeReport:
    """Check the files and data the Remotion build is about to consume."""
    diagnostics: list[ProbeDiagnostic] = []

    required = (
        "Lesson.tsx",
        "scene_spec.tsx",
        "kit.tsx",
        "lesson-spec.json",
        "voice.ts",
        "china_outline.json",
    )
    for name in required:
        path = source_dir / name
        if not path.is_file():
            _diag(diagnostics, "error", "missing-file", f"Missing {name}.", name)

    lesson = _read_text(source_dir / "Lesson.tsx")
    if lesson:
        if "SpecLesson" not in lesson:
            _diag(diagnostics, "error", "bad-lesson-entry", "Lesson.tsx does not use SpecLesson.", "Lesson.tsx")
        if "lesson-spec.json" not in lesson:
            _diag(diagnostics, "error", "bad-lesson-entry", "Lesson.tsx does not import lesson-spec.json.", "Lesson.tsx")

    renderer = _read_text(source_dir / "scene_spec.tsx")
    if renderer:
        for symbol in ("buildScenes", "SpecLesson"):
            if symbol not in renderer:
                _diag(
                    diagnostics, "error", "bad-renderer",
                    f"scene_spec.tsx does not export {symbol}.", "scene_spec.tsx",
                )

    kit = _read_text(source_dir / "kit.tsx")
    if kit:
        for symbol in ("export const Stage", "export const Scenes"):
            if symbol not in kit:
                _diag(diagnostics, "error", "bad-kit", f"kit.tsx is missing {symbol}.", "kit.tsx")

    spec_path = source_dir / "lesson-spec.json"
    if spec_path.is_file():
        size = spec_path.stat().st_size
        if size > SPEC_WARN_BYTES:
            _diag(
                diagnostics, "warn", "large-spec",
                f"lesson-spec.json is {size // 1024} KB; check for duplicated blocks.", "lesson-spec.json",
            )

    voice_path = source_dir / "voice.ts"
    voice = _parse_voice_module(_read_text(voice_path)) if voice_path.is_file() else None
    scenes = spec.get("scenes")
    scenes = scenes if isinstance(scenes, list) else []
    if voice is None:
        if voice_path.is_file():
            _diag(diagnostics, "error", "bad-voice", "voice.ts is not a parseable VOICE object.", "voice.ts")
    else:
        module_size = voice_path.stat().st_size if voice_path.is_file() else 0
        if module_size > VOICE_ERROR_CHARS:
            _diag(
                diagnostics, "error", "oversized-voice",
                f"voice.ts is {module_size // 1024 // 1024} MB; the inline audio is too large.", "voice.ts",
            )
        elif module_size > VOICE_WARN_CHARS:
            _diag(
                diagnostics, "warn", "large-voice",
                f"voice.ts is {module_size // 1024 // 1024} MB; consider external audio.", "voice.ts",
            )
        for index, scene in enumerate(scenes):
            if not isinstance(scene, dict):
                continue
            voice_id = str(scene.get("voice") or "")
            entry = voice.get(voice_id)
            if not isinstance(entry, dict):
                _diag(
                    diagnostics, "error", "missing-voice-clip",
                    f"Scene {index + 1} has no voice clip for {voice_id!r}.", "voice.ts",
                )
                continue
            frames = entry.get("frames")
            if not isinstance(frames, int) or frames <= 0:
                _diag(
                    diagnostics, "error", "bad-voice-length",
                    f"Voice clip {voice_id!r} has no positive frames.", "voice.ts",
                )
            captions = entry.get("captions")
            if not isinstance(captions, list) or not captions:
                _diag(
                    diagnostics, "warn", "no-captions",
                    f"Voice clip {voice_id!r} has no captions.", "voice.ts",
                )
            else:
                last_at = -1
                for cue_index, cue in enumerate(captions):
                    if not isinstance(cue, dict):
                        _diag(
                            diagnostics, "warn", "bad-caption",
                            f"{voice_id} caption {cue_index} is not an object.", "voice.ts",
                        )
                        continue
                    at = cue.get("at")
                    text = cue.get("text")
                    if not isinstance(at, int) or at < 0 or not isinstance(text, str) or not text.strip():
                        _diag(
                            diagnostics, "warn", "bad-caption",
                            f"{voice_id} caption {cue_index} has no valid at/text.", "voice.ts",
                        )
                        continue
                    if at <= last_at:
                        _diag(
                            diagnostics, "warn", "caption-order",
                            f"{voice_id} captions are not strictly increasing at cue {cue_index}.", "voice.ts",
                        )
                    last_at = at
            marks = entry.get("marks")
            if marks is not None:
                if not isinstance(marks, list):
                    _diag(
                        diagnostics, "warn", "bad-marks",
                        f"Voice clip {voice_id!r} marks is not an array.", "voice.ts",
                    )
                else:
                    last_mark_at = -1
                    for mark_index, mark in enumerate(marks):
                        if not isinstance(mark, dict):
                            _diag(
                                diagnostics, "warn", "bad-mark",
                                f"{voice_id} mark {mark_index} is not an object.", "voice.ts",
                            )
                            continue
                        at = mark.get("at")
                        end = mark.get("end")
                        text = mark.get("text")
                        if (
                            not isinstance(at, int) or isinstance(at, bool) or at < 0
                            or not isinstance(end, int) or isinstance(end, bool) or end <= at
                            or not isinstance(text, str) or not text.strip()
                        ):
                            _diag(
                                diagnostics, "warn", "bad-mark",
                                f"{voice_id} mark {mark_index} has no valid at/end/text.", "voice.ts",
                            )
                            continue
                        if at < last_mark_at:
                            _diag(
                                diagnostics, "warn", "mark-order",
                                f"{voice_id} marks are not ordered at mark {mark_index}.", "voice.ts",
                            )
                        if isinstance(frames, int) and frames > 0 and end > frames:
                            _diag(
                                diagnostics, "warn", "mark-out-of-range",
                                f"{voice_id} mark {mark_index} ends after the clip ({end} > {frames}).",
                                "voice.ts",
                            )
                        last_mark_at = max(last_mark_at, at)
            src = entry.get("src")
            if src is None:
                _diag(
                    diagnostics, "warn", "silent-voice",
                    f"Voice clip {voice_id!r} has no audio; captions only.", "voice.ts",
                )
            elif not isinstance(src, str) or not src.startswith("data:audio/"):
                _diag(
                    diagnostics, "warn", "bad-audio-src",
                    f"Voice clip {voice_id!r} has a non-data audio src.", "voice.ts",
                )

    for message in timeline_errors:
        _diag(diagnostics, "error", "timeline", message, "lesson-timeline.json")

    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        blocks = scene.get("blocks")
        if (not isinstance(blocks, list) or not blocks) and not scene.get("heading"):
            _diag(
                diagnostics, "warn", "empty-scene",
                f"Scene {index + 1} has no heading or blocks.", "lesson-spec.json",
            )

    return ProbeReport(diagnostics)


def write_probe(path: Path, report: ProbeReport) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.to_dict(), ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )


__all__ = [
    "ProbeDiagnostic",
    "ProbeReport",
    "probe_workdir",
    "write_probe",
]
