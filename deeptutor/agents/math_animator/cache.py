"""Similar-question cache for the math animator.

The math animator renders Manim video/images from generated code, which is
expensive (5 serial LLM stages + up to 5 Manim renders). A question that only
changes numbers ("3/5" -> "7/9") should reuse the already-rendered result instead
of re-running the whole pipeline. This mirrors the video_lesson capability's
two-level (exact -> normalized) fingerprint cache.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

# 数字（整数/小数/分数）归一化：换数字同型题映射到同一个键。
_NUMBER_RE = re.compile(
    r"\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?"  # 整数/小数/分数，如 3、1.2、3/5
    r"|(?<=[\d.])/\d+(?:\.\d+)?"  # 紧跟在数字后的 /分母，如 1/2
)


def _normalize_numbers(text: str) -> str:
    """把题干里的数字统一替换成占位符 ``#``，其余结构原样保留。"""
    return _NUMBER_RE.sub("#", str(text or ""))


def _fingerprint(
    text: str,
    language: str,
    model: str,
    output_mode: str,
    quality: str,
) -> str:
    """同一道题 + 同一语言/模型/输出形态/质量 → 同一个键。"""
    h = hashlib.sha256()
    h.update(str(text or "").strip().encode("utf-8"))
    h.update(b"|" + (language or "").encode("utf-8"))
    h.update(b"|" + (model or "").encode("utf-8"))
    h.update(b"|" + (output_mode or "").encode("utf-8"))
    h.update(b"|" + (quality or "").encode("utf-8"))
    return h.hexdigest()[:20]


def normalized_fingerprint(
    text: str,
    language: str,
    model: str,
    output_mode: str,
    quality: str,
) -> str:
    """换数字同型题的稳定键。"""
    return _fingerprint(_normalize_numbers(text), language, model, output_mode, quality)


def cache_dir(base_dir: Path, key: str) -> Path:
    return Path(base_dir) / "_cache" / key


def prune_cache(root: Path, keep: int = 200) -> None:
    """缓存目录最多保留 ``keep`` 份，按最近使用时间淘汰。"""
    try:
        entries = sorted(
            (p for p in root.iterdir() if p.is_dir()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return
    for stale in entries[keep:]:
        import shutil

        shutil.rmtree(stale, ignore_errors=True)


__all__ = [
    "cache_dir",
    "normalized_fingerprint",
    "prune_cache",
]
