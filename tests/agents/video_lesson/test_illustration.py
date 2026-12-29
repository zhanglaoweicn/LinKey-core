"""Illustration blocks: the model asks for a picture, the runtime fills the bytes.

Before this, `capability.py` generated a 1024x1024 illustration and injected it as
`window.__LK_ILLUSTRATION__` for a player page that scene-spec mode never renders —
the money was spent and no frame ever showed the image. A block makes the request
part of the spec (so it can be validated, height-budgeted and placed in the stack),
and the fill step turns it into bytes before the bundle is built.

Two rules these tests exist to protect:

* the model writes *intent* (prompt, labels), never a source — a `src` from the
  model would let an arbitrary URL into the renderer;
* a failed generation drops the block. An empty frame is worse than no figure, and
  a skeleton box teaches the learner that the picture is missing.
"""

from __future__ import annotations

import asyncio
import pathlib
import re

from deeptutor.agents.video_lesson.illustrate import fill_illustrations
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.timeline import estimate_block_height

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def _spec(*blocks: dict) -> dict:
    return {
        "title": "测试课",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": "第一句。第二句。"}],
        "scenes": [
            {
                "voice": "s1",
                "frames": 240,
                "heading": "测试",
                "blocks": list(blocks),
            }
        ],
    }


def _block(raw: dict) -> tuple[dict | None, list[str]]:
    result = normalize_lesson_spec(_spec(raw))
    assert result.spec is not None
    blocks = result.spec["scenes"][0]["blocks"]
    return (blocks[0] if blocks else None), [item.code for item in result.diagnostics]


def _illustration(**overrides: object) -> dict:
    block = {"type": "illustration", "prompt": "植物细胞结构", "labels": ["细胞壁", "液泡"]}
    block.update(overrides)
    return block


def _fill(spec: dict, generate, **kwargs) -> list[dict]:
    return asyncio.run(fill_illustrations(spec, generate=generate, **kwargs))


def _ok(payload: bytes = PNG, ctype: str | None = "image/png"):
    async def generate(prompt: str, **_kwargs):
        return [(payload, ctype)]

    return generate


# ───────────────────────────────────────────────────── 校验：模型只写意图


def test_illustration_keeps_its_prompt_and_labels():
    block, codes = _block(_illustration())
    assert block is not None, f"illustration was dropped (codes={codes})"
    assert block["type"] == "illustration"
    assert block["prompt"] == "植物细胞结构"
    assert block["labels"] == ["细胞壁", "液泡"]
    assert "unknown-block" not in codes


def test_an_illustration_without_a_prompt_is_dropped():
    """No prompt means nothing to draw: the block would be an empty hole."""
    block, codes = _block({"type": "illustration", "labels": ["细胞壁"]})
    assert block is None
    assert "invalid-block" in codes


def test_a_model_supplied_src_is_not_kept():
    """The renderer must never load a URL the model invented."""
    block, _codes = _block(
        _illustration(src="https://example.com/cell.png", url="data:image/png;base64,AAAA")
    )
    assert block is not None
    assert "src" not in block
    assert "url" not in block


def test_labels_are_capped_at_four_and_eight_characters():
    block, _codes = _block(_illustration(labels=[f"标注{index}号结构名称很长很长" for index in range(9)]))
    assert block is not None
    assert len(block["labels"]) == 4
    assert all(len(label) <= 8 for label in block["labels"])


# ───────────────────────────────────────────────────── 填充：字节来自运行时


def test_fill_writes_a_data_uri_onto_the_block():
    spec = normalize_lesson_spec(_spec(_illustration())).spec
    assert spec is not None
    codes = [item["code"] for item in _fill(spec, _ok())]
    block = spec["scenes"][0]["blocks"][0]
    assert block["src"].startswith("data:image/png;base64,")
    assert "illustration-filled" in codes


def test_fill_drops_the_block_when_generation_fails():
    async def generate(prompt: str, **_kwargs):
        raise RuntimeError("provider down")

    spec = normalize_lesson_spec(_spec({"type": "text", "text": "正文"}, _illustration())).spec
    assert spec is not None
    codes = [item["code"] for item in _fill(spec, generate)]
    assert [block["type"] for block in spec["scenes"][0]["blocks"]] == ["text"]
    assert "illustration-dropped" in codes


def test_the_same_prompt_is_generated_only_once():
    """One lesson may retry layout several times; paying twice for one picture is waste."""
    calls: list[str] = []

    async def generate(prompt: str, **_kwargs):
        calls.append(prompt)
        return [(PNG, "image/png")]

    spec = normalize_lesson_spec(_spec(_illustration())).spec
    assert spec is not None
    cache: dict[str, str] = {}
    _fill(spec, generate, cache=cache)
    _fill(spec, generate, cache=cache)
    assert len(calls) == 1


