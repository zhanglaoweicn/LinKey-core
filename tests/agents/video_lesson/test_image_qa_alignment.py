"""Visual QA: structured image checklist + labeled pointer alignment."""

from __future__ import annotations

import asyncio
import io
import json

from deeptutor.agents.video_lesson.illustrate import fill_illustrations
from deeptutor.agents.video_lesson.image_qa import (
    annotate_labeled_image,
    assess_generated_image,
    assess_labeled_alignment,
    label_anchor_points,
)
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec


def _image_bytes(width: int = 400, height: int = 300, color: str = "white") -> bytes:
    from PIL import Image

    img = Image.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _labeled_block() -> dict:
    return {
        "type": "labeled",
        "base": {"prompt": "植物细胞横切面"},
        "parts": [
            {"label": "细胞壁", "where": "midTop"},
            {"label": "液泡", "where": "center"},
            {"label": "原生质层", "where": "rightMid"},
        ],
    }


def _spec(block: dict) -> dict:
    return {
        "title": "测试课",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": "第一句。第二句。"}],
        "scenes": [
            {
                "voice": "s1",
                "frames": 240,
                "heading": "测试",
                "blocks": [block],
            }
        ],
    }


def test_label_anchor_points_match_fitted_image_geometry():
    normalized = normalize_lesson_spec(_spec(_labeled_block())).spec
    assert normalized is not None
    block = normalized["scenes"][0]["blocks"][0]
    points = label_anchor_points(block, 1792, 1024)
    assert len(points) == 3
    body = block["body"]
    for part, (px, py) in zip(block["parts"], points):
        ax, ay = part["at"]
        assert abs(px / 1792 - (ax - body["x"]) / body["w"]) < 1e-6
        assert abs(py / 1024 - (ay - body["y"]) / body["h"]) < 1e-6
    # center anchor lands at the image center
    cx, cy = points[1]
    assert abs(cx - 896) < 1 and abs(cy - 512) < 1


def test_annotate_labeled_image_draws_numbered_rings():
    normalized = normalize_lesson_spec(_spec(_labeled_block())).spec
    assert normalized is not None
    block = normalized["scenes"][0]["blocks"][0]
    raw = _image_bytes()
    annotated = annotate_labeled_image(raw, block)
    assert annotated is not None
    jpeg, items = annotated
    assert jpeg.startswith(b"\xff\xd8")
    assert [item["label"] for item in items] == ["细胞壁", "液泡", "原生质层"]
    assert all(item["index"] == i + 1 for i, item in enumerate(items))

    from PIL import Image

    img = Image.open(io.BytesIO(jpeg)).convert("RGB")
    # the center anchor has a red centre dot
    cx, cy = int(round(items[1]["px"])), int(round(items[1]["py"]))
    r, g, b = img.getpixel((cx, cy))
    assert r > 160 and g < 110 and b < 110


def test_assess_labeled_alignment_rejects_mismatched_pointer():
    normalized = normalize_lesson_spec(_spec(_labeled_block())).spec
    assert normalized is not None
    block = normalized["scenes"][0]["blocks"][0]
    raw = _image_bytes()
    seen_prompt: list[str] = []

    async def wrong_pointer(prompt, **kwargs):
        seen_prompt.append(prompt)
        return json.dumps({
            "ok": False,
            "labels": [
                {"index": 1, "label": "细胞壁", "ok": True, "seen": "细胞壁"},
                {"index": 2, "label": "液泡", "ok": False, "seen": "细胞壁"},
                {"index": 3, "label": "原生质层", "ok": True, "seen": "细胞膜"},
            ],
            "reason": "有标注指错",
        }, ensure_ascii=False)

    ok, reason = asyncio.run(
        assess_labeled_alignment(raw, "image/png", block, complete=wrong_pointer)
    )
    assert ok is False
    assert "液泡" in reason and "细胞壁" in reason
    assert "1. 细胞壁" in seen_prompt[0] and "2. 液泡" in seen_prompt[0]

    async def right_pointer(prompt, **kwargs):
        return json.dumps({
            "ok": True,
            "labels": [
                {"index": 1, "label": "细胞壁", "ok": True, "seen": "细胞壁"},
                {"index": 2, "label": "液泡", "ok": True, "seen": "液泡"},
                {"index": 3, "label": "原生质层", "ok": True, "seen": "原生质层"},
            ],
        }, ensure_ascii=False)

    ok, _reason = asyncio.run(
        assess_labeled_alignment(raw, "image/png", block, complete=right_pointer)
    )
    assert ok is True


