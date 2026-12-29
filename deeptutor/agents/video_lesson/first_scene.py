"""A bounded plain-text opening, only for the actual first scene."""
import re


def preview_line(spec, narration):
    scenes = spec.get("scenes") if isinstance(spec, dict) else None
    if not isinstance(scenes, list) or not scenes or not isinstance(scenes[0], dict):
        return ""
    first = scenes[0]
    voice = first.get("voice")
    if not isinstance(voice, str) or not voice.strip() or first.get("think"):
        return ""
    matches = [line.text for line in narration if line.id == voice]
    if len(matches) != 1 or not isinstance(matches[0], str):
        return ""
    text = " ".join(matches[0].split())
    if not text or re.search(r"[<>]|https?://|data:|答案|结论是|所以|最终|故选", text):
        return ""
    return text if len(text) <= 140 else text[:139] + "…"
