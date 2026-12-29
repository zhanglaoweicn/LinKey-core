"""给题目补"配图区域"（2026-11-27）。

真机问题：读题模型把 bbox 只框在题干文字上，图（剖面图、地图、电路图、
函数图、装置图）落在框外。讲题时裁图裁不到图，模型只能按常见画法猜，
思考里还会出现"图片里没有图，我不能猜"。

做法：在页面上找"非文字墨迹"的连通块——文字是许多小字符，图是一整块
（表格、坐标轴+曲线、地图轮廓、装置线稿）。连通块达到整页 5% 宽、3.5% 高
才视为图。题目文本提到"图/如图/图中/示意图"（或需要图）时，把最近的那块
图记到 `figure_bbox`。

**不改题目 bbox**：早一版直接把图并进 bbox，结果同一张共享图的几道题框
完全叠在一起，画布上点不到被盖住的那张卡。题目框保持只框题干；裁图时
由前端把"题干裁片 + 配图裁片"上下拼成一张发给模型。

这是增强步骤：OpenCV/PIL 不可用、图片解不开、找不到图时原样返回。
"""

from __future__ import annotations

import base64
import io
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

_QNO = re.compile(r"^\s*(\d{1,2})\s*[.．、]")
#: 材料题组："据此完成4~6题" / "回答5-7题" —— 组内的图属于每一道小题。
_GROUP = re.compile(
    r"(?:据此完成|回答|完成)\s*第?\s*(\d{1,2})\s*"
    r"(?:[~～\-—－至到、,，])\s*(\d{1,2})\s*(?:道|小)?题"
)

_FIGURE_HINT = re.compile(
    r"(如图|图中|图上|下图|上图|见图|读图|据图|图示|示意图|剖面图|平面图|"
    r"地图|电路图|函数图|图像|曲线图|装置图|结构图|图\s*\d|图[一二三四五六七八九十]|"
    r"[（(]图)"
)

#: 连通块达到这些比例才算"图"（按整页宽高）。汉字/数字/选项行远小于此。
_MIN_W_RATIO = 0.05
_MIN_H_RATIO = 0.035
_MIN_AREA_RATIO = 0.004
#: 已经框住图的比例达到此值就不必再记。
_ENOUGH_COVER = 0.6
#: 配图/表格与题目的版面关系（整页比例）。
_INLINE_H_GAP = 0.10
_INLINE_V_GAP = 0.06
_SAME_BAND_H_GAP = 0.45
_SAME_BAND_COVER = 0.25
_STACK_V_GAP = 0.12
_STACK_H_COVER = 0.20


def mentions_figure(text: str) -> bool:
    return bool(_FIGURE_HINT.search(str(text or "")))


def _qno(text: str) -> int | None:
    match = _QNO.match(str(text or ""))
    return int(match.group(1)) if match else None


def _decode_rgb(image_data_url: str) -> Any:
    from PIL import Image
    import numpy as np

    _, _, b64 = str(image_data_url).partition(",")
    img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    return np.asarray(img)


def _figure_blocks(image_data_url: str, max_side: int = 1600) -> list[tuple[float, float, float, float]]:
    """返回配图连通块（0–1 归一化，x0/y0/x1/y1）。失败返回 []。"""
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001 — 没有 OpenCV 就跳过增强
        return []
    try:
        rgb = _decode_rgb(image_data_url)
    except Exception:  # noqa: BLE001
        logger.warning("figure boxes: image decode failed", exc_info=True)
        return []
    h, w = rgb.shape[:2]
    if w < 200 or h < 200:
        return []
    scale = min(1.0, float(max_side) / float(max(h, w)))
    if scale < 1.0:
        rgb = cv2.resize(rgb, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    H, W = rgb.shape[:2]

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    # 纸面/阴影是亮的，墨迹是暗的；Otsu 自适应不同光照。
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    # 把一条线稿里断开的笔画连起来（坐标轴 + 曲线常被细缝分开）。
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

    count, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8, cv2.CV_32S)
    blocks: list[tuple[float, float, float, float]] = []
    for i in range(1, count):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if bw < _MIN_W_RATIO * W or bh < _MIN_H_RATIO * H:
            continue
        if area < _MIN_AREA_RATIO * W * H:
            continue
        # 整页边框/大面积阴影不是配图。
        if bw > 0.96 * W and bh > 0.96 * H:
            continue
        x0, y0, x1, y1 = x / W, y / H, (x + bw) / W, (y + bh) / H
        # 拍照页边/阴影（2026-12-04 真卷）：倾斜拍摄时页面外的暗区成片连到页边，
        # 实测一张 A4 真卷会检出 3 条"左/右/下边缘条"。它们不是配图，还会抢占
        # "离题目最近的图块"，把页边拼进讲题图。判据：同时贴住两条页边。
        edge_hits = sum((x0 <= 0.015, x1 >= 0.985, y0 <= 0.015, y1 >= 0.985))
        if edge_hits >= 2:
            continue
        blocks.append((x0, y0, x1, y1))
    return _dedupe(blocks + _table_blocks(ink, W, H))


