"""Lesson plan artifact and deterministic scene-level edits.

The plan is the human-readable outline of a micro-lesson: per scene it keeps
``title / purpose / voiceover / visual_description / duration_s`` plus a stable
``scene_id``. It is derived from the normalized ``lesson-spec.json`` so the
content factory, reviewers and tools can inspect or edit the outline without
touching the renderer contract, and a single scene can be revised + rebuilt
while unchanged scenes keep their narration audio.

Pure: standard library only, no IO except explicit helpers.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

PLAN_SCHEMA = "linkey.lessonPlan/v1"
PLAN_VERSION = 1
TARGET_SCENE_RANGE = (6, 10)
MIN_SCENES = 1
MAX_SCENES = 12
MAX_VOICEOVER_CHARS = 90
MIN_VOICEOVER_CHARS = 8
MIN_TOTAL_SECONDS = 30.0
MAX_TOTAL_SECONDS = 240.0
_SCENE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,24}$")


def _text(value: Any, limit: int | None = None) -> str:
    text = str(value if value is not None else "").strip()
    return text[:limit] if limit else text


def _seconds(frames: Any) -> float:
    try:
        value = float(frames)
    except (TypeError, ValueError):
        value = 180.0
    return round(max(0.0, value) / 30.0, 1)


def _block_summary(block: Any) -> tuple[str, str]:
    """(type, short human summary) without image/base64 payloads."""
    if not isinstance(block, dict):
        return "", ""
    kind = _text(block.get("type"), 24) or "block"
    if kind == "text":
        detail = _text(block.get("text"), 100)
    elif kind == "formula":
        detail = _text(block.get("latex"), 100)
    elif kind == "card":
        detail = "；".join(
            part for part in (_text(block.get("title"), 40), _text(block.get("text"), 80)) if part
        )
    elif kind == "bullets":
        items = block.get("items") if isinstance(block.get("items"), list) else []
        detail = "；".join(_text(item, 40) for item in items[:3] if _text(item))
    elif kind == "flow":
        steps = block.get("steps") if isinstance(block.get("steps"), list) else []
        detail = "；".join(
            _text(item.get("title") if isinstance(item, dict) else item, 40)
            for item in steps[:3]
            if _text(item.get("title") if isinstance(item, dict) else item)
        )
    elif kind == "table":
        headers = block.get("headers") if isinstance(block.get("headers"), list) else []
        detail = " / ".join(_text(item, 30) for item in headers[:4] if _text(item))
    elif kind == "chart":
        detail = _text(block.get("title"), 60) or _text(block.get("yLabel"), 40)
    elif kind == "labeled":
        parts = block.get("parts") if isinstance(block.get("parts"), list) else []
        labels = [
            _text(part.get("label"), 20) if isinstance(part, dict) else _text(part, 20)
            for part in parts[:4]
        ]
        detail = "、".join(label for label in labels if label)
    elif kind in {"illustration", "geometry", "solid", "plot", "force", "circuit", "optics"}:
        detail = _text(block.get("title") or block.get("scene"), 60)
    else:
        detail = _text(
            block.get("title") or block.get("text") or block.get("label"), 80
        )
    return kind, detail[:120]


def _scene_ids(voices: list[str]) -> list[str]:
    used: set[str] = set()
    out: list[str] = []
    for index, voice in enumerate(voices):
        base = voice if _SCENE_ID_RE.fullmatch(voice or "") else f"s{index + 1}"
        candidate = base
        suffix = 2
        while candidate in used:
            candidate = f"{base}-{suffix}"
            suffix += 1
        used.add(candidate)
        out.append(candidate)
    return out


def plan_from_spec(
    spec: dict[str, Any],
    *,
    language: str = "zh",
    title: str = "",
    summary: str = "",
) -> dict[str, Any]:
    """Build an editable outline from a normalized lesson spec."""
    narration_map: dict[str, str] = {}
    for item in spec.get("narration") or []:
        if isinstance(item, dict):
            nid = _text(item.get("id"), 40)
            if nid:
                narration_map[nid] = _text(item.get("text"))
    raw_scenes = [item for item in (spec.get("scenes") or []) if isinstance(item, dict)]
    scene_ids = _scene_ids(
        [_text(scene.get("voice"), 40) for scene in raw_scenes]
    )
    scenes: list[dict[str, Any]] = []
    for index, scene in enumerate(raw_scenes):
        voice = _text(scene.get("voice"), 40)
        blocks = scene.get("blocks") if isinstance(scene.get("blocks"), list) else []
        summaries: list[dict[str, str]] = []
        for block in blocks:
            kind, detail = _block_summary(block)
            if kind:
                summaries.append({"type": kind, "summary": detail})
        voiceover = narration_map.get(voice, "")
        duration_s = _seconds(scene.get("frames"))
        scenes.append(
            {
                "scene_id": scene_ids[index],
                "index": index + 1,
                "narration_id": voice,
                "title": _text(scene.get("heading"), 80) or f"第 {index + 1} 幕",
                "purpose": _text(scene.get("kicker"), 60),
                "voiceover": voiceover,
                "visual_description": "；".join(
                    item["summary"] for item in summaries if item["summary"]
                )[:240],
                "visual_blocks": summaries,
                **({"animation": scene["animation"]} if scene.get("animation") else {}),
                "block_types": [item["type"] for item in summaries],
                "duration_s": duration_s,
            }
        )
    total_duration_s = round(sum(item["duration_s"] for item in scenes), 1)
    canonical = json.dumps(spec, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "schema": PLAN_SCHEMA,
        "version": PLAN_VERSION,
        "language": _text(language, 16) or "zh",
        "title": _text(title or spec.get("title"), 120),
        "summary": _text(summary or spec.get("summary"), 600),
        "scene_count": len(scenes),
        "total_duration_s": total_duration_s,
        "spec_sha256": "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16],
        "scenes": scenes,
    }


def validate_plan(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Deterministic plan-level gate (shared by CLI and tests)."""
    diagnostics: list[dict[str, Any]] = []

    def diag(severity: str, code: str, message: str, scene_index: int | None = None) -> None:
        item: dict[str, Any] = {"severity": severity, "code": code, "message": message}
        if scene_index is not None:
            item["scene_index"] = scene_index
        diagnostics.append(item)

    scenes = plan.get("scenes") if isinstance(plan.get("scenes"), list) else []
    if len(scenes) < MIN_SCENES:
        diag("error", "no-scenes", "Plan has no scenes.")
    if len(scenes) > MAX_SCENES:
        diag("error", "too-many-scenes", f"Plan has {len(scenes)} scenes (max {MAX_SCENES}).")
    if scenes and not (TARGET_SCENE_RANGE[0] <= len(scenes) <= TARGET_SCENE_RANGE[1]):
        diag(
            "warn",
            "scene-count",
            f"Plan has {len(scenes)} scenes; the micro-lesson target is "
            f"{TARGET_SCENE_RANGE[0]}–{TARGET_SCENE_RANGE[1]}.",
        )
    seen_ids: set[str] = set()
    total_chars = 0
    for index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            diag("error", "invalid-scene", "Scene entry is not an object.", index)
            continue
        sid = _text(scene.get("scene_id"), 40)
        if not sid:
            diag("error", "missing-scene-id", "Scene has no scene_id.", index)
        elif sid in seen_ids:
            diag("error", "duplicate-scene-id", f"Duplicate scene_id {sid!r}.", index)
        else:
            seen_ids.add(sid)
        voiceover = _text(scene.get("voiceover"))
        total_chars += len(voiceover)
        if not voiceover:
            diag("error", "empty-voiceover", "Scene has no narration/voiceover text.", index)
        elif len(voiceover) > MAX_VOICEOVER_CHARS:
            diag(
                "warn",
                "long-voiceover",
                f"Voiceover is {len(voiceover)} chars (max {MAX_VOICEOVER_CHARS}); split the scene.",
                index,
            )
        elif len(voiceover) < MIN_VOICEOVER_CHARS:
            diag(
                "warn",
                "short-voiceover",
                f"Voiceover is only {len(voiceover)} chars; the scene may feel rushed.",
                index,
            )
        if not scene.get("block_types"):
            diag("info", "no-visual-blocks", "Scene has no visual blocks.", index)
    try:
        total_s = float(plan.get("total_duration_s") or 0)
    except (TypeError, ValueError):
        total_s = 0.0
    if total_s and total_s > MAX_TOTAL_SECONDS:
        diag(
            "warn",
            "too-long",
            f"Estimated duration {total_s:.0f}s exceeds {MAX_TOTAL_SECONDS:.0f}s.",
        )
    if total_s and total_s < MIN_TOTAL_SECONDS:
        diag(
            "warn",
            "too-short",
            f"Estimated duration {total_s:.0f}s is under {MIN_TOTAL_SECONDS:.0f}s.",
        )
    return diagnostics


