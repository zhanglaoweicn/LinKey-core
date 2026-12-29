"""Linked rigid geometry / force / motion / derivation contracts."""
from deeptutor.agents.video_lesson.animation_library import normalize_animation
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec


def case():
    return dict(intent="mechanics",component="incline",links=["forces","motion","board"],
                params=dict(mass=2,g=10,degrees=[30,60],seconds=1),
                actions=[dict(beat=i,target=v) for i,v in enumerate([0,0,1])])


def test_mechanics_keeps_one_shared_timeline():
    cfg=case()
    lines=["谁更快？","先看三十度。","再看六十度。"]
    beats=[dict(say=line,reveal=[] if i else [0],focus=0) for i,line in enumerate(lines)]
    result=normalize_lesson_spec(dict(title="斜面",narration=[dict(id="s",text="".join(lines))],
        scenes=[dict(voice="s",heading="测试",beats=beats,blocks=[dict(type="text",text="斜面")],animation=cfg)]))
    out=result.spec["scenes"][0]["animation"]
    assert out["links"]==cfg["links"] and out["actions"]==cfg["actions"]
    assert normalize_animation(out,beats)==out


def test_reject_invalid_physical_domains():
    for field,value in (("mass",0),("mass",True),("g",float("nan")),("seconds",-1),
                        ("seconds",float("inf")),("degrees",[-10,60]),("degrees",[0,90])):
        cfg=case()
        cfg["params"][field]=value
        assert normalize_animation(cfg,[{}]*3) is None


def test_forbid_duplicate_or_unrelated_links():
    for links in (["forces","forces"],["motion","rain"],["board",{}],["forces","motion","board","bars"]):
        cfg=case()
        cfg["links"]=links
        assert normalize_animation(cfg,[{}]*3) is None
