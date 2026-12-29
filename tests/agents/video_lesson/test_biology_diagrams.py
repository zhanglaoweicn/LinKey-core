"""Built-in deterministic biology schematics used as illustration fallbacks."""

from __future__ import annotations

import asyncio
import base64

from deeptutor.agents.video_lesson.biology_diagrams import (
    apply_biology_schematic,
    pick_template,
)
from deeptutor.agents.video_lesson.illustrate import fill_illustrations
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec


def _spec(raw_block: dict) -> dict:
    return {
        "title": "测试课",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": "第一句。第二句。"}],
        "scenes": [{"voice": "s1", "frames": 240, "heading": "测试", "blocks": [raw_block]}],
    }


def _labeled(prompt: str, labels: list[str]) -> dict:
    wheres = ["lefttop", "center", "rightmid", "leftbottom", "righttop"]
    return {
        "type": "labeled",
        "base": {"prompt": prompt},
        "parts": [
            {"label": label, "where": wheres[index % len(wheres)]}
            for index, label in enumerate(labels)
        ],
    }


def _decoded_svg(uri: str) -> str:
    prefix = "data:image/svg+xml;base64,"
    assert uri.startswith(prefix)
    return base64.b64decode(uri[len(prefix):]).decode("utf-8")


def test_plant_cell_schematic_realigns_every_pointer():
    spec = normalize_lesson_spec(
        _spec(_labeled("紫色洋葱外表皮细胞横切面，中央大液泡", ["细胞壁", "液泡", "细胞核"]))
    ).spec
    assert spec is not None
    block = spec["scenes"][0]["blocks"][0]
    before = [part["at"] for part in block["parts"]]
    applied = apply_biology_schematic(block)
    assert applied is not None
    uri, iw, ih = applied
    assert (iw, ih) == (620, 360)
    svg = _decoded_svg(uri)
    assert svg.startswith("<svg") and svg.count("<ellipse") >= 2
    assert "细胞壁" not in svg  # labels stay vector-side
    body = block["body"]
    after = [part["at"] for part in block["parts"]]
    assert after != before
    # 细胞壁 anchor 在左侧壁，液泡在中央，细胞核在右下。
    fx = [(x - body["x"]) / body["w"] for x, _y in after]
    fy = [(y - body["y"]) / body["h"] for _x, y in after]
    assert fx[0] < 0.1 and 0.35 < fx[1] < 0.65 and fx[2] > 0.75
    assert fy[2] > 0.55


def test_partial_label_match_refuses_the_template():
    # 模板画不出"未知结构"，绝不能拿别的结构硬顶。
    assert pick_template("植物细胞横切面", ["细胞壁", "未知结构"]) is None
    assert pick_template("植物细胞横切面", ["细胞壁", "液泡"]) == "plant_cell"


def test_neuron_and_synapse_templates_are_selected():
    assert pick_template("神经元结构：轴突与树突", ["细胞体", "树突", "轴突"]) == "neuron"
    assert (
        pick_template("突触结构：突触小泡释放神经递质", ["突触前膜", "突触间隙", "突触后膜"])
        == "synapse"
    )
    assert pick_template("反射弧示意图", ["感受器", "传入神经", "效应器"]) == "reflex_arc"


def test_fill_illustrations_uses_schematic_when_generation_fails():
    async def generate(prompt: str, **_kwargs):
        raise RuntimeError("provider down")

    raw = _labeled("突触结构：突触小泡释放神经递质", ["突触前膜", "突触间隙", "突触后膜"])
    spec = normalize_lesson_spec(_spec(raw)).spec
    assert spec is not None
    codes = [item["code"] for item in asyncio.run(fill_illustrations(spec, generate=generate))]
    base = spec["scenes"][0]["blocks"][0]["base"]
    assert base["src"].startswith("data:image/svg+xml;base64,")
    assert "base-schematic" in codes
    assert base.get("failed") is not True
