# -*- coding: utf-8 -*-
"""版面矫正（services/page_rectify.py）的最小回归。

用合成图验证三件事：
1. 斜拍的纸面能被找到并拉正，输出比例接近原纸面；
2. 没有纸面（纯色图）时原样返回，绝不乱裁；
3. 过小的图不处理。
"""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("cv2")

from deeptutor.services.page_rectify import rectify_image_bytes, warp_with_corners  # noqa: E402


def _encode(image) -> bytes:
    import cv2

    ok, buf = cv2.imencode(".jpg", image)
    assert ok
    return buf.tobytes()


def _skewed_page() -> bytes:
    import cv2

    page = np.full((1400, 1000, 3), 248, np.uint8)
    for i in range(10):
        cv2.line(page, (60, 90 + i * 120), (940, 90 + i * 120), (60, 60, 60), 3)
    scene = np.full((1600, 1300, 3), 35, np.uint8)
    src = np.float32([[0, 0], [999, 0], [999, 1399], [0, 1399]])
    dst = np.float32([[260, 180], [1120, 260], [1050, 1480], [180, 1380]])
    warped = cv2.warpPerspective(page, cv2.getPerspectiveTransform(src, dst), (1300, 1600))
    mask = np.zeros((1600, 1300), np.uint8)
    cv2.fillConvexPoly(mask, dst.astype(np.int32), 255)
    out = np.where(mask[..., None].astype(bool), warped, scene)
    return _encode(out.astype(np.uint8))


def test_rectifies_skewed_page():
    out, info = rectify_image_bytes(_skewed_page())
    assert info["corrected"] is True
    assert info["corners"] is not None and len(info["corners"]) == 4
    # 纸面原始比例 1000:1400，拉正后不应被明显拉扁
    ratio = info["width"] / info["height"]
    assert 0.6 < ratio < 0.85
    assert len(out) > 1000


def test_plain_image_untouched():
    raw = _encode(np.full((900, 700, 3), 120, np.uint8))
    out, info = rectify_image_bytes(raw)
    assert info["corrected"] is False
    assert out == raw


def test_tiny_image_skipped():
    raw = _encode(np.full((120, 90, 3), 250, np.uint8))
    out, info = rectify_image_bytes(raw)
    assert info["corrected"] is False
    assert out == raw


def _manual_corners():
    return [[262, 182], [1126, 262], [1055, 1486], [184, 1386]]


def test_manual_warp_uses_given_corners():
    out, info = warp_with_corners(_skewed_page(), _manual_corners())
    assert info["corrected"] is True
    assert info["mode"] == "manual"
    assert 0.6 < info["width"] / info["height"] < 0.85


def test_manual_warp_rejects_degenerate_corners():
    raw = _skewed_page()
    # 四个点挤在一起 → 面积太小，必须拒绝（不能把图裁成一条）
    tiny = [[300, 300], [320, 300], [320, 320], [300, 320]]
    out, info = warp_with_corners(raw, tiny)
    assert info["corrected"] is False
    assert out == raw


def test_auto_handles_page_cut_by_frame():
    """纸面上沿被取景框切掉：闭合四边形找不到，靠纸面外接矩形兜底。"""
    import cv2

    scene = cv2.imdecode(np.frombuffer(_skewed_page(), np.uint8), cv2.IMREAD_COLOR)
    cut = scene[260:, :, :]  # 切掉上沿，纸面四边形不再闭合
    out, info = rectify_image_bytes(_encode(cut))
    assert info["corrected"] is True
    assert info["mode"] == "perspective"
    assert 0.6 < info["width"] / info["height"] < 0.95
