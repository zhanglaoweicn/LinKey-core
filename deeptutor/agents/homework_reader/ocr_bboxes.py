# -*- coding: utf-8 -*-
"""用本地 OCR 的题号行回填题目框。

背景（2026-11-19）：切题模型给的 ``region`` 在密排卷上会退化成"均匀分带"——
题 1 的框从题 1 选项行开始，覆盖到题 2 的选项；题 2 的框又从题 3 开始。
画布上点第 2 题，命中题 1 的框，弹出第 1 题卡片（真机截图）。

题号在图上是印刷体，RapidOCR 对"1、/2./3．"这类行首题号识别稳定；
把 OCR 行按题号分组，每组从题号行上沿到下一题题号行上沿，就是可靠的可点击
区域。只做坐标，不重写题干；OCR 不可用/题号缺失时返回 None，调用方保留原框。

为什么不全量替换：OCR 4 秒/页，只对"可疑框"（连续均匀分带）和用户主动
点「校准」时运行；正常框不动。
"""
from __future__ import annotations

import base64
import io
import logging
import re
import threading

logger = logging.getLogger(__name__)

#: 题号行：1、 1. 1． 1， １、 （全角数字也吃）
# 题号后缀：`1.` `1、` `1，`，以及汇编卷常见的 `7（2024 甘肃…）`
_QNO_RE = re.compile(r"^\s*([0-9０-９]{1,2})\s*[、.．,，（(]")
_FULLWIDTH = str.maketrans("０１２３４５６７８９", "0123456789")

_OCR = None
_OCR_LOCK = threading.Lock()


def _get_ocr():
    """懒加载 + 进程内单例；模型初始化约 1 秒，不能每页重来。"""
    global _OCR
    if _OCR is not None:
        return _OCR
    with _OCR_LOCK:
        if _OCR is None:
            from rapidocr import RapidOCR

            _OCR = RapidOCR()
    return _OCR


def _qno(text: str) -> int | None:
    m = _QNO_RE.match(str(text or ""))
    if not m:
        return None
    try:
        return int(m.group(1).translate(_FULLWIDTH))
    except ValueError:
        return None


def _line_box(box) -> tuple[float, float, float, float]:
    xs = [float(p[0]) for p in box]
    ys = [float(p[1]) for p in box]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def _filter_inline_numbers(starts, expected=()):
    """Ignore short inline numerals beside a confirmed sequence, preserving columns."""
    def inline(s):
        if s["w"] >= .06 or s["n"] in expected:
            return False
        # A second aligned number may be a separate column.
        if any(t is not s and abs(t["x"]-s["x"]) < .04 for t in starts):
            return False
        for left in starts:
            if not (.09 < s["x"]-left["x"] < .32 and left["w"] > .10
                    and s["n"] < left["n"]
                    and abs(s["y"]-left["y"]) < .65*min(s["h"], left["h"])):
                continue
            if any(t["n"] == left["n"]+1 and t["y"] > left["y"]+left["h"]
                   and abs(t["x"]-left["x"]) < .04 for t in starts):
                return True
        return False
    return [s for s in starts if not inline(s)]


def _cluster_columns(starts: list[dict], width: float) -> list[list[dict]]:
    """按题号行左边界分栏。单栏返回一组；两栏各返回一组。

    不追求通用版面分析：只在题号左边界出现 > 20% 页宽的断层时认为分栏。
    这样单栏卷里题号轻微缩进不会被拆开。
    """
    ordered = sorted(starts, key=lambda s: s["x"])
    groups: list[list[dict]] = []
    for row in ordered:
        if groups and row["x"] - groups[-1][-1]["x"] <= width * 0.2:
            groups[-1].append(row)
        else:
            groups.append([row])
    # 少于两题的碎片并回最近一栏（避免页脚/误识别单独成栏）
    if len(groups) > 1:
        main = max(groups, key=len)
        for group in list(groups):
            if group is not main and len(group) < 2:
                main.extend(group)
                groups.remove(group)
    return groups