def _table_blocks(ink: Any, W: int, H: int) -> list[tuple[float, float, float, float]]:
    """找带框线的表格（2026-12-07 地理卷）。

    普通连通块把表格的每个单元格当成独立小字块，过滤后一个都不剩；但题目
    依赖的表（播种/收获时间表）恰恰是解题数据。这里先抽长横线/长竖线，再找
    由它们围成的矩形区域。纯文字段落没有连续长线，不会被误判。
    """
    import cv2
    import numpy as np

    horiz = cv2.morphologyEx(
        ink,
        cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (max(10, W // 25), 1)),
    )
    vert = cv2.morphologyEx(
        ink,
        cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(10, H // 25))),
    )
    grid = cv2.bitwise_or(horiz, vert)
    grid = cv2.dilate(grid, np.ones((5, 5), np.uint8), iterations=1)
    count, _, stats, _ = cv2.connectedComponentsWithStats(grid, 8, cv2.CV_32S)
    blocks: list[tuple[float, float, float, float]] = []
    for i in range(1, count):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if bw < 0.08 * W or bh < 0.04 * H:
            continue
        if area < 0.002 * W * H:
            continue
        blocks.append((x / W, y / H, (x + bw) / W, (y + bh) / H))
    return blocks


def _dedupe(blocks: list[tuple[float, float, float, float]]) -> list[tuple[float, float, float, float]]:
    """去掉同一块图被“墨迹连通块”和“表格线”各检出一次的重复。"""
    kept: list[tuple[float, float, float, float]] = []
    for block in sorted(blocks, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True):
        bx0, by0, bx1, by1 = block
        duplicate = False
        for other in kept:
            ox0, oy0, ox1, oy1 = other
            iw = min(bx1, ox1) - max(bx0, ox0)
            ih = min(by1, oy1) - max(by0, oy0)
            if iw <= 0 or ih <= 0:
                continue
            area = (bx1 - bx0) * (by1 - by0)
            if area > 0 and (iw * ih) / area >= 0.8:
                duplicate = True
                break
        if not duplicate:
            kept.append(block)
    return kept


def _normalize_box(box: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    try:
        vals = [float(v) for v in box]
    except (TypeError, ValueError):
        return None
    # 按分量判单位（2026-12-09）：模型偶发在同一数组里混用栅格与归一化，
    # 整组判会把 0.728 当成栅格 0.07% → 框退化画不出来。
    vals = [v / 1000.0 if abs(v) > 1.5 else v for v in vals]
    x, y, w, h = vals
    if w <= 0 or h <= 0:
        return None
    return (x, y, x + w, y + h)


def _cover_ratio(box: tuple[float, float, float, float], block: tuple[float, float, float, float]) -> float:
    bx0, by0, bx1, by1 = box
    fx0, fy0, fx1, fy1 = block
    iw = min(bx1, fx1) - max(bx0, fx0)
    ih = min(by1, fy1) - max(by0, fy0)
    if iw <= 0 or ih <= 0:
        return 0.0
    area = (fx1 - fx0) * (fy1 - fy0)
    return (iw * ih) / area if area > 0 else 0.0


def _gap(box: tuple[float, float, float, float], block: tuple[float, float, float, float]) -> tuple[float, float]:
    """题目框与图块的横向/纵向间隙（重叠时为 0）。"""
    bx0, by0, bx1, by1 = box
    fx0, fy0, fx1, fy1 = block
    hgap = max(fx0 - bx1, bx0 - fx1, 0.0)
    vgap = max(fy0 - by1, by0 - fy1, 0.0)
    return hgap, vgap


def _rect(x0: float, y0: float, x1: float, y1: float, pad: float = 0.014) -> list[float]:
    # 留 1.4% 边：图的标题（"图2"）和图注常贴在墨迹外，裁太紧会被切掉。
    x0, y0 = max(0.0, x0 - pad), max(0.0, y0 - pad)
    x1, y1 = min(1.0, x1 + pad), min(1.0, y1 + pad)
    return [x0, y0, x1 - x0, y1 - y0]


def _attached_blocks(
    box: tuple[float, float, float, float],
    blocks: list[tuple[float, float, float, float]],
    *,
    needs_material: bool = False,
) -> list[tuple[float, float, float, float]]:
    """题目版面附近、可能属于本题的配图/表格块。"""
    bx0, by0, bx1, by1 = box
    qw = bx1 - bx0
    qh = by1 - by0
    attached: list[tuple[float, float, float, float]] = []
    for block in blocks:
        if _cover_ratio(box, block) >= _ENOUGH_COVER:
            continue
        fx0, fy0, fx1, fy1 = block
        hgap, vgap = _gap(box, block)
        h_overlap = min(bx1, fx1) - max(bx0, fx0)
        v_overlap = min(by1, fy1) - max(by0, fy0)
        inline = hgap <= _INLINE_H_GAP and vgap <= _INLINE_V_GAP
        # 左右分栏的共享材料：图在右栏，和题目同一水平带。
        same_band = hgap <= _SAME_BAND_H_GAP and qh > 0 and v_overlap >= _SAME_BAND_COVER * qh
        # 材料在图上方/下方（题组图常见）：横向有重叠，纵向不远；隔得稍远
        # 时只给题干自己提到“图/表/时间/数据”的题，避免把下一题的图表挂进来。
        stacked = vgap <= 0.04 or (
            needs_material and vgap <= _STACK_V_GAP
        )
        stacked = stacked and qw > 0 and h_overlap >= _STACK_H_COVER * qw
        if inline or same_band or stacked:
            attached.append(block)
    return attached


def annotate_figure_boxes(image_data_url: str, problems: list) -> int:
    """给依赖配图/表格的题记上 `figure_bbox`（0–1，x/y/w/h）。返回标注的题数。

    不改题目 bbox；裁图时前端把配图一起拼进去。没有图/没有 OpenCV 返回 0。

    2026-12-07 地理卷：第 15 题只写“根据播种和收获时间推测”，题干里没有
    “图/表”字样，配图表在右侧且属于 15~17 题共用材料。旧逻辑只给
    `mentions_figure()` 的题找图，结果这道题裁图裁不到时间表，模型自己编了
    收获时间并答错。现在版面邻近的配图/表格也会挂到题上，宁可比对时多给
    一块材料，也不让模型凭空补数据。
    """
    if not image_data_url or not str(image_data_url).startswith("data:image/"):
        return 0
    rows = [p for p in problems or [] if isinstance(p, dict)]
    if not rows:
        return 0
    blocks = _figure_blocks(image_data_url)
    if not blocks:
        return 0

    annotated = 0
    for problem in rows:
        box = _normalize_box(problem.get("bbox"))
        if box is None:
            continue
        text = str(problem.get("text") or problem.get("question_text") or "")
        needs_material = mentions_figure(text) or any(
            word in text for word in ("时间", "数据", "根据", "推测", "读表", "表格")
        )
        attached = _attached_blocks(box, blocks, needs_material=needs_material)
        if not attached:
            continue
        fx0 = min(b[0] for b in attached)
        fy0 = min(b[1] for b in attached)
        fx1 = max(b[2] for b in attached)
        fy1 = max(b[3] for b in attached)
        problem["figure_bbox"] = _rect(fx0, fy0, fx1, fy1)
        annotated += 1

    # 材料题组：第 5、6 题的题干常常只写"该地断层形成…"，图只在材料段的
    # "据此完成4~6题"里出现。共享图按题组范围记到每一道小题。
    groups: list[tuple[int, int, list[tuple[float, float, float, float]]]] = []
    for problem in rows:
        lead = str(problem.get("text") or problem.get("question_text") or "")
        match = _GROUP.search(lead)
        if not match:
            continue
        try:
            first, last = int(match.group(1)), int(match.group(2))
        except (TypeError, ValueError):
            continue
        if first > last:
            first, last = last, first
        group_box = _normalize_box(problem.get("bbox"))
        if group_box is None:
            continue
        # 导语框只框住文字，图/表通常在它下面或右侧；除了被导语框覆盖的块，
        # 也把紧邻的块算作这组材料（2026-12-07 资源城市页：导语在上，折线图
        # 在下，Q10/Q11 因此拿不到图）。
        shared: list[tuple[float, float, float, float]] = []
        for block in blocks:
            hgap, vgap = _gap(group_box, block)
            if _cover_ratio(group_box, block) >= 0.5 or (
                hgap <= 0.2 and vgap <= 0.25
            ):
                shared.append(block)
        if shared:
            groups.append((first, last, shared))
    if groups:
        for problem in rows:
            number = _qno(str(problem.get("text") or problem.get("question_text") or ""))
            if number is None or problem.get("figure_bbox"):
                continue
            for first, last, shared in groups:
                if not (first <= number <= last):
                    continue
                fx0 = min(b[0] for b in shared)
                fy0 = min(b[1] for b in shared)
                fx1 = max(b[2] for b in shared)
                fy1 = max(b[3] for b in shared)
                problem["figure_bbox"] = _rect(fx0, fy0, fx1, fy1)
                annotated += 1

    if annotated:
        logger.info("figure boxes: annotated %d question(s) with a figure region", annotated)
    return annotated


# 兼容旧调用名（早一版会把图并进 bbox，已废弃）。
expand_boxes_to_figures = annotate_figure_boxes


__all__ = ["annotate_figure_boxes", "expand_boxes_to_figures", "mentions_figure"]
