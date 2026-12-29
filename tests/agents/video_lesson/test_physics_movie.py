import pytest

from deeptutor.agents.video_lesson.physics_movie import make_draft
from deeptutor.agents.video_lesson.content_check import check_content
from deeptutor.agents.video_lesson.capability import _spec_rule_issue
from deeptutor.agents.video_lesson.beats import stamp_beats


@pytest.mark.parametrize("question,topic", [
    ("生成杠杆平衡视频课件", "lever"),
    ("定滑轮与动滑轮", "pulley"),
    ("串并联电路", "circuit"),
])
def test_movie(question, topic):
    draft = make_draft(question)
    assert draft and not check_content(draft.spec, question=question)
    assert not _spec_rule_issue(question, draft.spec)
    scenes = draft.spec["scenes"]
    stamp_beats(draft.spec, {s["voice"]: {"frames":300} for s in scenes})
    assert [s["variant"] for s in scenes] == [0, 1]
    for scene in scenes:
        assert scene["physicsDemo"] == topic
        first, second = scene["beats"]
        assert first["atFrames"] < second["atFrames"]


@pytest.mark.parametrize("question", ["串联电路中有三个电阻", "杠杆平衡，左臂10cm", "滑轮组", "带摩擦的滑轮"])
def test_keep_problem(question):
    assert make_draft(question) is None


def test_combined_movie():
    question = "生成杠杆、滑轮和电路实验视频课件"
    draft = make_draft(question)
    assert not _spec_rule_issue(question, draft.spec)
    assert not check_content(draft.spec, question=question)
    assert len({s["voice"] for s in draft.spec["scenes"]}) == len(draft.narration) == 6
    for scene in draft.spec["scenes"]:
        scene.pop("physicsDemo")
    assert any(d["code"] == "visual-too-sparse" for d in check_content(draft.spec, question))
