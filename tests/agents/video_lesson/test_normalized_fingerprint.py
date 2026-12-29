"""Normalized-fingerprint cache keys: same-shape questions share a key when only numbers differ."""

from __future__ import annotations

import pytest

from deeptutor.agents.video_lesson import capability
from deeptutor.agents.video_lesson.capability import (
    _fingerprint,
    _normalized_fingerprint,
)


def test_normalized_matches_numbers_only() -> None:
    """换数字的同型题归一化后同键，精确键不同。"""
    a = "袋子里有 3 个红球和 5 个白球，摸出红球的概率"
    b = "袋子里有 7 个红球和 9 个白球，摸出红球的概率"
    assert _fingerprint(a, "zh", "m") != _fingerprint(b, "zh", "m")
    assert _normalized_fingerprint(a, "zh", "m") == _normalized_fingerprint(b, "zh", "m")


def test_normalized_handles_fractions_and_decimals() -> None:
    a = "计算 3/5 + 1/2"
    b = "计算 7/9 + 2/3"
    c = "计算 1.2 + 3.4"
    assert _normalized_fingerprint(a, "zh", "m") == _normalized_fingerprint(b, "zh", "m")
    assert _normalized_fingerprint(a, "zh", "m") == _normalized_fingerprint(c, "zh", "m")


def test_normalized_handles_units() -> None:
    a = "一个 1.2m 的杆子，受力 10N"
    b = "一个 3.5m 的杆子，受力 25N"
    assert _normalized_fingerprint(a, "zh", "m") == _normalized_fingerprint(b, "zh", "m")


def test_normalized_differs_when_structure_changes() -> None:
    """数字归一后仍要保留结构差异：换运算符/换语义不能误命中。"""
    a = "计算 3 加 5"
    b = "计算 3 乘 5"
    assert _normalized_fingerprint(a, "zh", "m") != _normalized_fingerprint(b, "zh", "m")


def test_normalized_pure_text_is_stable() -> None:
    """纯文字题不误归一：数字归一后应与原文结构一致。"""
    a = "什么是牛顿第一定律"
    b = "什么是牛顿第一定律"
    assert _normalized_fingerprint(a, "zh", "m") == _normalized_fingerprint(b, "zh", "m")


def test_normalized_differs_from_exact_scope() -> None:
    """归一化键与精确键不是同一个键，避免污染精确缓存。"""
    a = "摸出红球的概率 3/5"
    assert _normalized_fingerprint(a, "zh", "m") != _fingerprint(a, "zh", "m")