def test_assess_labeled_alignment_fails_open():
    normalized = normalize_lesson_spec(_spec(_labeled_block())).spec
    assert normalized is not None
    block = normalized["scenes"][0]["blocks"][0]
    raw = _image_bytes()

    async def boom(prompt, **kwargs):
        raise RuntimeError("vision provider down")

    ok, reason = asyncio.run(assess_labeled_alignment(raw, "image/png", block, complete=boom))
    assert ok is True and reason == "qa_error"
    ok, reason = asyncio.run(assess_labeled_alignment(b"not an image", "image/png", block))
    assert ok is True and reason == "image_unavailable"


def test_vision_call_caps_max_tokens_for_small_models():
    from types import SimpleNamespace

    from deeptutor.agents.video_lesson import image_qa

    seen: list[dict] = []

    async def complete(prompt, **kwargs):
        seen.append(kwargs)
        return '{"ok": true, "reason": "ok", "missing": [], "wrong": []}'

    import deeptutor.services.llm.factory as factory

    old_complete = factory.complete
    from deeptutor.agents.video_lesson import question_figure

    old_cfg = question_figure.vision_llm_config
    factory.complete = complete
    question_figure.vision_llm_config = lambda _default=None: SimpleNamespace(
        model="glm-4v-flash",
        api_key="test",
        base_url="https://example.invalid",
        api_version="",
        binding="zhipu",
        max_output_tokens=1024,
    )
    try:
        ok, _reason = asyncio.run(
            assess_generated_image(_image_bytes(64, 64), "image/png", "植物细胞")
        )
    finally:
        factory.complete = old_complete
        question_figure.vision_llm_config = old_cfg
    assert ok is True
    assert seen and seen[0]["max_tokens"] == 1024


def test_assess_generated_image_structured_missing_and_wrong():
    png = _image_bytes(64, 64)

    async def missing(prompt, **kwargs):
        assert "液泡" in prompt
        return '{"ok": true, "reason": "看着像", "missing": ["液泡"], "wrong": []}'

    ok, reason = asyncio.run(
        assess_generated_image(png, "image/png", "植物细胞", required=["细胞壁", "液泡"], complete=missing)
    )
    assert ok is False and "液泡" in reason and "缺失" in reason

    async def wrong(prompt, **kwargs):
        return '{"ok": true, "reason": "结构不对", "missing": [], "wrong": ["叶绿体"]}'

    ok, reason = asyncio.run(
        assess_generated_image(png, "image/png", "植物细胞", required=["叶绿体"], complete=wrong)
    )
    assert ok is False and "画错" in reason and "叶绿体" in reason

    async def fine(prompt, **kwargs):
        return '{"ok": true, "reason": "结构完整", "missing": [], "wrong": []}'

    ok, _ = asyncio.run(
        assess_generated_image(png, "image/png", "植物细胞", required=["细胞壁"], complete=fine)
    )
    assert ok is True


