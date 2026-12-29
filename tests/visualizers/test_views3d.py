"""Deterministic three-view solver for unit-cube stacks."""

from __future__ import annotations

import json

from deeptutor.visualizers.views3d import (
    render_views3d_svg,
    solve_views3d,
    summarize_views3d_payload,
    validate_views3d_payload,
)

# 卷面：左视图三列 2/3/1，俯视图 3 行（后→前）的格子数 2/3/1。
TOP = [[1, 0, 1], [1, 1, 1], [0, 0, 1]]
LEFT = [2, 3, 1]


def test_solves_the_paper_problem_deterministically() -> None:
    result = solve_views3d(TOP, LEFT)

    assert result["row_counts"] == [2, 3, 1]
    assert result["positions"] == 6
    assert result["min_cubes"] == 9
    assert result["max_cubes"] == 14
    assert result["front"] == [3, 3, 3]
    assert result["surface"] == 46
    assert result["volume"] == 14


def test_accepts_string_rows_and_renders_svg() -> None:
    ok, svg, error = validate_views3d_payload(json.dumps({
        "top": ["101", "111", "001"],
        "left": [2, 3, 1],
        "edge": 1,
        "unit": "cm",
    }))

    assert ok, error
    assert isinstance(svg, str)
    assert svg.startswith("<svg")
    assert "最少 9 个" in svg
    assert "最多 14 个" in svg
    assert "46 cm²" in svg
    assert "主视图 3 / 3 / 3" in svg


def test_scales_surface_and_volume_by_edge() -> None:
    result = solve_views3d(TOP, LEFT, edge=2)

    assert result["surface"] == 46 * 4
    assert result["volume"] == 14 * 8


def test_rejects_row_left_mismatch() -> None:
    ok, _, error = validate_views3d_payload(json.dumps({
        "top": [[1, 1], [1, 1]],
        "left": [1],
    }))
    assert not ok
    assert "left 的长度" in error


def test_rejects_empty_top_row() -> None:
    ok, _, error = validate_views3d_payload(json.dumps({
        "top": [[1, 0], [0, 0]],
        "left": [1, 1],
    }))
    assert not ok
    assert "每一行" in error


def test_rejects_invalid_json() -> None:
    ok, _, error = validate_views3d_payload("not json")
    assert not ok
    assert "JSON" in error


def test_summary_uses_the_same_deterministic_numbers() -> None:
    summary = summarize_views3d_payload(json.dumps({"top": TOP, "left": LEFT}))
    assert "最少 9 个" in summary
    assert "最多 14 个" in summary
    assert "主视图 3 / 3 / 3" in summary
    assert "46 cm²" in summary
    assert summarize_views3d_payload("not json") == ""


def test_renderer_has_accessibility_title_and_desc() -> None:
    result = solve_views3d(TOP, LEFT)
    svg = render_views3d_svg(result)
    assert "<title>" in svg
    assert "<desc>" in svg


def test_front_view_can_have_a_gap_column() -> None:
    # 中间一列没有格子：主视图出现 0 层，保留到最后一个非空列。
    result = solve_views3d([[1, 0, 1], [1, 0, 1]], [2, 1])
    assert result["front"] == [2, 0, 2]
    assert result["min_cubes"] == 5
    assert result["max_cubes"] == 6
