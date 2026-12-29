"""The original question photo becomes a lesson asset, not a dropped file.

The photo a student sends carries the figure the problem is about — the triangle,
the circuit, the apparatus. Before this module that figure never reached the
lesson: the writer only saw text and invented its own, inconsistent one. These
tests protect the seam: attachment → bytes (no network fetch), one vision call
(fail-open), a ref the writer may write, and the fill that swaps the ref for the
real image before the bundle is built.
"""

from __future__ import annotations

import base64
import json
import pathlib
import struct
from dataclasses import dataclass

from deeptutor.agents.video_lesson import question_figure as qf

PROMPTS = pathlib.Path(__file__).resolve().parents[3] / "deeptutor" / "agents" / "video_lesson" / "prompts"


def _png(width: int, height: int) -> bytes:
    ihdr = b"IHDR" + struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + ihdr + b"\x00\x00\x00\x00"


@dataclass
class Att:
    type: str = "image"
    url: str = ""
    base64: str = ""
    mime_type: str = ""
    filename: str = ""


# ────────────────────────────────────────────── 附件提取：不碰网络


def test_base64_attachment_yields_bytes():
    data, mime = qf.figure_from_attachments(
        [Att(base64=base64.b64encode(_png(8, 4)).decode("ascii"), mime_type="image/png")]
    )
    assert data == _png(8, 4)
    assert mime == "image/png"


def test_data_uri_in_base64_and_url_both_work():
    uri = "data:image/jpeg;base64," + base64.b64encode(_png(8, 4)).decode("ascii")
    assert qf.figure_from_attachments([Att(base64=uri)])[1] == "image/jpeg"
    assert qf.figure_from_attachments([Att(url=uri)])[1] == "image/jpeg"


def test_remote_url_and_non_image_are_ignored():
    assert qf.figure_from_attachments([Att(url="http://x/a.png")]) is None
    assert qf.figure_from_attachments([Att(type="file", url="/tmp/a.pdf")]) is None


def test_broken_base64_is_skipped_not_fatal():
    assert qf.figure_from_attachments([Att(base64="!!!not-base64!!!")]) is None


def test_hash_differs_for_different_photos():
    a, b = _png(8, 4), _png(8, 5)
    assert qf.figure_hash(a) != qf.figure_hash(b)
    assert qf.figure_hash(a) == qf.figure_hash(a)


# ────────────────────────────────────────────── 视觉结果解析：防御到底


