import pytest
from types import SimpleNamespace
from deeptutor.agents.video_lesson.teaching_quality import answer_conflicts, review_notes
from deeptutor.agents.video_lesson.content_check import check_content
from deeptutor.agents.video_lesson.delivery import delivery_report
from deeptutor.agents.video_lesson.repair import summary
from deeptutor.services.voice.speech_text import teaching_direction


def sample(formula, voice):
    return dict(scenes=[dict(voice="a",heading="结论",blocks=[dict(type="formula",latex=formula)])],
                narration=[dict(id="a",text=voice)])


@pytest.mark.parametrize("shown,spoken,conflict",[
    ("x=6","所以，x等于7。",True), ("x=6","答案为 x=6。",False),
    ("x=1/2","x=0.5",False),("x=1/2","x=1/3",True),("x=1/0","x=3",False),
    ("x=-3","x=3",True),("x=2","x=3吗？",False),("x=3","y=4",False),
    ("x=2","x=3+1",False),("x=123","x=1,23",False),("x=3","x=2 或 x=3",False)
])
def test_conflict(shown,spoken,conflict):
    spec=sample(shown,spoken)
    assert bool(list(answer_conflicts(spec)))==conflict
    assert any(d["code"]=="answer-voice-conflict" for d in check_content(spec))==conflict
    spec["scenes"][0]["heading"]="易错示例"
    assert not list(answer_conflicts(spec))


def test_advisory_notes():
    text="先观察图中的两个三角形，再说明对应的边和角分别有什么关系，最后解释每一步理由。"
    scenes=[dict(voice=v,blocks=[dict(type="text",text=text)]) for v in "abc"]
    scenes[-1]["checkpoint"]={"question":"下一步？"}
    spec=dict(scenes=scenes,narration=[dict(id=v,text=text) for v in "abc"])
    clips={v:SimpleNamespace(frames=30,captions=[(0,text)],audio=b"test") for v in "abc"}
    clips["b"].captions=[(30,text)]
    report=delivery_report(spec,clips,[dict(code="audio-qc",path="scene 2:b"),dict(code="base-schematic",path="scenes[1].blocks[0]")])
    notes=report["teaching_notes"]
    # A one-second clip with a full sentence must also trigger caption pacing.
    for scene, expected in (("1", 1), ("2", 5)):
        assert sum("字幕过长或切换过快" in n for n in notes[scene]) == 1
        assert len([n for n in notes[scene] if "字幕过长或切换过快" not in n]) == expected
    # Checkpoints skip static-board advice, but their subtitles still need QC.
    assert notes["3"] == ["字幕过长或切换过快，请拆句并检查底部遮挡"]
    clips["c"].frames = 180
    assert "3" not in delivery_report(spec, clips, [])["teaching_notes"]
    assert len(summary(spec,report)["scenes"][1]["issues"])>=5


def test_grade_and_voice():
    spec=sample("x=1","使用导数分析。")
    spec["gradeBand"]="primary_low"
    assert review_notes(spec,{},[])
    spec["gradeBand"]="senior_high"
    assert not review_notes(spec,{},[])
    assert "数学" in teaching_direction("根号四等于二")
    assert "观察对象" in teaching_direction("先看图中的力臂")
    assert teaching_direction("为什么等于二？")==teaching_direction("为什么？") != ""
