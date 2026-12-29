"""Pure lesson timeline compiler.

Input: a normalized LessonSpec (``lesson_spec.normalize_lesson_spec``) and the
narration clips produced by ``narration.narrate``. Output: a renderer-independent
timeline IR with per-scene start/duration, subtitle cues, and diagnostics.

This mirrors the timing contract the Remotion kit already uses
(``sceneLength = max(frames, LEAD + clip.frames + 20)`` at 30 fps) so the
Python side can validate timing, subtitles, and scene length *before* the Node
build. It does not render and does not import React/Node. The renderer can keep
consuming ``lesson-spec.json`` + ``voice.ts`` unchanged; ``lesson-timeline.json``
is a diagnostic/manifest artifact for now and the contract for future passes.

Pure: standard library + the narration ``Clip`` dataclass.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
from typing import Any, Mapping

from .narration import FPS, split_captions

TIMELINE_SCHEMA = "linkey.lessonTimeline"
TIMELINE_VERSION = 1
TIMELINE_COMPILER = "linkey-lesson-timeline"

LEAD_FRAMES = 10
TAIL_FRAMES = 20
DEFAULT_FRAMES = 180
LONG_SCENE_MS = 60_000
LONG_CUE_CHARS = 80

# Layout budget mirrored from remotion/scene_spec.tsx:
# content starts at y=280 with a heading, 200 without; each block is stacked with
# a 20px gap; the caption band starts at y=860, so content below that collides.
CAPTION_TOP = 860
CONTENT_START_WITH_HEADING = 280
CONTENT_START_WITHOUT_HEADING = 200
BLOCK_GAP = 20


@dataclass(frozen=True)
class TimelineDiagnostic:
    severity: str  # info | warn | error
    code: str
    message: str
    scene_index: int | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
        }
        if self.scene_index is not None:
            data["scene_index"] = self.scene_index
        return data


@dataclass(frozen=True)
class TimelineCue:
    scene_index: int
    voice: str
    at_ms: int
    text: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "scene_index": self.scene_index,
            "voice": self.voice,
            "at_ms": self.at_ms,
            "text": self.text,
        }


@dataclass(frozen=True)
class TimelineScene:
    index: int
    voice: str
    heading: str
    start_ms: int
    duration_ms: int
    planned_frames: int
    audio_frames: int
    has_audio: bool
    block_count: int
    content_bottom_px: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "voice": self.voice,
            "heading": self.heading,
            "start_ms": self.start_ms,
            "duration_ms": self.duration_ms,
            "planned_frames": self.planned_frames,
            "audio_frames": self.audio_frames,
            "has_audio": self.has_audio,
            "block_count": self.block_count,
            "content_bottom_px": self.content_bottom_px,
        }


@dataclass
class LessonTimeline:
    fps: int
    total_ms: int
    scenes: list[TimelineScene] = field(default_factory=list)
    cues: list[TimelineCue] = field(default_factory=list)
    diagnostics: list[TimelineDiagnostic] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": TIMELINE_SCHEMA,
            "version": TIMELINE_VERSION,
            "compiler": TIMELINE_COMPILER,
            "fps": self.fps,
            "total_ms": self.total_ms,
            "scenes": [scene.as_dict() for scene in self.scenes],
            "cues": [cue.as_dict() for cue in self.cues],
            "diagnostics": [item.as_dict() for item in self.diagnostics],
        }

    def error_messages(self) -> list[str]:
        return [item.message for item in self.diagnostics if item.severity == "error"]


def _frames(clip: Any, default: int = 0) -> int:
    value = getattr(clip, "frames", None)
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)) and value > 0:
        return int(value)
    return default


def _captions(clip: Any) -> list[tuple[int, str]]:
    raw = getattr(clip, "captions", None)
    if not isinstance(raw, list):
        return []
    out: list[tuple[int, str]] = []
    for item in raw:
        if isinstance(item, (tuple, list)) and len(item) == 2:
            at, text = item
            if isinstance(at, (int, float)) and isinstance(text, str) and text.strip():
                out.append((max(0, int(at)), text.strip()))
    return out


def _has_audio(clip: Any) -> bool:
    return bool(getattr(clip, "audio", None))


def _ms(frames: int) -> int:
    return round(frames * 1000 / FPS)


def estimate_block_height(block: Mapping[str, Any]) -> int:
    """Mirror scene_spec.tsx's blockHeight so Python can budget the vertical stack."""
    kind = str(block.get("type") or "text")
    text = str(block.get("text") or block.get("value") or "")
    if kind == "text":
        return min(260, 80 + math.ceil(len(text) / 38) * 44)
    if kind == "formula":
        return 130
    if kind == "bullets":
        items = block.get("items")
        return 50 + (len(items) if isinstance(items, list) else 0) * 54
    if kind == "card":
        return 190
    if kind == "flow":
        steps = block.get("steps")
        return 80 + (len(steps) if isinstance(steps, list) else 0) * 96
    if kind == "table":
        rows = block.get("rows")
        return 90 + (len(rows) if isinstance(rows, list) else 0) * 56
    if kind == "chart":
        return 380
    if kind == "numberline":
        return 190
    if kind == "chemEq":
        return 150
    if kind == "circuit":
        return 360
    if kind in {"geometry", "optics"}:
        return 500
    if kind in {"solid", "plot", "force"}:
        return 480
    # 学科图元（2026-12-11）。漏掉这一段时 Python 一律按 120 估算，而渲染器按
    # 400–440 画，纵向预算整整少算一幅图的高度 —— 溢出只在出帧时才看得见。
    if kind == "chinaMap":
        return 480
    if kind == "pedigree":
        return 440
    if kind == "illustration":
        return 500
    if kind == "labeled":
        # 480 是设计空间的高度：底图要装得下，标注也要有上下分层的余地。
        return 480
    if kind in {"timeline", "tree"}:
        return 400
    if kind == "particle":
        return 380
    if kind == "venn":
        return 360
    return 120