def test_mime_type_falls_back_to_the_bytes():
    """Adapters may report no content type; guessing jpeg for a png breaks <img>."""
    spec = normalize_lesson_spec(_spec(_illustration())).spec
    assert spec is not None
    _fill(spec, _ok(payload=JPEG, ctype=None))
    assert spec["scenes"][0]["blocks"][0]["src"].startswith("data:image/jpeg;base64,")


def test_a_text_only_lesson_never_calls_the_provider():
    async def generate(prompt: str, **_kwargs):
        raise AssertionError("no illustration block, so nothing should be generated")

    spec = normalize_lesson_spec(_spec({"type": "text", "text": "正文"})).spec
    assert spec is not None
    _fill(spec, generate)


# ───────────────────────────────────────────────────── 高度：两侧必须同口径


def _renderer_heights() -> dict[str, int]:
    """Parse the height table out of scene_spec.tsx (the single source it must be)."""
    path = (
        pathlib.Path(__file__).resolve().parents[3]
        / "deeptutor"
        / "agents"
        / "video_lesson"
        / "remotion"
        / "scene_spec.tsx"
    )
    source = path.read_text(encoding="utf-8")
    body = source.split("function blockHeight", 1)[1].split("default:", 1)[0]
    body = re.sub(r"//[^\n]*", "", body)
    return {kind: int(value) for kind, value in re.findall(r'case "(\w+)":\s*return (\d+);', body)}


def test_python_and_renderer_agree_on_block_heights():
    """Python budgets the vertical stack; the renderer draws it. Drift is a cut line.

    This is the test that would have caught the seven subject blocks: Python fell
    through to 120 while the renderer drew them at 400-440, so every layout check
    under-budgeted by ~300px and the overflow only showed up as clipped text.
    """
    heights = _renderer_heights()
    assert "illustration" in heights, "renderer has no illustration height"
    for kind, expected in heights.items():
        assert estimate_block_height({"type": kind}) == expected, (
            f"{kind}: python {estimate_block_height({'type': kind})} != renderer {expected}"
        )
    assert set(heights) >= {
        "pedigree",
        "particle",
        "timeline",
        "chinaMap",
        "labeled",
        "tree",
        "venn",
        "illustration",
    }


def test_a_size_the_provider_refuses_falls_back_to_square():
    """Wide art fills the 1680px content column; a square one only reaches 440px.

    Not every catalogue accepts a non-square size, so the wide request is tried
    first and a refusal falls back to the square — two calls, never three, and the
    picture still arrives.
    """
    calls: list[str | None] = []

    async def generate(prompt: str, *, size: str | None = None, **_kwargs):
        calls.append(size)
        if size == "1792x1024":
            raise RuntimeError("unsupported size")
        return [(PNG, "image/png")]

    spec = normalize_lesson_spec(_spec(_illustration())).spec
    assert spec is not None
    codes = [item["code"] for item in _fill(spec, generate)]
    assert calls == ["1792x1024", "1024x1024"]
    assert spec["scenes"][0]["blocks"][0]["src"].startswith("data:image/png;base64,")
    assert "illustration-filled" in codes


# ───────────────────────────────────────────── 底图：结构图上的矢量标注


def _png(width: int, height: int) -> bytes:
    import struct

    ihdr = b"IHDR" + struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + ihdr + b"\x00\x00\x00\x00"


def _jpeg(width: int, height: int) -> bytes:
    import struct

    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">H", 17) + b"\x08" + struct.pack(">HH", height, width) + b"\x03" + b"\x00" * 9
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def _labeled(**overrides) -> dict:
    block = {
        "type": "labeled",
        "base": {"prompt": "植物细胞横切面，矩形细胞壁，中央一个大液泡"},
        "parts": [
            {"label": "细胞核", "where": "leftTop"},
            {"label": "液泡", "where": "rightMid"},
        ],
    }
    block.update(overrides)
    return block


def test_a_base_picture_is_filled_onto_the_block_with_its_real_size():
    """标注点是底图的相对位置，所以渲染器必须知道图有多大。"""
    spec = normalize_lesson_spec(_spec(_labeled())).spec
    assert spec is not None
    codes = [item["code"] for item in _fill(spec, _ok(payload=_png(1792, 1024)))]
    base = spec["scenes"][0]["blocks"][0]["base"]
    assert base["src"].startswith("data:image/png;base64,")
    assert (base["w"], base["h"]) == (1792, 1024)
    assert "base-filled" in codes


def test_the_square_fallback_keeps_its_square_size():
    """退到方图时不记尺寸，渲染器会按 16:9 装图——方图被拉宽，引线全部偏移。"""
    async def generate(prompt: str, *, size: str | None = None, **_kwargs):
        if size == "1792x1024":
            raise RuntimeError("unsupported size")
        return [(_png(1024, 1024), "image/png")]

    spec = normalize_lesson_spec(_spec(_labeled())).spec
    assert spec is not None
    _fill(spec, generate)
    base = spec["scenes"][0]["blocks"][0]["base"]
    assert (base["w"], base["h"]) == (1024, 1024)


