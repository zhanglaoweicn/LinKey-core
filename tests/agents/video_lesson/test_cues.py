"""Caption cue splitting: long narration becomes short, readable cues."""

from __future__ import annotations

import json

from deeptutor.agents.video_lesson.narration import (
    CUE_MIN_FRAMES,
    Clip,
    split_captions,
    voice_module,
)

LONG_ZH = (
    "先看正方形里的垂直条件，它能把一组角联系起来；"
    "再看矩形里的三十度角，用三角函数把边长关系定下来；"
    "最后把两种方法合起来，就是这道题的通用思路。"
)


def test_short_caption_is_unchanged():
    assert split_captions([(0, "先看结论。")], 120) == [(0, "先看结论。")]


def test_long_chinese_caption_splits_and_preserves_text():
    cues = split_captions([(0, LONG_ZH)], 300)
    assert len(cues) > 1
    assert "".join(text for _, text in cues) == LONG_ZH
    assert cues[0][0] == 0
    assert all(b[0] > a[0] for a, b in zip(cues, cues[1:]))
    assert cues[-1][0] < 300


def test_split_cues_keep_a_minimum_dwell():
    cues = split_captions([(0, LONG_ZH)], 300)
    assert all(
        b[0] - a[0] >= CUE_MIN_FRAMES for a, b in zip(cues, cues[1:])
    )


def test_english_caption_splits_on_words():
    text = (
        "First, look at the square and connect the two right angles. "
        "Then use the thirty degree angle to fix the side lengths, "
        "and finally combine both methods into one general approach."
    )
    cues = split_captions([(30, text)], 360)
    assert len(cues) > 1
    assert cues[0][0] == 30
    assert all(cue.strip() for _, cue in cues)
    assert all(len(cue) <= 80 for _, cue in cues)


def test_short_window_keeps_one_cue():
    cues = split_captions([(0, LONG_ZH)], 40)
    assert cues == [(0, LONG_ZH)]


def test_voice_module_serializes_split_captions():
    clip = Clip(LONG_ZH, 300, [(0, LONG_ZH)], b"ID3")
    module = voice_module({"s1": clip})
    payload = json.loads(module.split("=", 1)[1].strip().rstrip(";"))
    assert len(payload["s1"]["captions"]) > 1
    assert payload["s1"]["captions"][0]["at"] == 0
    assert all(
        b["at"] > a["at"]
        for a, b in zip(payload["s1"]["captions"], payload["s1"]["captions"][1:])
    )