def estimate_content_bottom(scene: Mapping[str, Any]) -> int:
    """Estimated y of the last block's bottom, using the renderer's stack rules."""
    heading = str(scene.get("heading") or "").strip()
    y = CONTENT_START_WITH_HEADING if heading else CONTENT_START_WITHOUT_HEADING
    blocks = scene.get("blocks")
    if not isinstance(blocks, list):
        return y
    for block in blocks:
        if not isinstance(block, dict):
            continue
        y += estimate_block_height(block) + BLOCK_GAP
    return y - BLOCK_GAP if blocks else y


def compile_lesson_timeline(
    spec: Mapping[str, Any],
    clips: Mapping[str, Any] | None = None,
) -> LessonTimeline:
    """Compile a normalized lesson spec + narration clips into a timeline IR."""
    clips = clips or {}
    scenes_in = spec.get("scenes")
    scenes_in = scenes_in if isinstance(scenes_in, list) else []

    scenes: list[TimelineScene] = []
    cues: list[TimelineCue] = []
    diagnostics: list[TimelineDiagnostic] = []

    cursor_frames = 0
    for index, raw in enumerate(scenes_in):
        if not isinstance(raw, dict):
            continue
        voice = str(raw.get("voice") or "")
        heading = str(raw.get("heading") or "")
        planned = int(raw.get("frames") or DEFAULT_FRAMES)
        blocks = raw.get("blocks")
        block_count = len(blocks) if isinstance(blocks, list) else 0
        content_bottom = estimate_content_bottom(raw)
        if content_bottom > 1000:
            # 明显压到字幕带：这不是“可能挤”，而是必然看不清，必须回炉改 spec。
            diagnostics.append(TimelineDiagnostic(
                "error", "layout-overflow-critical",
                f"Scene {index + 1} estimated content bottom {content_bottom}px leaves "
                f"no room above the caption top {CAPTION_TOP}px; remove a block or split "
                "the scene.",
                index,
            ))
        elif content_bottom > CAPTION_TOP:
            diagnostics.append(TimelineDiagnostic(
                "warn", "layout-overflow",
                f"Scene {index + 1} estimated content bottom {content_bottom}px exceeds "
                f"the caption top {CAPTION_TOP}px; shorten text or split blocks.",
                index,
            ))
        clip = clips.get(voice) if voice else None

        if clip is None:
            diagnostics.append(TimelineDiagnostic(
                "error", "missing-narration",
                f"Scene {index + 1} ({voice or 'no voice'}) has no narration clip.",
                index,
            ))
            duration_frames = planned
            audio_frames = 0
            has_audio = False
        else:
            audio_frames = _frames(clip)
            has_audio = _has_audio(clip)
            duration_frames = max(planned, LEAD_FRAMES + audio_frames + TAIL_FRAMES)
            if not has_audio:
                diagnostics.append(TimelineDiagnostic(
                    "warn", "estimated-duration",
                    f"Scene {index + 1} has captions but no audio; duration is estimated.",
                    index,
                ))
            if duration_frames > planned:
                diagnostics.append(TimelineDiagnostic(
                    "info", "scene-extended",
                    f"Scene {index + 1} extended from {planned} to {duration_frames} frames for narration.",
                    index,
                ))
            for at, text in split_captions(_captions(clip), audio_frames):
                absolute = cursor_frames + LEAD_FRAMES + at
                if len(text) > LONG_CUE_CHARS:
                    diagnostics.append(TimelineDiagnostic(
                        "warn", "long-cue",
                        f"Scene {index + 1} cue is {len(text)} chars; it will be a multi-line block.",
                        index,
                    ))
                cues.append(TimelineCue(index, voice, _ms(absolute), text))

        if duration_frames <= 0:
            duration_frames = planned
        duration_ms = _ms(duration_frames)
        if duration_ms > LONG_SCENE_MS:
            diagnostics.append(TimelineDiagnostic(
                "warn", "long-scene",
                f"Scene {index + 1} is {duration_ms // 1000}s long.",
                index,
            ))
        if block_count == 0 and not heading:
            diagnostics.append(TimelineDiagnostic(
                "info", "empty-scene",
                f"Scene {index + 1} has no heading or blocks.",
                index,
            ))

        scenes.append(TimelineScene(
            index=index,
            voice=voice,
            heading=heading,
            start_ms=_ms(cursor_frames),
            duration_ms=duration_ms,
            planned_frames=planned,
            audio_frames=audio_frames,
            has_audio=has_audio,
            block_count=block_count,
            content_bottom_px=content_bottom,
        ))
        cursor_frames += duration_frames

    cues.sort(key=lambda cue: (cue.at_ms, cue.scene_index))
    return LessonTimeline(
        fps=FPS,
        total_ms=_ms(cursor_frames),
        scenes=scenes,
        cues=cues,
        diagnostics=diagnostics,
    )


def write_timeline(path: Path, timeline: LessonTimeline) -> None:
    """Write ``lesson-timeline.json`` next to the lesson source."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(timeline.to_dict(), ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )


__all__ = [
    "CAPTION_TOP",
    "LEAD_FRAMES",
    "TAIL_FRAMES",
    "LessonTimeline",
    "TimelineCue",
    "TimelineDiagnostic",
    "TimelineScene",
    "compile_lesson_timeline",
    "estimate_block_height",
    "estimate_content_bottom",
    "write_timeline",
]
