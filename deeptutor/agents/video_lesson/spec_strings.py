"""Shared traversal of user-visible strings inside a lesson scene spec.

Validation modules used to carry four copies of the same recursive walker.
Keeping the skip-key contract here ensures content, leak, KG and textbook
checks inspect the same fields (and never data: URIs or layout metadata).
"""

from __future__ import annotations

from typing import Any, Iterator

SKIP_KEYS = frozenset({
    "type", "id", "voice", "src", "base", "at", "drawWindow", "spotSpans",
})


def iter_strings(
    node: Any,
    path: str = "spec",
    *,
    max_len: int | None = None,
) -> Iterator[tuple[str, str]]:
    """Yield ``(path, text)`` for non-empty visible strings under ``node``."""
    if isinstance(node, str):
        text = node.strip()
        if text and not text.startswith("data:") and (max_len is None or len(text) <= max_len):
            yield path, text
        return
    if isinstance(node, dict):
        for key, value in node.items():
            if str(key) in SKIP_KEYS:
                continue
            yield from iter_strings(value, f"{path}.{key}", max_len=max_len)
        return
    if isinstance(node, list):
        for index, item in enumerate(node):
            yield from iter_strings(item, f"{path}[{index}]", max_len=max_len)


def flatten_spec_text(spec: Any, *, max_len: int | None = None) -> str:
    return "\n".join(text for _path, text in iter_strings(spec, max_len=max_len))


def find_think_scene(spec: Any) -> int | None:
    """Index of the first scene carrying a ``think`` beat (answer-leak boundary)."""
    scenes = spec.get("scenes") if isinstance(spec, dict) else None
    if not isinstance(scenes, list):
        return None
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        beats = scene.get("beats")
        for beat in beats if isinstance(beats, list) else []:
            if isinstance(beat, dict) and beat.get("think"):
                return index
    return None


__all__ = ["SKIP_KEYS", "find_think_scene", "flatten_spec_text", "iter_strings"]
