from types import SimpleNamespace

import pytest

from deeptutor.agents.video_lesson.beats import _subject_target, stamp_beats


@pytest.mark.parametrize("block,text,target", [
    ({"type":"tree","branches":[{"label":"人物","children":[{"label":"鲁智深"},{"label":"林冲"}]}]}, "先说林冲。再看人物关系。", "node:2"),
    ({"type":"particle","bonds":[{"order":2}]}, "观察双键。再比较。", "order:2"),
    ({"type":"chinaMap","routes":[{"label":"长江干流"}]}, "跟随长江干流。观察流向。", "route:0"),
    ({"type":"timeline","events":[{"year":1911,"label":"辛亥革命"},{"year":1919,"label":"五四运动"}]}, "回看五四运动。再说辛亥革命。", "event:1919"),
    ({"type":"labeled","parts":[{"label":"细胞膜"},{"label":"细胞核"}]}, "先看细胞核。观察形状。", "part:1"),
])
def test_teacher_cue(block, text, target):
    scene = {"voice":"a","blocks":[block]}
    spec = {"scenes":[scene],"narration":[{"id":"a","text":text}]}
    marks = [{"at":i*8,"end":i*8+7,"text":c} for i,c in enumerate(text)]
    clip = SimpleNamespace(audio=b"test",frames=180,marks=marks,captions=[(0,text)])
    stamp_beats(spec, {"a":clip})
    assert block["spotSpans"][0][2] == target
    assert "".join(b["say"] for b in scene["beats"]) == text


def test_no_guess():
    assert not _subject_target({"type":"timeline","events":[{"year":1,"label":"甲事件"},{"year":1,"label":"乙事件"}]}, "甲事件")
    assert not _subject_target({"type":"tree","branches":[{"label":"林冲"},{"label":"林冲"}]}, "林冲")
    assert not _subject_target({"type":"particle","bonds":[{"order":2,"dashed":True}]}, "双键")
