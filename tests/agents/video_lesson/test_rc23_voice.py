from deeptutor.services.voice.speech_text import verbalize_latex_for_speech as say
from deeptutor.agents.video_lesson.narration import _pause
from deeptutor.agents.video_lesson.beats import measured_frames_from_marks


def test_science_prose():
    assert say("速度为12.5 m/s，加速度为2m/s²。") == "速度为12.5米每秒，加速度为2米每二次方秒。"
    assert say("反应生成CO₂和H2O。") == "反应生成二氧化碳和水。"
    assert say("温度为20℃，质量为2kg。") == "温度为20摄氏度，质量为2千克。"


def test_keep_identifiers_and_opt_out():
    assert say("反应记录CO2.txt和H2O2。") == "反应记录CO2.txt和H2O2。"
    assert say("速度为10m/s", math_speak=False) == "速度为10m/s"
    assert say("Use 10m/s", language="en") == "Use 10m/s"
    assert say("点O2与直线相交。") == "点O2与直线相交。"


def test_pause_by_grade_and_intent():
    gaps = [len(_pause("下一步。", band, False)) for band in
            ("primary_low", "primary_high", "junior", "senior_high")]
    assert gaps == sorted(set(gaps), reverse=True)
    assert len(_pause("猜一猜？", "primary_low", False)) > gaps[0]
    assert len(_pause("猜一猜？", "primary_low", True)) == gaps[-1]


def test_beats_never_interpolate_through_pauses():
    marks = [{"text": "左右", "at": 0, "end": 8}, {"text": "平衡", "at": 40, "end": 48}]
    beats = [{"say": "左"}, {"say": "右"}, {"say": "平衡"}]
    assert measured_frames_from_marks(beats, marks, 60) == [0, 4, 40]
