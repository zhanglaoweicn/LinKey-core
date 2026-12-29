# -*- coding: utf-8 -*-
"""网格锚定（2026-11-14）：治视觉模型"编坐标"。

真机复盘（cc8707be9bd0 会话）：切题模型输出的 bbox 是**均匀网格**——
题1–7 的 y 依次 0.2/0.32/0.44/…/0.92，完美等距，而真实版面疏密不一。
模型没有看图定位，而是按"题目应该均匀分布"编了一组数字；下游错题快照
忠实裁出了错的位置。视觉模型估裸坐标本来就弱，但它**读"第几行"很准**。

做法（VLM grounding 的经典解法）：
1. 发给模型前，在图上叠加带标签的参考网格——横线 R00–R25（每格 = 整页
   高度的 4%，0–1000 栅格里 40 单位），竖线 C0–C10（每格 10%，100 单位）。
2. 模型改为报告每道题的**边界线标签**：``region: {top:"R06", bottom:"R08",
   left:"C0", right:"C4"}``——top 是题干上沿**上方**最近的横线，bottom 是
   下沿**下方**最近的横线（宁可框大，不许切字）。
3. 本模块把标签换算回 0–1000 栅格 bbox，精度由"模型估数值"变成
   "模型读行号"，错题快照 / 题目高亮 / 框选裁图全部受益。

标签解析要宽容：模型会写 ``"R07"``、``"r7"``、``7``、``"R7线"``——
只取其中的数字，越界 clamp。
"""
from __future__ import annotations

import base64
import io

#: 横线数：R00–R50，每格 20 单位（0–1000 栅格）。4% 粒度真机复盘不够：
#: 密排卷（zuo02 选择题页）每题只占两行文字，模型读行号会偏一格——
#: 加密到 2% 后偏一格的误差减半（2026-11-14 错题快照重建实测驱动）。
GRID_ROWS = 50
#: 竖线数：C0–C10，每格 100 单位
GRID_COLS = 10
ROW_STEP = 1000 // GRID_ROWS  # 20
COL_STEP = 1000 // GRID_COLS  # 100


def _load_font(size: int):
    """优先系统 TrueType（Windows arial / macOS / Linux 常见路径），失败退默认位图。"""
    try:
        from PIL import ImageFont

        for name in ("arial.ttf", "Arial.ttf", "DejaVuSans.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                continue
        return ImageFont.load_default()
    except Exception:  # noqa: BLE001 — 字体失败不阻塞
        return None


def draw_anchor_grid(image_data_url: str) -> str:
    """在页图上叠加红色参考网格，返回新的 data URL。

    输入必须是 ``data:image/...`` 形态（读题管线内部契约）。任何一步失败
    都**原样返回输入**——网格是精度增强，绝不能让它挡住读题本身。
    """
    try:
        from PIL import Image, ImageDraw

        header, _, b64 = image_data_url.partition(",")
        if not b64:
            return image_data_url
        img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
        W, H = img.size
        draw = ImageDraw.Draw(img)
        font = _load_font(max(14, W // 90))
        red = (230, 40, 40)

        def chip(x: int, y: int, text: str) -> None:
            if font is None:
                draw.text((x + 2, y + 1), text, fill=red)
                return
            box = draw.textbbox((x, y), text, font=font)
            pad = 2
            draw.rectangle(
                [box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad],
                fill=(255, 255, 255),
            )
            draw.text((x, y), text, fill=red, font=font)

        # 横线（含上下边缘）+ 两端标签
        for i in range(GRID_ROWS + 1):
            y = round(i * ROW_STEP / 1000 * H)
            draw.line([(0, y), (W, y)], fill=red, width=1)
            label = f"R{i:02d}"
            chip(2, y - 6, label)
            chip(W - 34, y - 6, label)
        # 竖线（含左右边缘）+ 顶部标签
        for j in range(GRID_COLS + 1):
            x = round(j * COL_STEP / 1000 * W)
            draw.line([(x, 0), (x, H)], fill=red, width=1)
            label = f"C{j}"
            chip(x + 2, 2, label)

        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        return f"{header},{base64.b64encode(buf.getvalue()).decode()}"
    except Exception:  # noqa: BLE001 — 网格失败退原图
        return image_data_url


def _label_index(value) -> int | None:
    """"R07" / "r7" / 7 / "R7线" → 7；越界或无数字返回 None。"""
    import re

    if value is None:
        return None
    m = re.search(r"(\d{1,3})", str(value))
    if not m:
        return None
    return int(m.group(1))


def region_to_bbox(region, rows: int = GRID_ROWS, cols: int = GRID_COLS) -> list[int] | None:
    """边界线标签 → 0–1000 栅格 ``[x, y, w, h]``。

    region 是 ``{top, bottom, left, right}``，值是线标签。语义约定（见模块头）：
    top/bottom 是内容上/下沿**外侧**最近的横线，left/right 同理——所以直接
    用线位置当边界，框只会略大不会切字。畸形输入返回 None（调用方回退模型 bbox）。
    """
    if not isinstance(region, dict):
        return None
    top = _label_index(region.get("top"))
    bottom = _label_index(region.get("bottom"))
    left = _label_index(region.get("left"))
    right = _label_index(region.get("right"))
    if None in (top, bottom, left, right):
        return None
    top, bottom = min(top, bottom), max(top, bottom)
    left, right = min(left, right), max(left, right)
    x = min(left * COL_STEP, 1000)
    y = min(top * ROW_STEP, 1000)
    w = min((right - left) * COL_STEP, 1000 - x)
    h = min((bottom - top) * ROW_STEP, 1000 - y)
    if w <= 0 or h <= 0:
        return None
    return [x, y, w, h]