def _snap_gaps(img, boxes, lines):
    """Move a shared boundary only when a nearby row has very little text ink."""
    import cv2
    import numpy as np

    gray = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)
    height, width = gray.shape
    mask = cv2.divide(gray, cv2.GaussianBlur(gray, (0, 0), 15), scale=240) < 170
    ordered = sorted(boxes.values(), key=lambda b: b[1])
    for idx, lower in enumerate(ordered):
        x, y, w, h = lower
        edges = [b for b in ordered[:idx] if abs(b[1]+b[3]-y) < 0.012
                 and min(x+w,b[0]+b[2])-max(x,b[0]) > 0.6*min(w,b[2])]
        if len(edges) != 1:
            continue
        upper = edges[0]
        radius = int(height*min(0.016, h*0.18, upper[3]*0.18))
        if radius < 3:
            continue
        center = round(y*height)
        lo, hi = max(0, center-radius), min(height, center+radius+1)
        left = int(min(x,upper[0])*width)
        right = int(max(x+w,upper[0]+upper[2])*width)
        # A low-ink gap above the previous C/D choices is not a valid cut.
        # Keep the centers of those choices on their own side of the boundary.
        for line in lines:
            if (x <= line["x"] < x+w and re.match(r"^[A-DＡ-Ｄ][.、．]",line["text"].strip())
                    and y-0.07 < line["y"] < y):
                lo = max(lo, round((line["y"]+line["h"]*0.5)*height)+1)
        if lo >= hi:
            continue
        ink = mask[lo:hi,left:right].mean(axis=1)
        distance = np.abs(np.arange(lo,hi)-center)/radius
        best = int(np.argmin(ink + 0.007*distance))
        if ink[best] > 0.018:
            continue
        cut = round((lo+best)/height,4)
        upper[3] = round(cut-upper[1],4)
        lower[1], lower[3] = cut, round(y+h-cut,4)


