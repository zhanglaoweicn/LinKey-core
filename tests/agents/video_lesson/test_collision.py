import pytest
from deeptutor.agents.video_lesson.animation_library import normalize_animation
from deeptutor.agents.video_lesson.collision import snapshot,check_cart
from deeptutor.agents.video_lesson.flight import connect
from deeptutor.agents.video_lesson.export_quality import propose

def scene(times=(0,1,1)):
    actions=[dict(beat=i,target=i,shot=shot,write=write) for i,(shot,write) in enumerate(
        [('follow','setup'),('impact','law'),('pair','law')])]
    beats=[dict(say=line) for line in ['开始跟拍','碰撞瞬间','外力冲量为零']]
    p=dict(experiment="C",m1=2,m2=1,speed=3,times=list(times))
    return dict(voice="s",beats=beats,animation=normalize_animation(dict(
        intent="momentum",params=p,actions=actions,links=["board","motion","momentum"]),beats))


def test_impact_conservation_continuity():
    s=scene()
    next_scene=scene((1,1,2))
    connect([s,next_scene])
    plan=s['animation']
    p=plan['params']
    assert snapshot(p,1)==dict(t=1,x1=3,x2=3,v1=2,v2=2)
    assert snapshot(p,2)['x1']==5
    for i in range(201):
        state=snapshot(p,i/100)
        assert state['x1']<=state['x2']
        assert 2*state['v1']+state['v2']==pytest.approx(6)
    assert next_scene['animation']['continuity']['start']==plan['continuity']['end']
    assert next_scene['animation']['continuity']['shot']=='pair'
    with pytest.raises(ValueError):
        connect([s,scene()])


@pytest.mark.parametrize('bad',[[0,1,3],[1,0,2],[True,1,1],[-1,0,1]])
def test_clock_rejected(bad):
    assert scene(bad)['animation'] is None


def test_untrusted_actions():
    s=scene()
    p=s['animation']
    assert normalize_animation(p,s['beats'])==p
    for key in ['shot','write']:
        old=p['actions'][0][key]
        p['actions'][0][key]='eval()'
        assert normalize_animation(p,s['beats']) is None
        p['actions'][0][key]=old


def test_repair_uses_evidence_without_mutating_mass():
    s=scene()
    connect([s])
    plan=s["animation"]
    state=dict(snapshot(plan["params"],0),shot="follow",write="setup",margin=30)
    assert check_cart(plan,0,state,True,"开始跟拍")==["lead_in"]
    raw=[dict(frame=20,scene="s",action="lead_in",evidence="no approach"),
         dict(frame=40,scene="s",action="sync_clock",evidence="timing"),
         dict(frame=60,scene="s",action="show_zero",evidence="derivation")]
    probes={20:(0,0,True),40:(0,1,False),60:(0,2,True)}
    updated,changed,_=propose(dict(scenes=[s]),probes,raw)
    a=updated["scenes"][0]["animation"]
    assert a["params"]==plan["params"] and a["cueTimes"]==[.65,1,1]
    assert changed=={0} and a["detail"] and a["syncClock"]==[1]
    assert propose(updated,probes,raw)[1]==set()
    state.update(v1=999,margin=-10)
    assert {"momentum_mismatch","frame_pair"}<=set(check_cart(plan,0,state,True,""))


def test_moving_reference_and_board_cues():
    s=scene((1,1,2))
    connect([s])
    plan=s['animation']
    state=dict(snapshot(plan['params'],2),shot='pair',write='law',margin=50)
    assert 'track_reference' in check_cart(plan,2,state,True,"到二秒")
    state['reference']='true'
    assert not check_cart(plan,2,state,True,"到二秒")
    state.update(snapshot(plan["params"],1.75))
    assert "sync_clock" in check_cart(plan,2,state,False,"运动到二秒时")
    updated,changed,_=propose(dict(scenes=[s]),{10:(0,2,True)},[
        dict(scene='s',frame=10,evidence='tracked',action='track_reference')])
    assert changed=={0} and updated['scenes'][0]['animation']['reference']


def test_rubric_retry(tmp_path,monkeypatch):
    from deeptutor.agents.video_lesson import film_review as f
    import json
    scene_data=scene()
    scene_data["frames"]=150
    for i,b in enumerate(scene_data["beats"]):
        b["atFrames"]=i*50
    spec=tmp_path/"spec.json"
    spec.write_text(json.dumps(dict(scenes=[scene_data])),encoding="utf8")
    monkeypatch.setattr(f.subprocess,"check_output",lambda *a,**kw:b"15/1")
    monkeypatch.setattr(f,"fingerprint",lambda *args:{})
    monkeypatch.setattr(f,"frames",lambda *args:{})
    scores={k:dict(score=4,frame=12,reason="evidence") for k in f.DIMENSIONS}
    responses=iter([{},scores])
    monkeypatch.setattr(f,"ark",lambda content:("test",dict(findings=[],teaching=next(responses))))
    report=f.review(tmp_path/"film",spec,tmp_path,export=True)
    assert report["attempts"]==2 and report["teaching"]==scores


def test_color_legend_only_affects_matching_preimpact_shots():
    scenes=[scene((0,0,0)),scene(),scene((1,1,2)),scene()]
    scenes[-1]["animation"]["params"]["experiment"]="different"
    connect(scenes)
    issue=dict(frame=12,action="manual",scene="s",evidence="图例文字颜色不匹配")
    result,changed,_=propose(dict(scenes=scenes),{12:(0,0,True)},[issue])
    assert changed=={0,1}
    assert [s["animation"].get("colorKey",False) for s in result["scenes"]]==[True,True,False,False]
    assert "colorKey" not in scenes[0]["animation"]