def _vision_json(**overrides) -> str:
    payload = {
        "has_figure": True,
        "kind": "geometry",
        "description": "直角三角形ABC，∠C=90°",
        "labels": ["A", "B", "C"],
        "crop": {"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.4},
    }
    payload.update(overrides)
    return json.dumps(payload, ensure_ascii=False)


def test_vision_reply_wrapped_in_prose_still_parses():
    data = _png(8, 4)
    rec = qf.parse_vision_result(f"好的，结果如下：{_vision_json()}", data, "image/png")
    assert rec is not None
    assert rec["kind"] == "geometry"
    assert rec["crop"] == {"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.4}
    assert rec["data_uri"].startswith("data:image/png;base64,")


def test_no_figure_and_garbage_both_yield_none():
    data = _png(8, 4)
    assert qf.parse_vision_result(_vision_json(has_figure=False), data, "image/png") is None
    assert qf.parse_vision_result("图片看不清，无法判断。", data, "image/png") is None
    assert qf.parse_vision_result(_vision_json(crop={"x": 1e9, "y": 0, "w": -3, "h": 9}), data, "image/png") is not None
    # 非法 crop 被丢弃，其余字段保留
    rec = qf.parse_vision_result(_vision_json(crop="整个左上角"), data, "image/png")
    assert rec is not None and rec["crop"] is None


def test_crop_is_clamped_into_0_1():
    data = _png(8, 4)
    rec = qf.parse_vision_result(_vision_json(crop={"x": -0.2, "y": 0.1, "w": 2.0, "h": 0.3}), data, "image/png")
    crop = rec["crop"]
    assert 0 <= crop["x"] and crop["x"] + crop["w"] <= 1.0001
    assert crop["w"] <= 1 - crop["x"] + 1e-9


def test_labels_are_trimmed_and_capped():
    data = _png(8, 4)
    labels = [f"标签{i}九个字以上会被截断" for i in range(9)]
    rec = qf.parse_vision_result(_vision_json(labels=labels), data, "image/png")
    assert len(rec["labels"]) == 6
    assert all(len(label) <= 8 for label in rec["labels"])


# ────────────────────────────────────────────── 分析调用：失败开放


def test_vision_call_failure_returns_none_not_raise():
    async def broken(prompt, **kwargs):
        raise RuntimeError("no vision model here")

    import asyncio

    assert asyncio.run(qf.analyze_question_figure("题目", _png(8, 4), "image/png", complete=broken)) is None


def test_vision_call_success_returns_record():
    import asyncio

    captured: dict = {}

    async def fake(prompt, **kwargs):
        captured["prompt"] = prompt
        captured["image"] = kwargs.get("image_data")
        return _vision_json()

    rec = asyncio.run(qf.analyze_question_figure("如图，三角形", _png(8, 4), "image/png", complete=fake))
    assert rec is not None and rec["kind"] == "geometry"
    assert captured["image"] == base64.b64encode(_png(8, 4)).decode("ascii")
    assert "题目" in captured["prompt"]  # 题面文字进了视觉提问


# ────────────────────────────────────────────── writer 提示词段


def test_context_text_names_the_ref_contract():
    rec = qf.parse_vision_result(_vision_json(), _png(8, 4), "image/png")
    zh = qf.figure_context_text(rec, "zh")
    assert "question_figure" in zh and "ref" in zh
    assert "直角三角形" in zh
    en = qf.figure_context_text(rec, "en")
    assert "question_figure" in en
    assert qf.figure_context_text(None, "zh") == ""
    # 分析失败（None）时 writer 拿不到 ref 指令——没有图就不能许诺图
    assert "question_figure" not in qf.figure_context_text({"data_uri": "x"}, "zh")


# ────────────────────────────────────────────── 填充：ref 换真图


def _spec_with_ref() -> dict:
    return {"scenes": [{"blocks": [
        {"type": "text", "text": "题干"},
        {"type": "labeled", "base": {"ref": "question_figure"},
         "parts": [{"label": "A", "where": "leftTop"}]},
        {"type": "labeled", "base": {"prompt": "细胞"},
         "parts": [{"label": "核", "where": "center"}]},
    ]}]}


def test_fill_swaps_ref_for_real_image():
    rec = qf.parse_vision_result(_vision_json(), _png(64, 32), "image/png")
    spec = _spec_with_ref()
    codes = [item["code"] for item in qf.fill_question_figure(spec, rec)]
    base = spec["scenes"][0]["blocks"][1]["base"]
    assert base["src"].startswith("data:image/png;base64,")
    assert base["crop"] == {"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.4}
    # 真实像素尺寸读自 PNG 头，渲染器装图才不会假设 16:9
    assert (base["w"], base["h"]) == (64, 32)
    assert "question-figure-filled" in codes
    # 普通 prompt 块不受影响
    assert "prompt" in spec["scenes"][0]["blocks"][2]["base"]


def test_fill_without_figure_removes_ref_and_degrades():
    spec = _spec_with_ref()
    codes = [item["code"] for item in qf.fill_question_figure(spec, None)]
    base = spec["scenes"][0]["blocks"][1]["base"]
    assert "ref" not in base and "src" not in base
    assert "question-figure-missing" in codes


def test_non_ref_blocks_untouched_even_with_figure():
    spec = {"scenes": [{"blocks": [{"type": "labeled", "base": {"prompt": "细胞"}, "parts": []}]}]}
    rec = qf.parse_vision_result(_vision_json(), _png(8, 4), "image/png")
    assert qf.fill_question_figure(spec, rec) == []
    assert "src" not in spec["scenes"][0]["blocks"][0]["base"]


# ────────────────────────────────────────────── 缓存键与提示词契约


def test_fingerprint_separates_same_text_different_photo():
    from deeptutor.agents.video_lesson.capability import _fingerprint

    a = _fingerprint("求三角形面积", "zh", "m", figure_hash="aaa")
    b = _fingerprint("求三角形面积", "zh", "m", figure_hash="bbb")
    c = _fingerprint("求三角形面积", "zh", "m")
    assert a != b
    # 没图与有图也不该撞：无图课件的底图行为完全不同
    assert a != c


def test_prompt_contract_exists_in_both_languages():
    for lang in ("zh", "en"):
        text = (PROMPTS / lang / "scene_spec.md").read_text(encoding="utf-8")
        assert "question_figure" in text, lang


def test_text_only_question_binds_the_image_flag_unconditionally():
    """没有附图的题也必须先绑定 `has_question_image`。

    这个标志原先只在「有原题图」分支里赋值，纯文字题走到 render_check 的
    ref 填充时抛 UnboundLocalError，整份课件生成失败。用 AST 保证函数入口
    处有无条件赋值，且出现在任何读取之前。
    """
    import ast

    source = (PROMPTS.parent / "capability.py").read_text(encoding="utf-8")
    func = next(
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "_run_locked"
    )

    def reads_flag(node: ast.AST) -> bool:
        return any(
            isinstance(child, ast.Name)
            and child.id == "has_question_image"
            and isinstance(child.ctx, ast.Load)
            for child in ast.walk(node)
        )

    first_read = next(i for i, stmt in enumerate(func.body) if reads_flag(stmt))
    binds_before = any(
        isinstance(stmt, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "has_question_image"
            for target in stmt.targets
        )
        for stmt in func.body[:first_read]
    )
    assert binds_before
