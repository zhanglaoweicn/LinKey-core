"""Deterministic delivery checks. Not a measure of factual correctness or learning."""
from __future__ import annotations

from collections import Counter
import re


def block_snapshot(spec):
    return [list(scene.get("blocks") or []) for scene in spec.get("scenes", [])]


def restore_cues(spec, before):
    """Only illustration blocks can be deleted. Map survivors by their original order."""
    notes = []
    lines = {line["id"]: line.get("text", "") for line in spec.get("narration", [])}
    for i, (scene, old) in enumerate(zip(spec["scenes"], before)):
        blocks = scene.get("blocks") or []
        if len(blocks) == len(old):
            continue
        remaining = {id(block) for block in blocks}
        survivor = [j for j, b in enumerate(old)
                    if b.get("type") != "illustration" or id(b) in remaining]
        mapping = {j: k for k, j in enumerate(survivor)}
        if len(survivor) != len(blocks):
            scene.pop("beats", None)
        else:
            for beat in scene.get("beats") or []:
                beat["reveal"] = [mapping[j] for j in beat.get("reveal", []) if j in mapping]
                if "focus" in beat:
                    if beat["focus"] in mapping:
                        beat["focus"] = mapping[beat["focus"]]
                    else:
                        beat.pop("focus", None)
                        beat.pop("focusElement", None)
        code = "cue-reindexed"
        if not blocks:
            # Stay within the original language and never invent a replacement fact.
            text = str(lines.get(scene.get("voice")) or scene.get("heading") or spec.get("title") or "").strip()
            if text:
                phrase = re.split(r"(?<=[。！？!?])", text, maxsplit=1)[0]
                scene["blocks"] = [{"type":"text", "text":phrase if len(phrase)<=115 else phrase[:114]+"…"}]
                scene.pop("beats", None)
                code = "image-text-fallback"
        notes.append({"code":code, "severity":"warn" if code=="image-text-fallback" else "info",
                      "path":f"scenes[{i}]", "message":"Missing illustration: restored remaining cue targets."})
    return notes


def delivery_report(spec, clips, diagnostics):
    lines = {line["id"]:line.get("text", "") for line in spec.get("narration", [])}
    rows = []
    for index, scene in enumerate(spec.get("scenes", [])):
        key = scene.get("voice")
        blocks = scene.get("blocks") or []
        clip = clips.get(key)
        text = lines.get(key) or ""
        def normalize(s):
            return "".join(c for c in s if c.isalnum()).casefold()
        captions = "".join(t for _, t in getattr(clip, "captions", []))
        beats = scene.get("beats") or []
        times = [b.get("atFrames") for b in beats]
        checks = {
            "content": bool(blocks and text.strip()),
            "audio": bool(getattr(clip, "audio", None)),
            "captions": bool(normalize(text)) and normalize(text)==normalize(captions),
            "cue_order": not beats or (all(type(t) is int and t>=0 for t in times)
                and times==sorted(times) and all(
                    all(type(j) is int and 0<=j<len(blocks) for j in b.get("reveal", []))
                    and (b.get("focus") is None or (type(b["focus"]) is int and 0<=b["focus"]<len(blocks)))
                    for b in beats)),
            "image": not any(b.get("type")=="labeled" and (b.get("base") or {}).get("failed")
                             for b in blocks) and not any(
                 d.get("code") in ("image-text-fallback","illustration-dropped","base-dropped")
                 and d.get("path","").split(".")[0]==f"scenes[{index}]" for d in diagnostics),
        }
        rows.append({"scene":index+1, "checks":checks,
                     "review":[k for k,v in checks.items() if not v]})
    counts=Counter(d.get("code","unknown") for d in diagnostics)
    total=sum(len(r["checks"]) for r in rows)
    from .director import presentation_report
    from .teaching_quality import review_notes
    return {"teaching_notes":review_notes(spec, clips, diagnostics),
            "presentation":presentation_report(spec, rows), "schema":1, "scope":"delivery-only", "scenes":rows,
            "passed":total-sum(len(r["review"]) for r in rows),"total":total,
            "review_scenes":[r["scene"] for r in rows if r["review"]],
            "diagnostics":dict(counts)}
