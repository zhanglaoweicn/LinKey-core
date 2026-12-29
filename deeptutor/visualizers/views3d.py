"""Deterministic solver + SVG renderer for unit-cube three-view problems.

The model's only job is to transcribe the two given views:

- ``top``: occupancy matrix of the 俯视图 (1 = a unit-cube stack exists,
  0 = empty). Rows run back-to-front; columns left-to-right.
- ``left``: the 左视图 column heights. ``left[r]`` is the maximum height of
  top-view row ``r`` (same back-to-front order as ``top``).

Everything the learner is asked for is then computed here, not by the model:

- minimum and maximum number of unit cubes consistent with both views;
- the 主视图 at maximum volume;
- the surface area at maximum volume.

The payload validator returns a finished SVG string, so the frontend uses the
same ``svg`` renderer as every other static figure. No LLM arithmetic, no
free-form coordinates, no blank iframe.
"""

from __future__ import annotations

import html
import json
import math
from typing import Any

_MAX_SIDE = 6
_MAX_HEIGHT = 6
_ONE = {"1", "#", "■", "▉", "x", "X", "是", "有"}
_ZERO = {"0", ".", "□", "·", "", "否", "无"}


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        text = value.strip()
        if text in _ONE:
            return 1
        if text in _ZERO:
            return 0
        try:
            return int(text)
        except ValueError:
            return None
    return None


def _normalize_top(raw: Any) -> list[list[int]] | None:
    if not isinstance(raw, list) or not raw:
        return None
    rows: list[list[int]] = []
    for item in raw:
        if isinstance(item, str):
            cells = [_as_int(ch) for ch in item.strip()]
        elif isinstance(item, list):
            cells = [_as_int(cell) for cell in item]
        else:
            return None
        if not cells or any(cell not in (0, 1) for cell in cells):
            return None
        rows.append([int(cell) for cell in cells])
    width = len(rows[0])
    if width == 0 or any(len(row) != width for row in rows):
        return None
    if len(rows) > _MAX_SIDE or width > _MAX_SIDE:
        return None
    return rows


def _normalize_left(raw: Any) -> list[int] | None:
    if not isinstance(raw, list) or not raw:
        return None
    values: list[int] = []
    for item in raw:
        value = _as_int(item)
        if value is None or not (1 <= value <= _MAX_HEIGHT):
            return None
        values.append(value)
    return values


def _fmt(value: float) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return f"{value:.6g}"


def solve_views3d(
    top: list[list[int]],
    left: list[int],
    *,
    edge: float = 1.0,
) -> dict[str, Any]:
    """Compute counts, front view and surface area from the two given views."""
    rows = len(top)
    cols = len(top[0])
    row_counts = [sum(row) for row in top]
    min_cubes = sum(left[r] + row_counts[r] - 1 for r in range(rows))
    max_cubes = sum(left[r] * row_counts[r] for r in range(rows))

    front: list[int] = []
    for c in range(cols):
        heights = [left[r] for r in range(rows) if top[r][c]]
        front.append(max(heights) if heights else 0)
    while front and front[-1] == 0:
        front.pop()

    heights = [
        [left[r] if top[r][c] else 0 for c in range(cols)]
        for r in range(rows)
    ]

    # Exposed unit faces at maximum volume: top+bottom for every occupied cell,
    # then the exposed part of each side above its lower neighbour.
    surface_cells = 0
    for r in range(rows):
        for c in range(cols):
            h = heights[r][c]
            if not h:
                continue
            surface_cells += 2
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols:
                    surface_cells += max(0, h - heights[nr][nc])
                else:
                    surface_cells += h

    return {
        "top": top,
        "left": left,
        "row_counts": row_counts,
        "positions": sum(row_counts),
        "min_cubes": min_cubes,
        "max_cubes": max_cubes,
        "front": front,
        "heights": heights,
        "surface_cells": surface_cells,
        "surface": surface_cells * edge * edge,
        "volume": max_cubes * edge * edge * edge,
        "edge": edge,
    }


def _txt(
    x: float, y: float, value: str, *, size: int = 14, anchor: str = "middle",
    weight: str = "400", fill: str = "#1f2937",
) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-family="sans-serif" '
        f'font-size="{size}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}">{html.escape(value)}</text>'
    )


def _cell(
    x: float, y: float, size: float, *, fill: str, stroke: str = "#3b5bdb",
    width: float = 1.5,
) -> str:
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="{width}" rx="2"/>'
    )


