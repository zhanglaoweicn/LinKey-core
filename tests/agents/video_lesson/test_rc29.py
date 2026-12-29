from types import SimpleNamespace
import pytest
from deeptutor.agents.video_lesson.director import storyboard_guidance, visual_conflicts
from deeptutor.agents.video_lesson.delivery import delivery_report
from deeptutor.agents.video_lesson.content_check import check_content
from deeptutor.services.teaching_policy import enforce_image_policy

policy = SimpleNamespace(subject="biology", image_allowed=True, image_kinds=["illustration","labeled"],
                         image_max=1, image_reason="test")


@pytest.mark.parametrize("topic,kind", [("细胞结构","labeled"),("人物关系","tree"),("中国地图","chinaMap"),
                                        ("解方程","formula"),("化学实验","chemEq"),("五四运动","timeline")])
def test_plan(topic, kind):
    assert kind in storyboard_guidance(topic, policy)
    assert not storyboard_guidance("只用文字"+topic, policy)


def test_picture_budget():
    original = {"type":"labeled","base":{"ref":"question_figure","prompt":"never"}}
    target = {"type":"labeled","base":{"prompt":"cell"},"parts":[{"label":"细胞膜"}]}
    spec = {"scenes":[{"blocks":[{"type":"illustration","prompt":"intro"},original,target]}]}
    assert len(enforce_image_policy(spec, policy)) == 1
    assert spec["scenes"][0]["blocks"] == [original,target]
    assert original["base"] == {"ref":"question_figure"}
    assert target["base"]["prompt"] == "cell"


def test_conflict_and_score():
    block = {"type":"timeline","events":[{"year":1919,"label":"五四运动"}]}
    text = "五四运动发生于1918年。"
    spec = {"scenes":[{"voice":"a","blocks":[block]}],"narration":[{"id":"a","text":text}]}
    assert "event-year-conflict" in [x["code"] for x in check_content(spec)]
    report = delivery_report(spec, {"a":SimpleNamespace(audio=b"x", captions=[(0,text)])}, [])
    assert report["presentation"]["score"] < 100
    assert "visual_conflict" in report["presentation"]["scenes"][0]["review"]
    spec["narration"][0]["text"] = "五四运动发生于1919年。"
    assert not visual_conflicts(spec)
    spec["narration"][0]["text"] = "五四运动发生于1918年吗？"
    assert not visual_conflicts(spec)


def test_bond():
    block = {"type":"particle","atoms":[{},{}],"bonds":[{"order":2}]}
    spec = {"scenes":[{"voice":"a","blocks":[block]}],"narration":[{"id":"a","text":"图中两个原子之间是单键。"}]}
    assert visual_conflicts(spec)[0]["code"] == "bond-order-conflict"
    block["bonds"][0]["order"] = 1
    assert not visual_conflicts(spec)
    assert delivery_report({}, {}, [])["presentation"]["score"] is None
