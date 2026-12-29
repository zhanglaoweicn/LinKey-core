"""Local photo preflight: sharpness / dark / blank / small checks."""

from __future__ import annotations

import base64
import io
import random

import pytest

from deeptutor.agents.homework_reader.image_preflight import preflight_bytes, preflight_data_url

Image = pytest.importorskip("PIL.Image")


def _jpeg(img, quality: int = 90) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _data_url(raw: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode()


def test_blank_white_page_is_flagged_uniform_and_blurry() -> None:
    img = Image.new("RGB", (1200, 1600), (250, 250, 250))
    report = preflight_bytes(_jpeg(img))
    assert report["ok"] is True
    assert report["usable"] is False
    assert "uniform" in report["issues"]
    assert report["uniform"] is True
    assert report["suggestion"]


def test_dark_photo_is_flagged_too_dark() -> None:
    img = Image.new("RGB", (1000, 1400), (8, 8, 8))
    report = preflight_bytes(_jpeg(img))
    assert report["ok"] is True
    assert report["too_dark"] is True
    assert "too_dark" in report["issues"]
    assert report["usable"] is False


def test_tiny_image_is_flagged_too_small() -> None:
    img = Image.new("RGB", (160, 120), (128, 128, 128))
    report = preflight_bytes(_jpeg(img))
    assert report["ok"] is True
    assert report["too_small"] is True
    assert "too_small" in report["issues"]


def test_sharp_text_like_image_passes_as_usable() -> None:
    img = Image.new("RGB", (1000, 1400), (245, 245, 245))
    px = img.load()
    # Synthetic printed lines: dark horizontal bands on light paper.
    for y in range(80, 1320, 46):
        for x in range(80, 920):
            if (x // 4 + y // 8) % 7 != 0:
                px[x, y] = (20, 20, 20)
                if y + 1 < 1400:
                    px[x, y + 1] = (24, 24, 24)
    for y in range(100, 1300, 92):
        for x in range(100, 900, 40):
            for dy in range(14):
                for dx in range(18):
                    if 0 <= y + dy < 1400 and x + dx < 1000:
                        px[x + dx, y + dy] = (15, 15, 15)
    report = preflight_bytes(_jpeg(img))
    assert report["ok"] is True
    assert report["too_dark"] is False
    assert report["uniform"] is False
    assert report["too_small"] is False
    assert report["sharpness"] > 0.25
    assert report["usable"] is True


def test_invalid_data_url_returns_typed_failure() -> None:
    report = preflight_data_url("not-an-image")
    assert report["ok"] is False
    assert report["error"]
    assert report["usable"] is False
