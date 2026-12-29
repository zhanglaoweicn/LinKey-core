from types import SimpleNamespace
import threading
import pytest
from deeptutor.agents.video_lesson import beats,mp4_export as mp
from deeptutor.services.subject_activities import activity

def test_spoken_terms_and_feedback():
    block=dict(type="chemEq",left=["2Mg","O₂"],right=["2MgO"])
    assert beats._subject_target(block,"氧化镁")=="right:0"
    assert beats._subject_target(block,"镁和氧气") is None
    assert beats._subject_target(block,"氧气")=="left:1"
    assert len(beats._single_block_beats(block,"镁。氧气。氧化镁。多一份。镁。"))==4
    spec={"scenes":[{"blocks":[block]}]}
    beats.add_balance_check(spec,"zh")
    check=spec["scenes"][0]["checkpoint"]
    assert check["options"][check["answer"]]=="4"
    check["question"]="保留"
    beats.add_balance_check(spec,"zh")
    assert check["question"]=="保留"
    assert "系数实验" in activity("","",[block])
    assert not activity("","",[dict(block,left=["<img>"])])

def test_audio_cutoff(tmp_path,monkeypatch):
    monkeypatch.setattr(mp.subprocess,"run",lambda *a,**kw:SimpleNamespace(stdout=bytes(60000)))
    with pytest.raises(mp.ExportError,match="截断"):
        mp._track(tmp_path,[{"voice":"v","duration":40}],{"v":SimpleNamespace(audio=b"abc",frames=31)},"ffmpeg",threading.Event())
