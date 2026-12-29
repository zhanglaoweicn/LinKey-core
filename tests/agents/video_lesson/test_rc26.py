from types import SimpleNamespace
import pytest
from deeptutor.agents.video_lesson.delivery import block_snapshot, restore_cues, delivery_report
from deeptutor.agents.video_lesson.beats import stamp_beats
from deeptutor.agents.video_lesson.timeline import LEAD_FRAMES
from deeptutor.agents.video_lesson.illustrate import _text_for
from deeptutor.capabilities.solve.subject_playbooks import diagnose_attempt


def test_labels_follow_spoken_order():
    text="比较细胞膜和细胞核。"
    block={"type":"labeled","parts":[{"label":"细胞核"},{"label":"细胞膜"}]}
    scene={"voice":"a","blocks":[block]}
    spec={"scenes":[scene],"narration":[{"id":"a","text":text}]}
    marks=[{"at":i*8,"end":i*8+7,"text":c} for i,c in enumerate(text)]
    clip=SimpleNamespace(audio=b"test",frames=100,marks=marks,captions=[(0,text)])
    stamp_beats(spec,{"a":clip})
    assert block["partFrames"] == [LEAD_FRAMES+48, LEAD_FRAMES+16]
    assert "".join(b["say"] for b in scene["beats"])==text
    assert delivery_report(spec,{"a":clip},[])["passed"]==5
    clip.captions=[(0,"错误")]
    assert "captions" in delivery_report(spec,{"a":clip},[])["scenes"][0]["review"]


def test_missing_picture_remaps_cues_and_clears_bad_focus():
    scene={"blocks":[{"type":"illustration"},{"type":"text","text":"保留"}],
           "beats":[{"reveal":[0,1],"focus":0,"focusElement":"part:1"},{"focus":1}]}
    spec={"scenes":[scene]}
    before=block_snapshot(spec)
    scene["blocks"].pop(0)
    restore_cues(spec,before)
    assert scene["beats"]==[{"reveal":[0]},{"focus":0,"reveal":[]}]


def test_no_empty_card():
    scene={"blocks":[{"type":"illustration"}],"voice":"one"}
    spec={"scenes":[scene],"narration":[{"id":"one","text":"先看这道题。我们再来算。"}]}
    before=block_snapshot(spec)
    scene["blocks"].clear()
    notes=restore_cues(spec,before)
    assert scene["blocks"]==[{"type":"text","text":"先看这道题。"}]
    report=delivery_report(spec,{},notes)
    assert report["review_scenes"]==[1]
    assert "image" in report["scenes"][0]["review"]


@pytest.mark.parametrize("prompt,rule",[("植物细胞","薄膜"),("河流地貌","比例尺"),("试管","玻璃壁")])
def test_studio(prompt,rule):
    assert rule in _text_for({"type":"illustration","prompt":prompt},"zh")


def test_attempt():
    p=SimpleNamespace(subject="math",grade_band="junior")
    assert not diagnose_attempt("解方程 2x+3=9",p)
    assert "核对一致" in diagnose_attempt("解方程 2x+3=9，我的答案是x=3。",p)
    assert "不一致" in diagnose_attempt("解方程 2x+3=9，我算出x=4。",p)
    assert "核对不一致" not in diagnose_attempt("我觉得x=4。",p)
