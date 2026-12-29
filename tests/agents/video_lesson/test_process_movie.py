import pytest

from deeptutor.agents.video_lesson.process_movie import make_draft
from deeptutor.agents.video_lesson.capability import _spec_rule_issue, _checkpoints_from_spec
from deeptutor.agents.video_lesson.content_check import check_content
from deeptutor.agents.video_lesson.beats import stamp_beats
from deeptutor.agents.video_lesson.narration import Clip


@pytest.mark.parametrize("topic,answer", [("肺泡气体交换",1), ("海陆间水循环",2), ("溶质扩散",0), ("气孔的开闭",1), ("食盐水蒸发结晶",0), ("凹岸与凸岸",2)])
def test_process(topic, answer):
    spec = make_draft("生成"+topic+"视频课件").spec
    assert not _spec_rule_issue(topic,spec)
    assert not check_content(spec, question=topic)
    scenes = spec["scenes"]
    stamp_beats(spec, {s["voice"]:Clip("",240,[]) for s in scenes})
    assert scenes[0]["frames"] == 360
    assert not check_content(spec, question=topic)
    checks = _checkpoints_from_spec(spec, [])
    assert len(checks) == 1 and checks[0]["answer"] == answer
    assert all(bool(t) == (i != answer) for i,t in enumerate(checks[0]["option_feedback"]))


@pytest.mark.parametrize("field", ["answer","states","say","text"])
def test_mismatch(field):
    spec = make_draft("气孔的开闭").spec
    s = spec["scenes"][0]
    target = dict(answer=s["checkpoint"],states=s["process"],say=s["beats"][0],text=spec["narration"][0])
    target[field][field] = 0 if field=="answer" else "错位"
    assert "process-mismatch" in {d["code"] for d in check_content(spec)}


@pytest.mark.parametrize("topic", ["解释图中水循环的箭头","溶质扩散速度与温度","肺泡气体交换计算题","10克食盐水蒸发结晶", "气孔开闭与温度关系", "分析图中凹岸与凸岸"])
def test_custom_problem(topic):
    assert make_draft(topic) is None


def test_combined_process_lesson():
    draft = make_draft("生成科学观察室视频课件")
    assert len(draft.narration) == len(draft.spec["scenes"]) == 6
    assert len(_checkpoints_from_spec(draft.spec, [])) == 3
    assert not check_content(draft.spec)

def test_second_process_lesson():
    import json
    draft = make_draft("生成科学观察室第二课视频课件")
    assert [s["process"]["topic"] for s in draft.spec["scenes"]] == ["alveoli"]*2+["cycle"]*2+["diffusion"]*2
    assert [q["answer"] for q in _checkpoints_from_spec(draft.spec, [])] == [1,2,0]
    assert not check_content(draft.spec)
    assert json.loads(draft.raw) == draft.spec
    assert make_draft("科学观察室").spec["scenes"][0]["process"]["topic"] == "pore"
