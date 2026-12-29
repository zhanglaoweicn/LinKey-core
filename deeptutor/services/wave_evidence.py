"""Extract signed lobes from simple, horizontal wave-question scans."""
from __future__ import annotations

import base64
import re


def _measure(image, threshold):
    import cv2
    import numpy as np

    height, width = image.shape
    ink = (image < threshold).astype("uint8")
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    waves, graphs = [], []
    for idx, (x, y, w, h, _) in enumerate(stats[1:], 1):
        if w < width * .11 or h < height * .09 or w > width * .64:
            continue
        part = (labels[y:y+h, x:x+w] == idx)
        # Separate axis-bearing option plots from the free-standing rope.
        baseline = int(part.sum(axis=1).argmax())
        if y > height * .35 and part[baseline].sum() > .65 * w:
            graphs.append((int(x), int(y + baseline), int(w)))
        elif y+h < height * .54 and x > width * .36 and w > 1.5*h:
            waves.append((part, int(x), int(y), idx))
    if len(waves) != 1 or len(graphs) != 4:
        return None
    part, left, top, wave_id = waves[0]
    h, w = part.shape
    # Reject clutter and partial cycles with unequal endpoint heights.
    ys = np.array([np.median(np.flatnonzero(col)) for col in part.T])
    if not np.isfinite(ys).all() or max(abs(ys[0]-h/2), abs(ys[-1]-h/2)) > h*.17:
        return None
    runs = []
    for i, delta in enumerate(h/2 - ys):
        if abs(delta) < h*.21:
            continue
        sign = 1 if delta > 0 else -1
        if not runs or sign != runs[-1][0]:
            runs.append([sign, i, i])
        runs[-1][2] = i
    if not 2 <= len(runs) <= 8:
        return None
    half = w / len(runs)
    for j, (_, first, last) in enumerate(runs):
        if last-first < half*.36 or abs((first+last)/2 - half*(j+.5)) > half*.16:
            return None
    graphs.sort()
    if np.ptp([g[1] for g in graphs]) > height*.05:
        return None
    choices = []
    for x, axis, span in graphs:
        signs = []
        radius = int(span*.36)
        if axis-radius < 0 or axis+radius >= height:
            return None
        for col in range(x+int(span*.12), x+int(span*.92)):
            above = ink[axis-radius:axis-int(span*.11), col].any()
            below = ink[axis+int(span*.11):axis+radius, col].any()
            if above != below:
                signs.append((col, 1 if above else -1))
        lobes = []
        for col, sign in signs:
            if not lobes or sign != lobes[-1][0] or col-lobes[-1][2] > span*.08:
                lobes.append([sign, col, col])
            lobes[-1][2] = col
        strong = tuple(s for s, start, end in lobes if end-start > span*.13)
        if not strong:
            return None
        choices.append(strong)
    if len(set(choices)) < 2:
        return None
    ink[labels == wave_id] = 0
    marks = []
    for j in range(1, len(runs)):
        x = round(left + j*half)
        y = round(top + h/2)
        patch = ink[y+round(.08*h):y+round(.29*h), x+1:x+round(.32*half)]
        if patch.size and patch.mean() > .11:
            marks.append(j)
    return tuple(r[0] for r in runs), tuple(choices), tuple(marks)


def wave_evidence(question, attachments):
    if not (re.search(r"简谐波|横波|波形", question) and "位移" in question
            and "时间" in question and len(attachments) == 1):
        return ""
    import cv2
    import numpy as np

    attachment = attachments[0]
    encoded = getattr(attachment, "base64", "") or ""
    if not encoded or len(encoded) > 12_000_000:
        return ""
    data = base64.b64decode(encoded.split(",")[-1], validate=True)
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None or image.size > 6_000_000:
        return ""
    result = _measure(image, 155)
    if not result or result != _measure(image, 165):
        return ""
    lobes, options, marks = result
    mark = ""
    if len(marks) == 1 and all(c in question for c in "OPQ"):
        j = marks[0]
        mark = (f"内部第{j}次过零右下方检测到标记，请核实是否为P。"
                f"若为P且两端为O、Q，OP占OQ的{j}/{len(lobes)}，PQ有{len(lobes)-j}个半波。"
                "画图时保持过零点位置和各段峰谷顺序。")
        mark += _travel(question, j, len(lobes))
    peaks = "→".join("波峰" if s > 0 else "波谷" for s in lobes)
    patterns = "，".join(letter + "：" + "→".join("正" if s > 0 else "负" for s in seq)
                         for letter, seq in zip("ABCD", options))
    return (f"\n【原图测量，须与题图交叉核对】上方波形从左到右为{peaks}，共{len(lobes)}个半波。{mark}"
            f"下方四张图从左到右，去掉初始零位移段后分别为{patterns}。"
            "先定位所求质点在第几个过零处，再按传播方向从波前回读到该点，核对起振时刻、方向及末态。"
            "区分空间波形和位移随时间的图像，图文冲突时说明不确定处。")



def add_graph_options(page_url, problems):
    """Describe otherwise textless curves only on matching scans."""
    candidates = [p for p in problems if not p.get("options")
                  and re.search(r"简谐波|横波|波形", p.get("question_text") or "")
                  and "位移" in p["question_text"] and "时间" in p["question_text"]
                  and len(p.get("bbox") or []) == 4]
    if not candidates or not page_url.startswith("data:image/"):
        return
    import io
    import numpy as np
    from PIL import Image

    with Image.open(io.BytesIO(base64.b64decode(page_url.split(",", 1)[1]))) as page:
        if page.width * page.height > 20_000_000:
            return
        for p in candidates:
            x, y, w, h = map(float, p["bbox"])
            if not (0 <= x < x+w <= 1 and 0 <= y < y+h <= 1 and
                    0 < w*h*page.width*page.height <= 2_000_000):
                continue
            region = page.crop((round(x*page.width), round(y*page.height),
                                round((x+w)*page.width), round((y+h)*page.height)))
            image = np.asarray(region.convert("L"))
            result = _measure(image, 155)
            if not result or result != _measure(image, 165):
                continue
            lobes, options, marks = result
            if len(set(options)) != 4:
                continue
            desc = "→".join("峰" if v > 0 else "谷" for v in lobes)
            if len(marks) == 1 and all(c in p["question_text"] for c in "OPQ"):
                desc += f"，第{marks[0]}个内部过零点旁有标记（疑似P）"
                desc += f"，估读OQ约{len(lobes)/2:g}个波长，OP约{marks[0]/2:g}个波长"
            p["question_text"] += f"\n【图形识别】上图从左到右为{desc}。下列为各图偏离平衡位置后的半波顺序，请对照原图。"
            p["options"] = {k: "→".join("正半波" if v > 0 else "负半波" for v in seq)
                            for k, seq in zip("ABCD", options)}


def _travel(question, j, count):
    compact = re.sub(r"\s+", "", question)
    if not ("O点由平衡位置" in compact and "传播到Q" in compact and "OQ" in compact):
        return ""
    return (f"（按图中O为左端、Q为右端、P为标记点估算，OQ={count/2:g}λ，OP={j/2:g}λ，"
            f"波刚到Q时t₁={count/2:g}T，P起振时刻={j/2:g}T，"
            f"P先静止{j/2:g}个周期，再振动{(count-j)/2:g}个周期。"
            "请逐一核对波峰数、过零位置和时间轴，不要漏掉最右侧半波。）")
