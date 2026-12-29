# -*- coding: utf-8 -*-
"""拍题照片的版面矫正（2026-11-26）。

背景：手机/相机拍的卷子几乎都带透视（本子斜放、镜头偏高），直接送去读题，
文字行会被拉成梯形：OCR 行框变歪、模型给的题目框跟着歪，框选不准、识别变慢。

这里只做一件确定性的事：找到纸面四边形 → 透视变换拉正 → 裁掉背景。
不做镜头畸变标定（需要相机内参，跨设备不通用），也不做去阴影/增强——
那属于识别前的另一层，先不混进来。

实现用 OpenCV：
1. 缩到长边 1000 做检测（快，且不受手机大图影响）；
2. 灰度 → 模糊 → Canny → 膨胀 → 找最大四边形轮廓；
3. 面积/长宽比不合理就放弃，返回原图（宁可不动，也不要把题裁掉）；
4. 用原图坐标做 warpPerspective，输出 JPEG。

所有失败路径都返回原图 + corrected=False，调用方无感降级。
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: 检测用缩略图长边。太小找不准边，太大慢。
_DETECT_SIDE = 1000
#: 纸面至少占画面这么多，否则可能是桌面/书本边缘误检。
_MIN_AREA_RATIO = 0.25
#: 矫正后长宽比超出这个范围，认为是误检（卷子不会这么细长）。
_MIN_ASPECT = 0.35
_MAX_ASPECT = 2.8


def _order_points(pts):
    """按左上/右上/右下/左下排序（标准做法：x+y、x-y）。"""
    import numpy as np

    pts = np.asarray(pts, dtype="float32").reshape(4, 2)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).reshape(-1)
    ordered = np.zeros((4, 2), dtype="float32")
    ordered[0] = pts[int(np.argmin(s))]  # 左上
    ordered[2] = pts[int(np.argmax(s))]  # 右下
    ordered[1] = pts[int(np.argmin(d))]  # 右上
    ordered[3] = pts[int(np.argmax(d))]  # 左下
    return ordered


def _find_page_quad(image):
    """返回检测缩略图坐标系下的四个角点，找不到返回 None。"""
    import cv2
    import numpy as np

    h, w = image.shape[:2]
    scale = _DETECT_SIDE / max(h, w)
    small = cv2.resize(image, (max(1, int(w * scale)), max(1, int(h * scale))))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(gray, 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    area_total = float(small.shape[0] * small.shape[1])
    best = None
    best_area = 0.0
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:8]:
        area = cv2.contourArea(contour)
        if area < area_total * _MIN_AREA_RATIO:
            continue
        peri = cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, 0.02 * peri, True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        if area > best_area:
            best = approx
            best_area = area
    if best is None:
        return None
    return _order_points(best.reshape(4, 2)) / scale


def _lift_paper_shadows(image):
    """Estimate local illumination on a small grayscale copy. Preserve geometry and ink."""
    import cv2
    import numpy as np

    h, w = image.shape[:2]
    small = cv2.resize(image, (96,96), interpolation=cv2.INTER_AREA)
    if np.mean(np.ptp(small, axis=2) > 38) > .18:
        return image
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    bg = cv2.GaussianBlur(cv2.dilate(gray, np.ones((5,5),np.uint8)), (11,11), 0)
    if np.median(bg) < 55 or np.percentile(bg, 10) >= 206:
        return image
    gain = np.clip(220.0 / np.maximum(bg, 1), 1, 1.85).astype(np.float32)
    result = image.copy()
    # Bound temporary memory on full-resolution scanner images.
    field = cv2.resize(gain, (w,h))
    for ch in range(3):
        result[:,:,ch] = cv2.multiply(image[:,:,ch], field, dtype=cv2.CV_8U)
    return result


def _encode(image, max_side: int = 2400) -> bytes | None:
    import cv2

    out = image
    h, w = out.shape[:2]
    if max(h, w) > max_side:
        shrink = max_side / max(h, w)
        out = cv2.resize(out, (int(w * shrink), int(h * shrink)))
    try:
        out = _lift_paper_shadows(out)
    except Exception:
        logger.warning("paper illumination adjustment skipped", exc_info=True)
    ok, buf = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    return buf.tobytes() if ok else None


def _find_paper_rect(image):
    """纸边被取景框切掉时的兜底：按"亮纸 vs 暗背景"找纸面外接矩形。

    闭合四边形要求四条边都在画面里，可手机拍整页时上/下沿经常被切掉。
    这时纸面仍然是画面里最大的一块亮区，用 Otsu 分出纸/桌面，取最大轮廓的
    最小外接旋转矩形——即使少一条边，矩形也能给出一个可用的四角。
    """
    import cv2
    import numpy as np

    h, w = image.shape[:2]
    scale = 900 / max(h, w)
    small = cv2.resize(image, (max(1, int(w * scale)), max(1, int(h * scale))))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    total = float(small.shape[0] * small.shape[1])

    best = None
    # Otsu 在"有很亮的 UI/白边"时会把阈值拉高、只留下白块，所以再试一次低分位阈值。
    candidates = []
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    candidates.append(otsu)
    for pct in (45, 55):
        thr = int(np.percentile(gray, pct))
        _, alt = cv2.threshold(gray, max(40, thr), 255, cv2.THRESH_BINARY)
        candidates.append(alt)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
    for mask in candidates:
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            continue
        contour = max(contours, key=cv2.contourArea)
        area = float(cv2.contourArea(contour))
        if area < total * 0.3:
            continue
        rect = cv2.minAreaRect(contour)
        rect_area = float(rect[1][0] * rect[1][1])
        if rect_area < total * 0.3:
            continue
        # 已经铺满整幅（没有可裁的桌面）就不动，避免白白重编码一次
        if rect_area > total * 0.97:
            continue
        # 纸面是矩形：轮廓面积应接近外接矩形（排除书堆/桌面杂物）
        if area / max(rect_area, 1.0) < 0.8:
            continue
        best = rect
        break
    if best is None:
        return None
    box = cv2.boxPoints(best)
    # 外扩 1%，避免把最外一列字裁掉
    center = box.mean(axis=0)
    box = center + (box - center) * 1.01
    box = np.clip(box, [0, 0], [small.shape[1] - 1, small.shape[0] - 1])
    return _order_points(box) / scale


def rectify_image_bytes(data: bytes) -> tuple[bytes, dict]:
    """矫正一张照片。返回 (jpeg_bytes, info)。

    info: {corrected, corners(原图像素坐标), angle, width, height}
    任何失败都返回原 bytes，corrected=False。
    """
    info: dict = {"corrected": False, "mode": "", "corners": None, "angle": 0.0, "width": 0, "height": 0}
    try:
        import cv2
        import numpy as np
    except Exception as exc:  # noqa: BLE001 — 缺 OpenCV 时静默降级
        logger.warning("rectify: cv2 unavailable: %s", exc)
        return data, info

    raw = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if image is None:
        return data, info
    h, w = image.shape[:2]
    if min(h, w) < 400:
        # 太小的图（缩略图/裁过的题）不值得矫正，也没法可靠找纸边。
        info.update(width=w, height=h)
        return data, info

    try:
        quad = _find_page_quad(image)
    except Exception:  # noqa: BLE001 — 检测异常按"未矫正"处理
        logger.warning("rectify: quad detection failed", exc_info=True)
        quad = None
    if quad is None:
        # 纸边被切掉：退一步用纸面外接矩形（少一条边也能给出四角）
        try:
            quad = _find_paper_rect(image)
        except Exception:  # noqa: BLE001
            logger.warning("rectify: paper rect detection failed", exc_info=True)
            quad = None
    if quad is None:
        # 纸边被取景框切掉 / 纸与桌面同色时，自动检测不可靠：原样返回，
        # 由前端"拉正"让用户拖四个角（warp_with_corners）——比赌一个角度安全。
        info.update(width=w, height=h)
        return data, info

    tl, tr, br, bl = quad
    width = float(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    height = float(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    if width < 100 or height < 100:
        info.update(width=w, height=h)
        return data, info
    aspect = width / height
    if not (_MIN_ASPECT <= aspect <= _MAX_ASPECT):
        info.update(width=w, height=h)
        return data, info

    dst = np.array(
        [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]],
        dtype="float32",
    )
    matrix = cv2.getPerspectiveTransform(quad.astype("float32"), dst)
    warped = cv2.warpPerspective(
        image, matrix, (int(round(width)), int(round(height))),
        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE,
    )
    encoded = _encode(warped)
    if encoded is None:
        info.update(width=w, height=h)
        return data, info

    info.update(
        corrected=True,
        mode="perspective",
        corners=[[round(float(x), 1), round(float(y), 1)] for x, y in quad],
        angle=round(float(np.degrees(np.arctan2(tr[1] - tl[1], tr[0] - tl[0]))), 2),
        width=min(warped.shape[1], 2400),
        height=int(warped.shape[0] * min(1.0, 2400 / max(warped.shape[1], warped.shape[0]))),
    )
    return encoded, info

def warp_with_corners(data: bytes, corners: list[list[float]]) -> tuple[bytes, dict]:
    """按用户给的四角拉正（手动模式）。corners 顺序：左上/右上/右下/左下，原图像素坐标。

    自动检测在"纸边被切掉 / 纸和桌面同色"时找不到闭合四边形，这时只能靠人眼定四角。
    校验不通过就返回原图——手工坐标也可能是手滑点错的。
    """
    import cv2
    import numpy as np

    info: dict = {"corrected": False, "mode": "", "angle": 0.0, "width": 0, "height": 0}
    if not corners or len(corners) != 4:
        return data, info
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return data, info
    h, w = image.shape[:2]
    pts = np.asarray(corners, dtype="float32").reshape(4, 2)
    if np.any(pts[:, 0] < 0) or np.any(pts[:, 1] < 0) or np.any(pts[:, 0] > w) or np.any(pts[:, 1] > h):
        return data, info
    area = float(abs(cv2.contourArea(pts)))
    if area < (h * w) * 0.08:
        return data, info
    tl, tr, br, bl = pts
    width = float(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    height = float(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    if width < 120 or height < 120:
        return data, info
    dst = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype="float32")
    matrix = cv2.getPerspectiveTransform(pts, dst)
    warped = cv2.warpPerspective(
        image, matrix, (int(round(width)), int(round(height))),
        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE,
    )
    encoded = _encode(warped)
    if encoded is None:
        return data, info
    info.update(
        corrected=True,
        mode="manual",
        angle=round(float(np.degrees(np.arctan2(tr[1] - tl[1], tr[0] - tl[0]))), 2),
        width=min(warped.shape[1], 2400),
        height=int(warped.shape[0] * min(1.0, 2400 / max(warped.shape[1], warped.shape[0]))),
    )
    return encoded, info