def test_fill_illustrations_runs_pointer_alignment_qa():
    png = _image_bytes(64, 64)

    async def generate(prompt: str, **kwargs):
        return [(png, "image/png")]

    async def reject_alignment(data: bytes, mime: str, block: dict):
        return False, "液泡指向了细胞壁"

    spec = normalize_lesson_spec(_spec(_labeled_block())).spec
    assert spec is not None
    codes = [item["code"] for item in asyncio.run(
        fill_illustrations(spec, generate=generate, validate_alignment=reject_alignment)
    )]
    base = spec["scenes"][0]["blocks"][0]["base"]
    # 质检拒绝后走内置植物细胞示意图兜底，且标注点被校准到模板结构上。
    assert base.get("src", "").startswith("data:image/svg+xml;base64,")
    assert base.get("failed") is not True
    assert "base-schematic" in codes

    async def accept_alignment(data: bytes, mime: str, block: dict):
        return True, "对齐"

    spec = normalize_lesson_spec(_spec(_labeled_block())).spec
    assert spec is not None
    codes = [item["code"] for item in asyncio.run(
        fill_illustrations(spec, generate=generate, validate_alignment=accept_alignment)
    )]
    base = spec["scenes"][0]["blocks"][0]["base"]
    assert base.get("src", "").startswith("data:image/png;base64,")
    assert "base-filled" in codes


def test_rc46_reviewer_must_confirm_every_index_and_name():
    block = normalize_lesson_spec(_spec(_labeled_block())).spec["scenes"][0]["blocks"][0]
    raw = _image_bytes()
    rows = [dict(index=i+1,label=p["label"],ok=True) for i,p in enumerate(block["parts"])]
    for incomplete in [[],rows[:1],rows[:2]+[rows[0]],rows[:2]+[dict(rows[-1],label="错")] ]:
        async def review(*args, **kwargs):
            return json.dumps(dict(ok=True,labels=incomplete))
        assert asyncio.run(assess_labeled_alignment(raw,"image/png",block,complete=review)) == (False,"alignment_incomplete")


def test_rc46_budget_across_relayout_and_anchor_changes():
    calls, cache = [], {}
    async def generate(text,**kwargs):
        calls.append(text)
        return [(_image_bytes(),"image/png")]
    def render(shift):
        spec=normalize_lesson_spec(_spec(_labeled_block())).spec
        block=spec["scenes"][0]["blocks"][0]
        block["parts"][0]["at"][0]+=shift
        return asyncio.run(fill_illustrations(spec,generate=generate,max_requests=1,cache=cache))
    render(0)
    render(0)
    assert "image-budget-exhausted" in {d["code"] for d in render(10)}
    assert len(calls)==1


def test_rc46_unavailable_vision_avoids_spending(monkeypatch):
    calls=[]
    async def never(*args,**kwargs):
        calls.append(args)
        return []
    monkeypatch.setattr("deeptutor.services.imagegen.generate_image",never)
    monkeypatch.setattr("deeptutor.agents.video_lesson.question_figure.vision_llm_config",lambda _:None)
    for prompt,labels in [("肺泡与毛细血管",["肺泡","红细胞"]),("普通重力过滤",["漏斗","滤纸","滤液"])]:
        raw=_labeled_block()
        raw["base"]["prompt"]=prompt
        raw["parts"]=[dict(label=x,where=w) for x,w in zip(labels,["midTop","center","midBottom"])]
        spec=normalize_lesson_spec(_spec(raw)).spec
        diags=asyncio.run(fill_illustrations(spec,max_requests=1,require_review=True))
        assert {"image-review-unavailable","base-schematic"} <= {d["code"] for d in diags}
    spec=_spec({"type":"illustration","prompt":"河弯"})
    asyncio.run(fill_illustrations(spec,max_requests=1,require_review=True))
    assert spec["scenes"][0]["blocks"][0]["type"]=="card"
    assert not calls


def test_rc46_failure_costs_only_one_request():
    calls=[]
    async def refuse(*args,**kwargs):
        calls.append(args)
        raise RuntimeError("unavailable")
    spec=normalize_lesson_spec(_spec(_labeled_block())).spec
    asyncio.run(fill_illustrations(spec,max_requests=1,generate=refuse))
    assert len(calls)==1
