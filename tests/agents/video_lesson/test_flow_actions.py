"""Regression cases for narrated flow diagrams, including the geography lesson."""
from types import SimpleNamespace

from deeptutor.agents.video_lesson.beats import stamp_beats
from deeptutor.agents.video_lesson.lesson_spec import _normalize_beats


def _rain():
    titles = ["暖湿气流遇山地", "沿迎风坡抬升", "冷却凝结致雨", "背风坡下沉增温"]
    lines = ["暖湿气流遇到山地，会沿迎风坡被抬升。", "空气上升冷却凝结，成云致雨，迎风坡多雨。",
             "气流越过山顶下沉增温，背风坡就少雨。", "所以山脉两侧，降水可以差得很多。"]
    beats = [{"say": text, "reveal": [] if i else [0], "focus": 0, "focusElement": f"step:{i}"}
             for i, text in enumerate(lines)]
    block = {"type": "flow", "steps": [{"title": t} for t in titles]}
    scene = {"voice": "s5", "frames": 540, "blocks": [block], "beats": beats}
    marks = [{"text": t, "at": at} for t, at in zip(
        ["暖湿气流遇到山地，", "会沿迎风坡被抬升。", *lines[1:]], [0, 60, 120, 265, 385])]
    return scene, SimpleNamespace(frames=482, marks=marks, captions=[])


def test_one_sentence_two_actions_and_stable_rebuild():
    scene, clip = _rain()
    for _ in range(2):
        stamp_beats({"scenes": [scene]}, {"s5": clip})
        block = scene["blocks"][0]
        assert block["stepFrames"] == [10, 70, 130, 275]
        assert block["spotSpans"] == [[10, 70, "step:0"], [70, 130, "step:1"],
                                      [130, 275, "step:2"], [275, 540, "step:3"]]
        assert [b["atFrames"] for b in scene["beats"]] == [10, 130, 275, 395]


def test_no_word_marks_no_invented_mid_sentence_time():
    scene, clip = _rain()
    clip.marks = []
    diagnostics = stamp_beats({"scenes": [scene]}, {"s5": clip})
    assert any(d.code == "flow-focus-uncertain" for d in diagnostics)
    assert scene["beats"][1]["focusElement"] == "step:1"


def test_repeated_title_keeps_authored_focus():
    scene, clip = _rain()
    scene["blocks"][0]["steps"][1]["title"] = "暖湿气流遇山地"
    stamp_beats({"scenes": [scene]}, {"s5": clip})
    assert scene["beats"][1]["focusElement"] == "step:1"


def test_same_length_changed_number_is_not_a_valid_slice():
    diagnostics = []
    assert not _normalize_beats([{"say": "电压为三伏。", "reveal": [0]}],
                                [{"type": "text"}], "电压为五伏。", "scene", diagnostics)
    assert diagnostics[0].code == "beats-dropped"

def test_rain_timeline_and_unrelated_flow_fallback():
    scene, clip = _rain()
    stamp_beats({"scenes": [scene]}, {"s5": clip})
    block = scene["blocks"][0]
    cues = block["rainTimeline"]
    assert cues[:3] == [10, 70, 130]
    assert cues[5] == 275
    assert all(a < b for a,b in zip(cues,cues[1:]))
    block["steps"][0]["title"] = "其他流程"
    stamp_beats({"scenes": [scene]}, {"s5": clip})
    assert "rainTimeline" not in block


def test_rain_timing_uses_spoken_words():
    scene, clip = _rain()
    pieces = ["暖湿气流遇到山地，", "会沿迎风坡被抬升。", "空气上升冷却", "凝结，成云",
              "致雨，迎风坡多雨。", "气流越过山顶", "下沉增温，背风坡就少雨。", "所以山脉两侧，降水可以差得很多。"]
    clip.marks = [{"text": t, "at": at} for t, at in zip(pieces, [0,60,120,164,200,265,305,385])]
    stamp_beats({"scenes": [scene]}, {"s5": clip})
    assert scene["blocks"][0]["rainTimeline"] == [10,70,130,174,210,275,315,395]
