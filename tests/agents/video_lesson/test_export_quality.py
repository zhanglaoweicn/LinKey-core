import asyncio
import json
import threading
from copy import deepcopy

import pytest

from deeptutor.agents.video_lesson import export_quality as q
from deeptutor.agents.video_lesson.animation_library import normalize_animation
from deeptutor.agents.video_lesson.mp4_export import ExportError


def fixture():
    scene = dict(voice="s1", frames=120, heading="月球",
                 animation=dict(component="incline", links=["motion","board","forces"],
                     params=dict(g=1.6, mass=5, seconds=2, degrees=[0,30]),
                     actions=[dict(beat=k,target=1) for k in range(3)]),
                 beats=[dict(atFrames=0,say="末速度是多少？"),dict(atFrames=40,say="加速度为零点八米每二次方秒。"),
                        dict(atFrames=80,say="末速度为一点六米每秒。")])
    return {"scenes":[scene]}


def test_fixed_angle_and_bounds():
    s = fixture()["scenes"][0]
    assert normalize_animation(s["animation"], s["beats"])
    s["animation"]["actions"][1]["target"] = 2
    assert not normalize_animation(s["animation"], s["beats"])


def test_validate():
    s = fixture()["scenes"][0]
    p = s["animation"]["params"]
    assert q.expected(p,30,2) == pytest.approx(dict(a=.8, parallel=4, normal=6.92820323, v=1.6,distance=1.6))
    obs = dict(crowded=False,board="v = at",state=dict(q.expected(p,30,2),angle=30,t=2,
               target=1,subjectAnimation="incline"))
    assert q.check(s,1,obs,True)==["early_velocity"]
    obs["state"]["normal"]=-5
    assert "invalid_normal" in q.check(s,2,obs,True)
    obs["state"]["distance"]=99
    assert "invalid_distance" in q.check(s,2,obs,True)


@pytest.mark.parametrize("line,expected",[
    ("末速度为一点六米每秒。",[]),("末速度为十米每秒。",["speech_v"]),
    ("沿斜面分力为二十五牛。",["speech_parallel"]),("加速度是零点八米每二次方秒。",[]),
    ("两秒末速度会是十米每秒吗？",[]),("重力加速度为一点六米每二次方秒。",[])])
def test_claims(line,expected):
    assert q.spoken_claims(line, fixture()["scenes"][0]["animation"]["params"],30)==expected


def test_allowlist():
    spec = fixture()
    probes={10:(0,0,False),30:(0,1,False),50:(0,2,False)}
    def item(n,action):
        return dict(frame=n,action=action,scene="s1",evidence="test")
    bad = [item(10,"trial_clock"),item(30,"code"),item(51,"caption_fit"),dict(item(30,"caption_fit"),scene="s9")]
    assert q.propose(spec,probes,bad)==(spec,set(),bad)
    issues=[item(30,"early_velocity"),item(50,"substitution"),item(30,"caption_fit"),item(30,"force_key")]
    fixed, changed, _ = q.propose(spec,probes,issues)
    assert changed=={0}
    assert fixed["scenes"][0]["fitCaption"]
    assert fixed["scenes"][0]["animation"]["reviewedTrials"]==[2]
    assert fixed["scenes"][0]["animation"]["forceKey"]
    assert q.propose(fixed,probes,issues)[1]==set()
    assert spec == fixture()


@pytest.mark.parametrize("worse", [True,False,"teaching"])
def test_quality_selection(tmp_path,monkeypatch,worse):
    spec=fixture()
    monkeypatch.setattr(q,"read_source",lambda path:(deepcopy(spec),"",{}))
    async def render(source,folder,stop,audit):
        folder.mkdir()
        audit.configure(spec,[dict(start=0,duration=120)],folder)
        return folder/"lesson.mp4"
    monkeypatch.setattr(q.Audit,"inspect",lambda self:[])
    problem=dict(frame=10,scene="s1",action="caption_fit",severity="minor",evidence="遮挡")
    reports=iter([[problem],[dict(problem,severity="major")] if worse is True else []])
    scores=iter([4,2 if worse=="teaching" else 4])
    monkeypatch.setattr(q,"review",lambda *a,**kw:dict(model="test",findings=next(reports),teaching={"timing":{"score":next(scores)}}))
    chosen=asyncio.run(q.run(tmp_path,tmp_path/"work",threading.Event(),render))
    assert chosen.parent.name==("round-0" if worse else "round-1")
    info=json.loads((tmp_path/"work/quality.json").read_text(encoding="utf8"))
    assert info["status"]==("check" if worse else "repaired")


def test_cancel(tmp_path,monkeypatch):
    monkeypatch.setattr(q,"read_source",lambda path:(fixture(),"",{}))
    stop=threading.Event()
    stop.set()
    with pytest.raises(ExportError):
        asyncio.run(q.run(tmp_path,tmp_path/"work",stop,None))
