from copy import deepcopy
import pytest
from deeptutor.agents.video_lesson.flight import connect, snapshot, check_flight
from deeptutor.agents.video_lesson.animation_library import normalize_animation
from deeptutor.agents.video_lesson.film_review import DIMENSIONS, validate_teaching
from deeptutor.agents.video_lesson.export_quality import propose


def scene(times, experiment="A"):
    beats = [{"say":"同时下落"} for t in times]
    plan = normalize_animation(dict(intent="flight",params=dict(experiment=experiment,
        height=20, speed=10, mass=1, g=10, times=times),links=["energy","velocity","board"]),beats)
    return dict(voice="s1", heading="同时落地", beats=beats, animation=plan)


def test_continuity_interleaved_and_idempotent():
    scenes = [scene([0,1]),scene([0,0],"B"),scene([1,2])]
    connect(scenes)
    first,other,last = [s["animation"]["continuity"] for s in scenes]
    assert first["end"] == last["start"]
    assert last["previous"]==0 and last["history"]==[0,1]
    assert other["previous"] is None
    assert last["end"]==dict(t=2,x=20,y=20,vy=20,ke=250,pe=0)
    saved=deepcopy(scenes)
    connect(scenes)
    assert scenes==saved


@pytest.mark.parametrize("times", [[2,1],[0,2.1],[-1,0],[0,True],[0,float("nan")]])
def test_invalid_time(times):
    assert scene(times)["animation"] is None


def test_reject_conflicts():
    with pytest.raises(ValueError):
        connect([scene([0,1]),scene([0,2])])
    second=scene([1,2])
    second["animation"]["params"]["mass"]=2
    with pytest.raises(ValueError):
        connect([scene([0,1]),second])


def test_flight_checks_and_fixes():
    scenes=[scene([0,1]),scene([1,2])]
    connect(scenes)
    plan=scenes[1]["animation"]
    state=dict(snapshot(plan["params"],2),freeY=20)
    issues=check_flight(plan,1,state,True,"同时落地")
    assert set(issues)=={"equal_height","trace_history","reduce_load"}
    findings=[dict(frame=5,scene="s1",action=a,evidence="test") for a in issues+["defer_answer"]]
    result,changed,_=propose(dict(scenes=scenes),{5:(1,1,True)},findings)
    assert changed=={1} and result["scenes"][1]["heading"]=="两球何时落地？"
    fixed=result["scenes"][1]["animation"]
    assert fixed["params"]==plan["params"] and fixed["continuity"]==plan["continuity"]
    assert fixed["equalHeight"] and fixed["traceHistory"] and fixed["guided"]
    state.update(guide="true",memory="true",focus="true")
    assert not check_flight(plan,1,state,True,"同时落地")
    state.update(freeY=12,ke=0)
    assert {"energy_mismatch","fall_mismatch"} <= set(check_flight(plan,1,state,True,""))


@pytest.mark.parametrize("bad",[dict(score=6),dict(score=True),dict(frame=19),dict(reason="")])
def test_teaching_evidence(bad):
    rubric={key:dict(score=4,frame=18,reason="观察点") for key in DIMENSIONS}
    assert validate_teaching(rubric,{18:"s1"})==rubric
    rubric["timing"].update(bad)
    with pytest.raises(ValueError):
        validate_teaching(rubric,{18:"s1"})


def test_force_and_sync_patch_is_local():
    s=scene([1,2])
    s["beats"][1]["say"]="在空中只受重力"
    connect([s])
    findings=[dict(frame=20,scene="s1",action=a,evidence="test") for a in ("sync_clock","force_key")]
    fixed,changed,_=propose(dict(scenes=[s]),{20:(0,1,False)},findings)
    plan=fixed["scenes"][0]["animation"]
    assert plan["forceKey"] and plan["syncClock"]==[1]
    assert changed=={0}
    assert not propose(fixed,{20:(0,1,False)},findings)[1]
    assert plan["params"]==s["animation"]["params"]


def test_clock_for_explicit_time_claims_only():
    s=scene([0,1])
    connect([s])
    plan=s["animation"]
    state=dict(snapshot(plan["params"],.79),freeY=.5*10*.79**2)
    assert "sync_clock" in check_flight(plan,1,state,False,"到一秒，水平位移十米。")
    assert "sync_clock" not in check_flight(plan,1,state,False,"到一秒会怎样？")
    assert "sync_clock" not in check_flight(plan,1,state,False,"观察轨迹。")
