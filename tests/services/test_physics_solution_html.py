"""Physics solution HTML deck: alternating animation/analysis pages + pager."""

from __future__ import annotations

from deeptutor.services.physics_solution_html import (
    build_deck,
    render_physics_solution_html,
    split_subquestions,
)


def test_split_subquestions_and_alternating_page_order() -> None:
    solution = (
        "(1) 物体做匀加速运动，a=2 m/s²，2 s 后速度为 4 m/s。\n"
        "(2) 撤去拉力后做匀减速运动，最终停下，位移为 4 m。"
    )
    parts = split_subquestions(solution)
    assert [part["label"] for part in parts] == ["第1小问", "第2小问"]
    deck = build_deck("一物体先加速后减速", solution)
    assert deck["ok"] is True
    assert len(deck["parts"]) == 2
    assert [page["type"] for page in deck["pages"]] == [
        "animation", "analysis", "animation", "analysis"
    ]
    assert [page["part_label"] for page in deck["pages"]] == [
        "第1小问", "第1小问", "第2小问", "第2小问"
    ]
    assert deck["parts"][0]["scene"]["kind"] == "motion"
    assert deck["parts"][0]["scene"]["phases"]
    assert deck["parts"][0]["scene"]["highlights"]


def test_render_html_has_bottom_pager_and_no_external_assets() -> None:
    result = render_physics_solution_html(
        "小车运动题",
        "(1) 小车做匀速直线运动，v=3 m/s。\n(2) 小车刹车后做匀减速运动，2 s 停下。",
        title="小车运动解析",
    )
    assert result["ok"] is True
    assert result["pages"] == 4
    html = result["html"]
    assert html.startswith("<!DOCTYPE html>")
    assert 'id="pager"' in html and "上一页" in html and "下一页" in html
    assert "动画" in html and "解析" in html
    assert "http://" not in html and "https://" not in html  # self-contained
    assert "第1小问 · 动画" in html or "第1小问" in html
    assert 'aria-label="解析分页导航"' in html


def test_empty_solution_is_rejected() -> None:
    out = render_physics_solution_html("题干", "")
    assert out["ok"] is False
    assert out["html"] == ""
