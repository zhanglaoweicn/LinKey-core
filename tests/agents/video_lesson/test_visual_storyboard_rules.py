"""Subject-specific visual gates and new visual block heights for scene-spec lessons."""

from __future__ import annotations

from deeptutor.agents.video_lesson.capability import _spec_rule_issue
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.timeline import estimate_block_height


def _spec(blocks: list[dict]) -> dict:
    return {
        "title": "测试",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": "第一句。"}],
        "scenes": [{"voice": "s1", "frames": 240, "blocks": blocks}],
    }


def test_subject_rules_require_matching_visual_blocks() -> None:
    text_only = _spec([{"type": "text", "text": "只写文字"}])
    assert "force" in _spec_rule_issue("质量为2kg的木块静止在斜面上，求摩擦力", text_only)
    assert "solid" in _spec_rule_issue("正方体 ABCD-A1B1C1D1 中，求体对角线 AC1 的长", text_only)
    assert "plot" in _spec_rule_issue("画出二次函数 y=x^2-2x-3 的图像", text_only)
    assert "geometry" in _spec_rule_issue("证明：等腰三角形的两个底角相等", text_only)
    assert "pedigree" in _spec_rule_issue("根据遗传系谱图判断该遗传病的遗传方式", text_only)
    # Non-visual history question is not forced into a figure.
    assert _spec_rule_issue("简述辛亥革命的历史意义", text_only) == ""


def test_subject_rules_accept_the_corresponding_block() -> None:
    force = normalize_lesson_spec(_spec([{
        "type": "force",
        "surface": {"type": "incline", "angle": 30},
        "body": {"shape": "block", "label": "m"},
        "forces": [{"id": "G", "dir": "down", "mag": 10}],
    }])).spec
    assert force is not None
    assert _spec_rule_issue("质量为2kg的木块静止在斜面上，求摩擦力", force) == ""

    solid = normalize_lesson_spec(_spec([{
        "type": "solid",
        "points": [{"id": "A", "at": [0, 0, 0]}, {"id": "B", "at": [1, 0, 0]}],
        "edges": [{"from": "A", "to": "B"}],
    }])).spec
    assert solid is not None
    assert _spec_rule_issue("正方体 ABCD-A1B1C1D1 中，求体对角线 AC1 的长", solid) == ""

    plot = normalize_lesson_spec(_spec([{
        "type": "plot",
        "series": [{"label": "y=x^2", "points": [[-1, 1], [0, 0], [1, 1]]}],
    }])).spec
    assert plot is not None
    assert _spec_rule_issue("画出二次函数 y=x^2-2x-3 的图像", plot) == ""


def test_new_visual_blocks_mirror_layout_budget() -> None:
    for kind in ("solid", "plot", "force"):
        assert estimate_block_height({"type": kind}) == 480