def ocr_question_boxes(
    image_data_url: str,
    expected_numbers: list[int] | None = None,
    min_starts: int = 2,
    *, strict: bool = False,
) -> dict[int, list[float]] | None:
    """返回 ``{题号: [x, y, w, h]}``（0–1 归一化，左上原点）。

    ``expected_numbers`` 是读题结果里的题号序列。OCR 偶尔把 "10." 认成 "0."、
    或漏掉题号；给了期望序列时按"栏内题号行顺序"对齐，能把这些缺号救回来。
    OCR 不可用、图片解不开、识别不到题号时返回 ``None``——调用方必须保留
    原 bbox，不能因为 OCR 失败把题框清空。
    """
    try:
        import numpy as np
        from PIL import Image
    except Exception:  # noqa: BLE001 — 依赖缺失按不可用处理
        return None
    if not image_data_url or not image_data_url.startswith("data:image/"):
        return None
    try:
        _, _, b64 = image_data_url.partition(",")
        img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    except Exception:  # noqa: BLE001
        logger.warning("ocr bbox: image decode failed", exc_info=True)
        return None

    W, H = img.size
    if W < 80 or H < 80:
        return None
    # 长边压到 2400：1920 的整页卷不缩小（缩到 1600 会漏掉两栏卷右栏的题号）
    scale = min(1.0, 2400.0 / max(W, H))
    if scale < 1.0:
        img = img.resize((max(1, int(W * scale)), max(1, int(H * scale))), Image.LANCZOS)
    rw, rh = img.size

    try:
        # 先拿单例（内部自己加锁），再锁推理——不能在外层持锁时调 _get_ocr，
        # 否则首次初始化会对同一把非重入 Lock 二次加锁死等。
        ocr = _get_ocr()
        with _OCR_LOCK:
            pixels = np.asarray(img)
            if strict:
                import cv2
                gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
                if np.median(gray) < 150:
                    gray = cv2.divide(gray, cv2.GaussianBlur(gray, (0, 0), 18), scale=240)
                    pixels = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
            result = ocr(pixels)
    except Exception:  # noqa: BLE001 — 模型/推理失败：不挡读题
        logger.warning("ocr bbox: rapidocr failed", exc_info=True)
        return None

    raw_boxes = getattr(result, "boxes", None)
    raw_txts = getattr(result, "txts", None)
    if raw_boxes is None or raw_txts is None:
        return None

    lines: list[dict] = []
    for box, text in zip(raw_boxes, raw_txts):
        try:
            x, y, w, h = _line_box(box)
        except Exception:  # noqa: BLE001
            continue
        if w <= 0 or h <= 0:
            continue
        # 归一化到原图
        lines.append({
            "x": x / rw,
            "y": y / rh,
            "w": w / rw,
            "h": h / rh,
            "text": str(text or ""),
        })
    if not lines:
        return None

    starts = []
    for line in lines:
        n = _qno(line["text"])
        if n is not None and 1 <= n <= 99:
            starts.append({**line, "n": n})
    starts = _filter_inline_numbers(starts, expected_numbers or ())
    if len(starts) < max(1, int(min_starts)):
        return None

    if strict:
        wanted_set = set(expected_numbers or [])
        starts = [s for s in starts if s["n"] in wanted_set]
        if len(starts) != len(wanted_set) or {s["n"] for s in starts} != wanted_set:
            return None
    # 题号行按栏分组；每栏内部按纵坐标切段
    columns = _cluster_columns(starts, 1.0)
    columns.sort(key=lambda col: min(s["x"] for s in col))
    if not columns:
        return None
    out: dict[int, list[float]] = {}
    col_count = len(columns)
    for k, column in enumerate(columns):
        column.sort(key=lambda s: s["y"])
        # 栏宽按均分给边界：两栏卷 [0,0.5] / [0.5,1]，单栏整页。
        # 不能只取题号行的 x+w——选项通常比题号行更靠右，会漏进点击区。
        col_left = k / col_count
        col_right = (k + 1) / col_count
        # 单题框容易只包住 OCR 实际读到的那几行：某行选项漏检时，框的
        # 右边界会缩在 C 项附近。用本栏全部文字的左右分位数兜底，让同栏
        # 题框宽度一致，完整覆盖题干与 A–D 选项。
        col_lines = [
            ln for ln in lines
            if col_left <= (ln["x"] + ln["w"] / 2) <= col_right
        ]
        lefts = sorted(ln["x"] for ln in col_lines)
        rights = sorted(ln["x"] + ln["w"] for ln in col_lines)
        col_x0 = lefts[max(0, int(len(lefts) * 0.02) - 1)] if lefts else 0.0
        col_x1 = rights[min(len(rights) - 1, int(len(rights) * 0.98))] if rights else 1.0
        col_min_x = min(s["x"] for s in column)
        col_min_y = min(s["y"] for s in column)
        col_max_y = max(s["y"] for s in column)

        # 本栏的"题号行候选"：题号行本身，或从栏左边界起、不像选项的短行。
        # 后者救 OCR 把 "10." 认成 "0."、或整段漏掉题号的情况。
        candidates: list[dict] = []
        for line in lines:
            center = line["x"] + line["w"] / 2
            if not (col_left <= center <= col_right):
                continue
            if line["y"] < col_min_y - 0.02 or line["y"] > col_max_y + 0.08:
                continue
            text = str(line["text"] or "").strip()
            if not text or re.match(r"^[A-DＡ-Ｄ①②③④⑤⑥⑦⑧][.．、]?", text):
                continue
            if line["x"] <= col_min_x + 0.025 or _qno(text) is not None:
                candidates.append({**line})
        candidates.sort(key=lambda s: s["y"])
        # 同一行可能被检测框重复命中：按 y 去重
        deduped: list[dict] = []
        for cand in candidates:
            if deduped and abs(cand["y"] - deduped[-1]["y"]) < 0.004:
                continue
            deduped.append(cand)
        candidates = deduped

        # 期望题号按栏分配：本栏第一个识别题号 → 下一栏第一个识别题号之前。
        col_first = min(s["n"] for s in column)
        if expected_numbers:
            expected = sorted({int(n) for n in expected_numbers if 1 <= int(n) <= 99})
        else:
            expected = []
        if expected:
            lower = 1 if k == 0 else col_first
            upper = (
                min(s["n"] for s in columns[k + 1]) - 1
                if k + 1 < col_count
                else max(expected)
            )
            wanted = [n for n in expected if lower <= n <= upper]
        else:
            wanted = []

        # 以"识别到的题号"为锚，只在前后锚点的纵向空档里补缺号。
        # 不做"候选数=题号数就顺序一一对应"：页脚/答案涂鸦也会进候选，
        # 数量偶尔碰巧相等，会把 Q4 这种已识别对的题挤到页面底部。
        starts_for_column: list[dict] = []
        if wanted:
            assigned: dict[int, dict] = {}
            for start in column:
                # 同一题号只认第一次出现：选项 "4. xxx" 被 OCR 读成题号 "4."
                # 时，后出现的选项会覆盖真正的第 4 题。
                if start["n"] in wanted and start["n"] not in assigned:
                    assigned[start["n"]] = {**start}
            used_y = {round(v["y"], 4) for v in assigned.values()}
            for n in wanted:
                if n in assigned:
                    continue
                prev_y = max(
                    (v["y"] for k2, v in assigned.items() if k2 < n),
                    default=-1.0,
                )
                next_y = min(
                    (v["y"] for k2, v in assigned.items() if k2 > n),
                    default=1.0,
                )
                pool = [
                    cand for cand in candidates
                    if prev_y + 0.002 < cand["y"] < next_y - 0.002
                    and round(cand["y"], 4) not in used_y
                ]
                if not pool:
                    continue
                pick = min(pool, key=lambda s: s["y"])
                assigned[n] = {**pick, "n": n}
                used_y.add(round(pick["y"], 4))
            starts_for_column = sorted(assigned.values(), key=lambda s: s["y"])
        else:
            # 没有期望序列：识别到哪个题号就用哪个，缺号不猜。
            starts_for_column = list(column)

        prev_key: int | None = None
        for i, start in enumerate(starts_for_column):
            next_y = (
                starts_for_column[i + 1]["y"]
                if i + 1 < len(starts_for_column)
                else 1.0
            )
            # 本栏内、本题纵区间内的所有 OCR 行（题干 + 选项 + 配图文字）
            seg = [
                ln for ln in lines
                if start["y"] - 0.004 <= ln["y"] < next_y - 0.002
                and col_left <= (ln["x"] + ln["w"] / 2) <= col_right
            ]
            if strict:
                # A section label belongs to the following group, never to the last choice.
                headings = [r["y"] for r in seg if re.match(r"^\s*[一二三四五六七八九十]+[、.．]\s*\S*题",r["text"])]
                if headings:
                    seg = [r for r in seg if r["y"] < min(headings)]
            if not seg:
                continue
            x0 = min(min(ln["x"] for ln in seg), col_x0)
            x1 = max(max(ln["x"] + ln["w"] for ln in seg), col_x1)
            y0 = min(ln["y"] for ln in seg)
            y1 = max(ln["y"] + ln["h"] for ln in seg)
            # 最后一题别把页脚/页码框进来：取本题最后一行的下沿即可
            if i + 1 < len(starts_for_column):
                y1 = min(y1, next_y - 0.002)
            x0 = max(0.0, x0 - 0.006)
            x1 = min(1.0, x1 + 0.006)
            y0 = max(0.0, y0 - 0.004)
            y1 = min(1.0, y1 + 0.004)
            if x1 - x0 < 0.05 or y1 - y0 < 0.008:
                continue
            # 同一题号重复出现时保留纵向更靠上的（页脚误识别通常在下）
            if start["n"] in out and out[start["n"]][1] <= y0:
                continue
            # 相邻框重叠时把**上一题**的下沿收到本题上沿：下一题的题号行
            # 是更可信的边界。否则浏览器把重叠区的点击给后一个框，
            # 点第 14 题文字会弹出第 15 题。
            if prev_key is not None and prev_key in out:
                py, ph = out[prev_key][1], out[prev_key][3]
                if py + ph > y0:
                    out[prev_key][3] = round(max(0.008, y0 - py), 4)
            out[start["n"]] = [
                round(x0, 4),
                round(y0, 4),
                round(x1 - x0, 4),
                round(y1 - y0, 4),
            ]
            prev_key = start["n"]
    if strict and len(out) > 1:
        _snap_gaps(img, out, lines)
    return out or None