def render_views3d_svg(result: dict[str, Any], unit: str = "cm") -> str:
    """Render a self-contained SVG: left view, top view, front view, answers."""
    cell = 28
    baseline = 300
    rows = len(result["top"])
    cols = len(result["top"][0])
    left = result["left"]
    front = result["front"]
    heights = result["heights"]

    parts: list[str] = []
    parts.append(_txt(380, 34, "三视图 → 个数与表面积", size=20, weight="700"))
    parts.append(_txt(
        380, 58,
        "模型只抄俯视图/左视图，个数、主视图、表面积由程序确定",
        size=12, fill="#6b7280",
    ))

    # ── 左视图 ────────────────────────────────────────────────
    lx = 40
    max_left = max(left)
    for r, h in enumerate(left):
        x = lx + r * cell
        for level in range(h):
            y = baseline - (level + 1) * cell
            parts.append(_cell(x, y, cell, fill="#e8f0ff"))
        parts.append(_txt(x + cell / 2, baseline - h * cell - 8, str(h), size=12, weight="600"))
    parts.append(_txt(lx + rows * cell / 2, baseline + 24, "左视图", size=14, weight="600"))
    parts.append(_txt(lx + rows * cell / 2, baseline + 42, "后 → 前", size=11, fill="#6b7280"))

    # ── 俯视图 ────────────────────────────────────────────────
    tx = 280
    for r in range(rows):
        for c in range(cols):
            x = tx + c * cell
            y = baseline - (rows - r) * cell
            if result["top"][r][c]:
                parts.append(_cell(x, y, cell, fill="#e8f0ff"))
                parts.append(_txt(
                    x + cell / 2, y + cell / 2 + 4, str(heights[r][c]),
                    size=11, weight="600", fill="#28407a",
                ))
            else:
                parts.append(_cell(x, y, cell, fill="#ffffff", stroke="#d1d5db", width=1))
    parts.append(_txt(tx + cols * cell / 2, baseline - rows * cell - 8, "后", size=11, fill="#6b7280"))
    parts.append(_txt(tx + cols * cell / 2, baseline + 24, "俯视图", size=14, weight="600"))
    parts.append(_txt(tx + cols * cell / 2, baseline + 42, "前", size=11, fill="#6b7280"))

    # ── 主视图（体积最大时）──────────────────────────────────
    fx = 520
    shown_front = front or [0]
    for c, h in enumerate(shown_front):
        x = fx + c * cell
        for level in range(h):
            y = baseline - (level + 1) * cell
            parts.append(_cell(x, y, cell, fill="#fff3e6", stroke="#e15b38"))
        if h:
            parts.append(_txt(x + cell / 2, baseline - h * cell - 8, str(h), size=12, weight="600"))
    parts.append(_txt(
        fx + max(1, len(shown_front)) * cell / 2, baseline + 24,
        "主视图（体积最大）", size=14, weight="600",
    ))
    parts.append(_txt(
        fx + max(1, len(shown_front)) * cell / 2, baseline + 42,
        "从左到右", size=11, fill="#6b7280",
    ))

    # ── 结论 ─────────────────────────────────────────────────
    front_text = " / ".join(str(h) for h in shown_front)
    left_text = " / ".join(str(h) for h in left)
    surface = _fmt(float(result["surface"]))
    volume = _fmt(float(result["volume"]))
    parts.append(f'<line x1="32" y1="360" x2="728" y2="360" stroke="#e5e7eb" stroke-width="1"/>')
    parts.append(_txt(40, 392, f"最少 {result['min_cubes']} 个，最多 {result['max_cubes']} 个", size=18, anchor="start", weight="700"))
    parts.append(_txt(
        40, 422,
        f"体积最大时：主视图 {front_text}；表面积 {surface} {unit}²；体积 {volume} {unit}³",
        size=14, anchor="start",
    ))
    parts.append(_txt(
        40, 446,
        f"俯视图 {result['positions']} 个位置；左视图 {left_text} 层；"
        f"俯视图每行格数 {' / '.join(str(n) for n in result['row_counts'])}",
        size=12, anchor="start", fill="#6b7280",
    ))

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 470" '
        'width="760" height="470" role="img">'
        "<title>三视图：单位正方体个数与表面积</title>"
        "<desc>左视图、俯视图、体积最大时的主视图，以及由程序确定的最少/最多个数和表面积。</desc>"
        + "".join(parts)
        + "</svg>"
    )


def _normalized_request(
    raw: str,
) -> tuple[list[list[int]] | None, list[int] | None, float, str, str]:
    """Parse and validate the model transcription; return (top,left,edge,unit,error)."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        return None, None, 1.0, "cm", "三视图读数必须是 JSON 对象：{top, left, edge, unit}。"

    if not isinstance(data, dict):
        return None, None, 1.0, "cm", "三视图读数必须是 JSON 对象。"

    top = _normalize_top(data.get("top"))
    if top is None:
        return None, None, 1.0, "cm", "top 必须是 1–6 行的 0/1 矩阵（1=俯视图有格子）。"
    left = _normalize_left(data.get("left"))
    if left is None:
        return None, None, 1.0, "cm", "left 必须是 1–6 个层数（每项 1..6）。"
    if len(top) != len(left):
        return None, None, 1.0, "cm", "left 的长度必须等于 top 的行数（左视图列 = 俯视图行）。"
    if any(sum(row) == 0 for row in top):
        return None, None, 1.0, "cm", "俯视图每一行都至少要有 1 个格子；空行说明读数漏了。"

    edge_raw = data.get("edge", 1)
    try:
        edge = float(edge_raw)
    except (TypeError, ValueError):
        return None, None, 1.0, "cm", "edge 必须是正数（棱长，默认 1）。"
    if not math.isfinite(edge) or edge <= 0 or edge > 100:
        return None, None, 1.0, "cm", "edge 必须在 0–100 之间。"

    unit = str(data.get("unit") or "cm").strip()[:8] or "cm"
    return top, left, edge, unit, ""


def summarize_views3d_payload(raw: str) -> str:
    """One-sentence deterministic conclusion for the card title/description."""
    top, left, edge, unit, error = _normalized_request(raw)
    if error or top is None or left is None:
        return ""
    result = solve_views3d(top, left, edge=edge)
    front = " / ".join(str(h) for h in result["front"]) or "—"
    return (
        f"最少 {result['min_cubes']} 个，最多 {result['max_cubes']} 个；"
        f"体积最大时主视图 {front}，表面积 {_fmt(float(result['surface']))} {unit}²。"
    )


def validate_views3d_payload(raw: str) -> tuple[bool, Any, str]:
    """Validate the model's JSON transcription and return a finished SVG."""
    top, left, edge, unit, error = _normalized_request(raw)
    if error or top is None or left is None:
        return False, None, error
    result = solve_views3d(top, left, edge=edge)
    return True, render_views3d_svg(result, unit=unit), ""


__all__ = [
    "solve_views3d",
    "render_views3d_svg",
    "summarize_views3d_payload",
    "validate_views3d_payload",
]
