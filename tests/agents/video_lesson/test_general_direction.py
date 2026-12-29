import pytest

from deeptutor.agents.video_lesson.beats import stamp_beats, add_chart_check
from deeptutor.agents.video_lesson.narration import Clip


def lesson(block):
    return {"narration":[{"id":"s","text":"第一组先测量。第二组再测量。第三组最后测量。"}],
            "scenes":[{"voice":"s","blocks":[block]}]}


NAMES = ["第一组","第二组","第三组"]


@pytest.mark.parametrize("block", [
    {"type":"table","rows":[[n, "值"] for n in NAMES]},
    {"type":"chart","labels":NAMES},
    {"type":"flow","steps":[{"title":n} for n in NAMES]},
    {"type":"timeline","events":[{"year":2000+i,"label":n} for i,n in enumerate(NAMES)]},
])
def test_without_authored_beats(block):
    spec = lesson(block)
    for shift in (70, 95):
        clip = Clip("", 300, [(0,"第一组先测量。"),(shift,"第二组再测量。"),(200,"第三组最后测量。")])
        stamp_beats(spec, {"s":clip})
        assert block["spokenFrames"] == [10,10+shift,210]


@pytest.mark.parametrize("labels", [NAMES[::-1], ["第一组","第一组","第三组"], ["第一组","第二组","第四组"]])
def test_ambiguous_cues(labels):
    block = {"type":"chart","labels":labels}
    stamp_beats(lesson(block), {})
    assert "spokenFrames" not in block


def test_negative_comparison():
    spec = lesson({"type":"chart","labels":NAMES,"series":[{"values":[-4,-5,-2]}]})
    add_chart_check(spec, "zh")
    stamp_beats(spec, {"s":Clip("",300,[])})
    scene = spec["scenes"][0]
    assert scene["checkpoint"]["answer"] == 2
    assert scene["prediction"]["at"] == 310
    assert scene["frames"] == 420
    scene["checkpoint"]["question"] = "保留教师题目"
    add_chart_check(spec, "zh")
    assert scene["checkpoint"]["question"] == "保留教师题目"


@pytest.mark.parametrize("values", [[1,2,2], [1,2], [1,2,float("nan")]])
def test_skip_unsafe_quiz(values):
    spec = lesson({"type":"chart","labels":NAMES,"series":[{"values":values}]})
    add_chart_check(spec, "zh")
    assert "checkpoint" not in spec["scenes"][0]
