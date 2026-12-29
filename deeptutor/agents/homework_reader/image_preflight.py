"""Local image preflight before uploading a homework photo.

Ports the deterministic quality checks used by photo-first study apps
(sharpness, dark/exposure, blank/uniform, resolution) so a blurry or blank
shot is caught on the device/in the browser before it burns an OCR/LLM call.

Pure PIL + numpy; returns warnings, never raises on malformed input.
"""

from __future__ import annotations

import base64
import io
import math
from typing import Any

try:  # Pillow/numpy are in the desktop runtime; keep import failures graceful.
    from PIL import Image, ImageOps
except Exception:  # pragma: no cover - missing Pillow degrades to {"ok": False}
    Image = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

#: Metrics are computed on a downscaled copy so cost is bounded for 12MP photos.
METRIC_MAX_SIDE = 512
#: Below this, a 96–512px gray image has too little detail to be a readable page.
MIN_EDGE_PX = 480
#: A nearly black photo (mean luma 0–255).
DARK_MEAN = 28.0
#: Flat/blank pages have almost no luminance spread (std < 2).
UNIFORM_STD = 2.0
#: Sharpness = laplacian_variance / (120 + laplacian_variance); matches the
#: consumer app's calibrated score (blur < 0.25, crisp pages > 0.7).
SHARPNESS_BLUR = 0.25

_SUGGESTIONS = {
    "too_small": "照片分辨率偏低，请靠近题目或重拍高清照片。",
    "too_dark": "画面偏暗，建议补光或开闪光灯后重拍。",
    "uniform": "画面几乎是空白的，请对准题目内容再拍。",
    "blurry": "这张有点糊，建议保持镜头稳定后重拍。",
}


def decode_data_url(image_data_url: str) -> bytes | None:
    """Extract raw image bytes from a data URL (or bare base64)."""
    text = str(image_data_url or "").strip()
    if not text:
        return None
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    try:
        return base64.b64decode(text, validate=False)
    except Exception:  # noqa: BLE001 — malformed input returns a typed failure
        return None


def _fail(error: str) -> dict[str, Any]:
    return {
        "ok": False,
        "width": 0,
        "height": 0,
        "brightness": 0.0,
        "contrast": 0.0,
        "laplacian_variance": 0.0,
        "sharpness": 0.0,
        "uniform": False,
        "too_dark": False,
        "too_small": False,
        "blurry": False,
        "usable": False,
        "issues": [],
        "suggestion": "",
        "error": error,
    }


def _analyze_gray(gray: "np.ndarray", width: int, height: int) -> dict[str, Any]:
    """Compute brightness/contrast/Laplacian sharpness from a gray float array."""
    brightness = float(gray.mean()) if gray.size else 0.0
    contrast = float(gray.std()) if gray.size else 0.0
    if height >= 4 and width >= 4:
        lap = (
            -4.0 * gray[1:-1, 1:-1]
            + gray[:-2, 1:-1]
            + gray[2:, 1:-1]
            + gray[1:-1, :-2]
            + gray[1:-1, 2:]
        )
        laplacian_variance = float(lap.var())
    else:
        laplacian_variance = 0.0
    sharpness = laplacian_variance / (120.0 + laplacian_variance) if laplacian_variance > 0 else 0.0
    uniform = contrast < UNIFORM_STD
    too_dark = brightness < DARK_MEAN or (brightness < 40 and contrast < 6)
    too_small = min(width, height) < MIN_EDGE_PX
    blurry = (not uniform) and sharpness < SHARPNESS_BLUR
    issues: list[str] = []
    if too_small:
        issues.append("too_small")
    if too_dark:
        issues.append("too_dark")
    if uniform:
        issues.append("uniform")
    if blurry:
        issues.append("blurry")
    usable = not (too_small or too_dark or uniform)
    suggestion = "；".join(_SUGGESTIONS[key] for key in issues[:2])
    return {
        "ok": True,
        "width": int(width),
        "height": int(height),
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "laplacian_variance": round(laplacian_variance, 2),
        "sharpness": round(sharpness, 4),
        "uniform": uniform,
        "too_dark": too_dark,
        "too_small": too_small,
        "blurry": blurry,
        "usable": usable,
        "issues": issues,
        "suggestion": suggestion,
        "error": "",
    }


def preflight_bytes(raw: bytes) -> dict[str, Any]:
    """Analyze raw JPEG/PNG/WebP bytes; returns the preflight report."""
    if Image is None or np is None:
        return _fail("Pillow/numpy unavailable")
    if not raw:
        return _fail("empty image")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("L")
            width, height = img.size
            if width <= 0 or height <= 0:
                return _fail("invalid image dimensions")
            scale = min(1.0, METRIC_MAX_SIDE / max(width, height))
            if scale < 1.0:
                img = img.resize(
                    (max(1, round(width * scale)), max(1, round(height * scale))),
                    Image.Resampling.BILINEAR,
                )
            gray = np.asarray(img, dtype=np.float64)
    except Exception as exc:  # noqa: BLE001 — never block the caller
        return _fail(f"decode failed: {exc}")
    return _analyze_gray(gray, width, height)


def preflight_data_url(image_data_url: str) -> dict[str, Any]:
    """Analyze a data URL / base64 homework photo."""
    raw = decode_data_url(image_data_url)
    if raw is None:
        return _fail("invalid image data")
    return preflight_bytes(raw)


__all__ = [
    "DARK_MEAN",
    "MIN_EDGE_PX",
    "SHARPNESS_BLUR",
    "UNIFORM_STD",
    "decode_data_url",
    "preflight_bytes",
    "preflight_data_url",
]