def _find_scene_index(scenes: list[Any], scene: Any) -> int:
    """Resolve a 1-based index (int / digit string) or scene_id/narration_id."""
    key = _text(scene, 40)
    if not key:
        raise ValueError("scene is required")
    if key.isdigit():
        number = int(key)
        if 1 <= number <= len(scenes):
            return number - 1
        raise ValueError(f"scene {number} is out of range (1..{len(scenes)})")
    for index, item in enumerate(scenes):
        if not isinstance(item, dict):
            continue
        if key in {_text(item.get("voice"), 40), _text(item.get("scene_id"), 40)}:
            return index
    raise ValueError(f"scene {key!r} not found")


def apply_scene_edit(
    spec: dict[str, Any],
    *,
    scene: Any,
    voiceover: str | None = None,
    heading: str | None = None,
    kicker: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return a copy of ``spec`` with one scene edited; raises ValueError on bad input."""
    updated = copy.deepcopy(spec if isinstance(spec, dict) else {})
    scenes = updated.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("lesson spec has no scenes")
    target_index = _find_scene_index(scenes, scene)
    target = scenes[target_index]
    if not isinstance(target, dict):
        raise ValueError("target scene is not an object")
    narration = updated.get("narration")
    if not isinstance(narration, list):
        narration = []
        updated["narration"] = narration
    changes: list[dict[str, Any]] = []

    if heading is not None:
        value = _text(heading, 80)
        if value != _text(target.get("heading"), 80):
            target["heading"] = value
            changes.append({"field": "heading", "value": value})
    if kicker is not None:
        value = _text(kicker, 40)
        if value != _text(target.get("kicker"), 40):
            target["kicker"] = value
            changes.append({"field": "kicker", "value": value})
    if voiceover is not None:
        value = _text(voiceover, 240)
        if not value:
            raise ValueError("voiceover cannot be empty")
        voice = _text(target.get("voice"), 40)
        if not voice:
            raise ValueError("target scene has no narration id (voice)")
        line = next(
            (
                item
                for item in narration
                if isinstance(item, dict) and _text(item.get("id"), 40) == voice
            ),
            None,
        )
        old_text = _text(line.get("text")) if isinstance(line, dict) else ""
        if old_text != value:
            if isinstance(line, dict):
                line["text"] = value
            else:
                narration.append({"id": voice, "text": value})
            # beats must match narration verbatim; invalidate them so the next
            # build re-stamps timing instead of keeping stale say/reveal pairs.
            target.pop("beats", None)
            changes.append(
                {
                    "field": "voiceover",
                    "scene_id": _text(target.get("voice"), 40),
                    "before": old_text,
                    "after": value,
                }
            )
    return updated, changes


def describe_plan(plan: dict[str, Any]) -> str:
    """Plain-text outline for CLI/ops review."""
    lines = [
        f"{_text(plan.get('title'), 120) or '（未命名）'}",
        f"{_text(plan.get('summary'), 600)}" if plan.get("summary") else "",
        f"— {int(plan.get('scene_count') or 0)} 幕 · 约 {float(plan.get('total_duration_s') or 0):.0f} 秒",
    ]
    for scene in plan.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        lines.append(
            f"\n[{scene.get('index')}] {_text(scene.get('title'), 80)}"
            + (f"（{_text(scene.get('purpose'), 60)}）" if scene.get("purpose") else "")
            + f" · {float(scene.get('duration_s') or 0):.0f}s"
        )
        if scene.get("voiceover"):
            lines.append(f"  旁白：{scene['voiceover']}")
        if scene.get("visual_description"):
            lines.append(f"  画面：{scene['visual_description']}")
    return "\n".join(line for line in lines if line != "")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )


__all__ = [
    "PLAN_SCHEMA",
    "PLAN_VERSION",
    "apply_scene_edit",
    "describe_plan",
    "plan_from_spec",
    "read_json",
    "validate_plan",
    "write_json",
]
