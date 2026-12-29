"""The player, board and checkpoint overlay share one validated timeline."""
import json
import re

from deeptutor.agents.video_lesson.runtime import _board_snippet, _checkpoint_snippet


def board_rows(html):
    return json.loads(re.search(r"const frames = (.*?);\n", html).group(1))


def test_board_uses_actual_timing_and_does_not_include_answers():
    spec = {"scenes": [
        {"heading": "图示", "blocks": [{"type": "solid", "points": [{"id": "A"}]}],
         "beats": [{"say": "观察 A"}], "checkpoint": {"answer": "private-answer"}},
        {"heading": "求法向量", "blocks": [{"type": "flow", "steps": [
            {"title": "AC = (1,2,0)", "detail": "C 减 A"}, "求点积"]}]},
        {"heading": "变式练习", "blocks": [{"type": "formula", "latex": "x=1"}]},
    ]}
    html = _board_snippet(spec, [{"start": 0}, {"start": 384}, {"start": 709}])
    rows = board_rows(html)
    assert rows[1]["start"] == 384
    assert rows[1]["figure"]["type"] == "solid"
    assert rows[2]["figure"] is None
    assert rows[1]["rows"] == [["AC = (1,2,0)", "C 减 A"], ["求点积", ""]]
    assert "private-answer" not in html


def test_board_escapes_content_and_skips_legacy_lessons():
    spec = {"scenes": [{"heading": "</script><span>text</span>", "blocks": []}]}
    html = _board_snippet(spec, [{"start": 0}])
    assert "</script><span>" not in html
    assert board_rows(html)[0]["heading"] == spec["scenes"][0]["heading"]
    assert _board_snippet(None, None) == ""
    assert _board_snippet(spec, []) == ""


def test_checkpoint_replays_from_start_and_pauses_after_explanation():
    cp = {"scene_index": 0, "frame": 0, "answer": 1, "question": "选哪项？",
          "options": ["甲", "乙"]}
    for timing, expected in [(None, (0, 0)), ([{"start": 430, "duration": 315}], (430, 733))]:
        html = _checkpoint_snippet([cp], "", is_zh=True, timings=timing)
        [row] = json.loads(re.search(r"window\.__LK_CHECKPOINTS__ = (.*?);", html).group(1))
        assert (row["frame"], row["end_frame"]) == expected
