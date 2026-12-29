from copy import deepcopy
import pytest
from deeptutor.agents.video_lesson.animation_library import normalize_animation
from deeptutor.agents.video_lesson.teaching_director import data,inspect,repair


def make(model):
    name,p={
        "linear":("trend",dict(labels=["0","1","2"],values=[1,3,5],unit="y")),
        "spring":("bars",dict(labels=["0","1","2"],values=[0,3,6],unit="N")),
        "lapse":("altitude",dict(heights=[0,500,1000],baseTemp=26,rate=.6)),
    }[model]
    actions=[dict(beat=i,target=i,shot=shot,write=write,mark=mark)
        for i,(shot,write,mark) in enumerate(zip(["wide","track","focus"],
            ["rule","substitute","solve"],["none","guide","circle"]))]
    return dict(component=name,params=p,actions=actions,director=model)


@pytest.mark.parametrize("model,expected",[("linear",5),("spring",6),("lapse",20)])
def test_shared_plan(model,expected):
    plan=normalize_animation(make(model),[{}]*3)
    assert plan["director"]==model and plan==normalize_animation(plan,[{}]*3)
    xs,a,b=data(model,plan["params"])
    assert a*xs[-1]+b==expected
    state=dict(plan["actions"][2],x=xs[-1],y=expected,result=expected,guide="true",solved="true")
    assert not inspect(plan,2,state,True,"观察读数")
    state["y"]=80
    assert "invalid_formula" in inspect(plan,2,state,True,"")


@pytest.mark.parametrize("field,bad",[("shot","eval"),("write",{}),("mark",[]),("shot",True)])
def test_allowlisted_only(field,bad):
    raw=make("linear")
    raw["actions"][0][field]=bad
    plan=normalize_animation(raw,[{}]*3)
    assert "director" not in plan
    assert field not in plan["actions"][0]


@pytest.mark.parametrize("model,values",[("linear",[1,2,4]),("spring",[1,2,3]),("spring",[0,0,0])])
def test_bad_relation_falls_back_to_original_chart(model,values):
    raw=make(model)
    raw["params"]["values"]=values
    plan=normalize_animation(raw,[{}]*3)
    assert plan["params"]["values"]==values and "director" not in plan


def test_repair_idempotent_and_preserves_input():
    raw=make("spring")
    plan=deepcopy(raw)
    for action in ["compare_prior","complete_step","sync_clock","other"]*2:
        repair(plan,1,action,raw)
    assert plan["comparePrior"] and plan["expandSteps"]==[1] and plan["syncClock"]==[1]
    assert plan["params"]==raw["params"] and plan["actions"]==raw["actions"]
    other=make("linear")
    repair(other,2,"compare_prior",raw)
    assert "comparePrior" not in other