def test_jpeg_headers_are_read_too():
    spec = normalize_lesson_spec(_spec(_labeled())).spec
    assert spec is not None
    _fill(spec, _ok(payload=_jpeg(1536, 1024), ctype=None))
    base = spec["scenes"][0]["blocks"][0]["base"]
    assert (base["w"], base["h"]) == (1536, 1024)


def test_jpeg_with_large_metadata_segment_keeps_real_size():
    """Seedream JPEGs can carry a ~64 KB APP segment before SOF.

    Prefix-only decoding used to miss the header, dropping w/h and making the
    renderer fit the picture as 16:9 while leader lines assumed that ratio.
    """
    import struct

    base_jpeg = _jpeg(1536, 1024)
    large_app = b"\xff\xeb" + struct.pack(">H", 64002) + b"\x00" * 64000
    jpeg = base_jpeg[:2] + large_app + base_jpeg[2:]
    spec = normalize_lesson_spec(_spec(_labeled())).spec
    assert spec is not None
    _fill(spec, _ok(payload=jpeg, ctype=None))
    base = spec["scenes"][0]["blocks"][0]["base"]
    assert (base["w"], base["h"]) == (1536, 1024)


def test_a_failed_known_biology_base_falls_back_to_builtin_schematic():
    """常见生物结构图失败时用内置 SVG 示意图兜底，指针与图案同源。"""
    async def generate(prompt: str, **_kwargs):
        raise RuntimeError("provider down")

    spec = normalize_lesson_spec(_spec(_labeled())).spec
    assert spec is not None
    codes = [item["code"] for item in _fill(spec, generate)]
    blocks = spec["scenes"][0]["blocks"]
    assert [block["type"] for block in blocks] == ["labeled"]
    base = blocks[0]["base"]
    assert base["src"].startswith("data:image/svg+xml;base64,")
    assert (base["w"], base["h"]) == (620, 360)
    assert base.get("failed") is not True
    assert len(blocks[0]["parts"]) == 2
    assert "base-schematic" in codes


def test_a_failed_unknown_base_keeps_the_figure_as_a_plain_outline():
    """没有模板的结构图仍退回纯轮廓——轮廓和引线还在，不删块。"""
    async def generate(prompt: str, **_kwargs):
        raise RuntimeError("provider down")

    raw = {
        "type": "labeled",
        "base": {"prompt": "机械零件剖面：齿轮和弹簧"},
        "parts": [
            {"label": "齿轮", "where": "leftTop"},
            {"label": "弹簧", "where": "rightMid"},
        ],
    }
    spec = normalize_lesson_spec(_spec(raw)).spec
    assert spec is not None
    codes = [item["code"] for item in _fill(spec, generate)]
    blocks = spec["scenes"][0]["blocks"]
    assert [block["type"] for block in blocks] == ["labeled"]
    assert "src" not in blocks[0]["base"]
    assert blocks[0]["base"].get("failed") is True
    assert len(blocks[0]["parts"]) == 2
    assert "base-dropped" in codes


def test_the_base_prompt_carries_the_composition_and_forbids_text():
    """图和引线是同一句话的两种画法：构图要求必须进 prompt，字必须留给矢量层。"""
    prompts: list[str] = []

    async def generate(prompt: str, **_kwargs):
        prompts.append(prompt)
        return [(_png(1792, 1024), "image/png")]

    spec = normalize_lesson_spec(_spec(_labeled())).spec
    assert spec is not None
    _fill(spec, generate)
    assert len(prompts) == 1
    assert "左上" in prompts[0] and "右侧中部" in prompts[0]
    assert "细胞核" in prompts[0]
    assert "不要出现任何文字" in prompts[0]


def test_a_structure_figure_and_an_illustration_do_not_share_a_cache_slot():
    """两张图的要求不同（一张禁字、一张带字），同一个 prompt 也不能互换。"""
    calls: list[str] = []

    async def generate(prompt: str, **_kwargs):
        calls.append(prompt)
        return [(_png(1792, 1024), "image/png")]

    illustrate = {"type": "illustration", "prompt": "植物细胞横切面", "labels": ["液泡"]}
    spec = normalize_lesson_spec(_spec(illustrate, _labeled())).spec
    assert spec is not None
    _fill(spec, generate)
    assert len(calls) == 2


def test_unverified_pointer_falls_back_to_anchor():
    async def unavailable(*args):
        return True, "no_vision_model"

    spec = normalize_lesson_spec(_spec(_labeled())).spec
    diagnostics = _fill(spec, _ok(), validate_alignment=unavailable)
    assert any(d["code"] == "base-schematic" for d in diagnostics)


def test_red_cells_do_not_use_generic_animal_template():
    from deeptutor.agents.video_lesson.biology_diagrams import pick_template
    assert pick_template("人体成熟红细胞", ["细胞膜", "血红蛋白"]) == "red_cell"
    assert pick_template("蛙红细胞", ["细胞膜", "细胞核"]) is None
    assert pick_template("红细胞", ["细胞膜"]) is None
