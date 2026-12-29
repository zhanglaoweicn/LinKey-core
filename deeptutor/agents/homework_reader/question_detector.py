"""Optional on-device question-box detector (YOLO ONNX, letterbox 1280).

Ports the deterministic parts of a shipped consumer study app (2026-12-20):
letterbox preprocessing, candidate filter/selection heuristic, and output
normalization. The model itself is opt-in via ``DEEPTUTOR_QUESTION_ONNX`` so
the app never downloads weights; absence is a typed "unavailable" result and
callers fall back to the existing OCR line/bbox pipeline.

Output contract: ``bbox`` is normalized [x0, y0, x1, y1] in 0..1 on the
original image's coordinate space.
"""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
from typing import Any, Iterable

INPUT_SIZE = 1280
MIN_SCORE = 0.08
MIN_WIDTH = 0.08
MIN_HEIGHT = 0.04

_SESSION_CACHE: dict[str, Any] = {}


def letterbox_geometry(width: float, height: float, size: int = INPUT_SIZE) -> dict[str, float]:
    """Scale to fit ``size`` (preserving aspect) and centered padding offsets."""
    if width <= 0 or height <= 0:
        raise ValueError("image dimensions must be positive")
    scale = min(size / float(width), size / float(height))
    pad_x = (size - width * scale) / 2.0
    pad_y = (size - height * scale) / 2.0
    return {"scale": scale, "pad_x": pad_x, "pad_y": pad_y, "size": float(size)}


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def select_best_question(
    rows: Iterable[Iterable[float]],
    width: int,
    height: int,
    *,
    input_size: int = INPUT_SIZE,
) -> dict[str, Any] | None:
    """Pick the best question box from ``[x1, y1, x2, y2, score, class]`` rows.

    Mirrors the reference heuristic: accept score >= 0.08, class 0, minimum
    normalized width 8% / height 4%; score = ``conf + 0.2*min(area, 0.35)
    - 0.35*centre_distance - 0.6*max(area - 0.4, 0)`` so a large, reasonably
    centred but not page-filling box wins. Coordinates may be absolute in the
    letterbox canvas or already normalized (``max <= 1.5``).
    """
    if width <= 0 or height <= 0:
        raise ValueError("image dimensions must be positive")
    geo = letterbox_geometry(width, height, input_size)
    scale, pad_x, pad_y, size = geo["scale"], geo["pad_x"], geo["pad_y"], geo["size"]
    best: dict[str, Any] | None = None
    best_score = float("-inf")
    for row in rows or []:
        try:
            values = [float(v) for v in row]
        except (TypeError, ValueError):
            continue
        if len(values) != 6:
            continue
        x1, y1, x2, y2, conf, cls = values
        if not (MIN_SCORE <= conf <= 1.0) or cls != 0.0:
            continue
        factor = 1.0 if max(x1, y1, x2, y2) > 1.5 else float(size)
        nx1 = _clamp01((min(x1, x2) * factor - pad_x) / scale / float(width))
        nx2 = _clamp01((max(x1, x2) * factor - pad_x) / scale / float(width))
        ny1 = _clamp01((min(y1, y2) * factor - pad_y) / scale / float(height))
        ny2 = _clamp01((max(y1, y2) * factor - pad_y) / scale / float(height))
        w, h = nx2 - nx1, ny2 - ny1
        if w < MIN_WIDTH or h < MIN_HEIGHT:
            continue
        area = w * h
        cx, cy = (nx1 + nx2) / 2.0, (ny1 + ny2) / 2.0
        score = (
            conf
            + min(area, 0.35) * 0.2
            - 0.35 * ((cx - 0.5) ** 2 + (cy - 0.5) ** 2) ** 0.5
            - max(area - 0.4, 0.0) * 0.6
        )
        if score > best_score:
            best_score = score
            best = {
                "bbox": [
                    round(nx1, 3), round(ny1, 3), round(nx2, 3), round(ny2, 3)
                ],
                "score": round(conf, 4),
                "rank_score": round(score, 4),
                "area": round(area, 4),
            }
    return best


def model_path() -> str:
    return os.environ.get("DEEPTUTOR_QUESTION_ONNX", "").strip()


def _load_session(path: str):
    if path in _SESSION_CACHE:
        return _SESSION_CACHE[path]
    import onnxruntime as ort

    session = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    _SESSION_CACHE[path] = session
    return session


def _preprocess(data: bytes) -> tuple[Any, int, int]:
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        width, height = img.size
        geo = letterbox_geometry(width, height)
        scale = geo["scale"]
        resized = img.resize(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.Resampling.BILINEAR,
        )
        canvas = Image.new("RGB", (INPUT_SIZE, INPUT_SIZE), (0, 0, 0))
        canvas.paste(
            resized,
            (round((INPUT_SIZE - resized.width) / 2), round((INPUT_SIZE - resized.height) / 2)),
        )
        arr = np.asarray(canvas, dtype=np.float32) / 255.0
        arr = np.transpose(arr, (2, 0, 1))[None, ...]
        return arr, width, height


def detect_questions(image_data_url: str, *, model: str | None = None) -> dict[str, Any]:
    """Run the optional YOLO ONNX detector; never raises on missing model/input."""
    path = str(model or model_path()).strip()
    if not path or not Path(path).is_file():
        return {
            "ok": False,
            "available": False,
            "error": "未配置本地题目检测模型（DEEPTUTOR_QUESTION_ONNX），请手动框选题目。",
        }
    text = str(image_data_url or "").strip()
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    try:
        raw = base64.b64decode(text, validate=False)
    except Exception:  # noqa: BLE001
        return {"ok": False, "available": True, "error": "invalid image data"}
    if not raw:
        return {"ok": False, "available": True, "error": "empty image"}
    try:
        tensor, width, height = _preprocess(raw)
        session = _load_session(path)
        inputs = {session.get_inputs()[0].name: tensor}
        outputs = session.run(None, inputs)
        rows = outputs[0][0] if hasattr(outputs[0], "shape") else outputs[0]
        best = select_best_question(rows, width, height)
        return {
            "ok": True,
            "available": True,
            "bbox": best["bbox"] if best else None,
            "score": best["score"] if best else 0.0,
            "rank_score": best["rank_score"] if best else 0.0,
            "width": width,
            "height": height,
            "error": "" if best else "no question box detected",
        }
    except Exception as exc:  # noqa: BLE001 — optional detector must not block callers
        return {"ok": False, "available": True, "error": f"inference failed: {exc}"}


__all__ = [
    "INPUT_SIZE",
    "MIN_HEIGHT",
    "MIN_SCORE",
    "MIN_WIDTH",
    "detect_questions",
    "letterbox_geometry",
    "model_path",
    "select_best_question",
]
