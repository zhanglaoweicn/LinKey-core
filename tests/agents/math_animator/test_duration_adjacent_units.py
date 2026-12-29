"""时长解析：相邻的「分」「秒」是同一个时长，不是一个。

移植自上游 #2684。中文用户最常说「做一个 1 分 30 秒的视频」，旧实现只认出
分钟，目标时长会被读成 60 秒，动画短了近三分之一。
"""

from __future__ import annotations

import pytest

from deeptutor.agents.math_animator.duration_utils import parse_target_duration_seconds


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Create a 1 minute 30 seconds video", 90.0),
        ("1minute30seconds", 90.0),
        ("1m30s", 90.0),
        ("1分钟30秒", 90.0),
        ("1 分 30 秒", 90.0),
        ("1.5 minutes 30.5 seconds", 120.5),
        ("0.5m15.25s", 45.25),
        ("1m30s or 2m10s", 130.0),
        ("Intro 1m30s; outro 30 seconds", 90.0),
        ("做一个 2 分钟的视频", 120.0),
    ],
)
def test_adjacent_minute_and_second_units_combine(text: str, expected: float) -> None:
    assert parse_target_duration_seconds(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", ["3 main ideas", "5 sides", "", "没有数字"])
def test_ordinary_words_after_a_number_are_not_durations(text: str) -> None:
    assert parse_target_duration_seconds(text) is None
