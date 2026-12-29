from deeptutor.agents.video_lesson.animation_library import normalize_animation
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec


def test_projected_shadow_and_shared_cues():
    cfg=dict(component="shadow",params=dict(height=10,degrees=[30,50]),links=["latitude"],
             actions=[dict(beat=i,target=v) for i,v in enumerate([0,0,1])])
    lines=["先看甲地。","你猜谁更长？","公布乙地。"]
    beats=[dict(say=text,reveal=[0] if not i else [],focus=0) for i,text in enumerate(lines)]
    spec=normalize_lesson_spec(dict(title="测试",narration=[dict(id="s",text="".join(lines))],
        scenes=[dict(voice="s",blocks=[dict(type="text",text="影子")],beats=beats,animation=cfg)]))
    plan=spec.spec["scenes"][0]["animation"]
    assert plan["links"]==["latitude"]
    assert [a["target"] for a in plan["actions"]]==[0,0,1]
    assert normalize_animation(plan,beats)==plan


def test_projection_bounds_and_invalid_links():
    cfg=dict(intent="projection",params=dict(height=8,degrees=[0,80]))
    assert normalize_animation(cfg,[{},{}])["component"]=="shadow"
    for bad in (dict(height=0,degrees=[0,20]),dict(height=True,degrees=[5,20]),
                dict(height=10,degrees=[40,90]),dict(height=1,degrees=[-1,10])):
        assert normalize_animation(dict(cfg,params=bad),[{},{}]) is None
    for links in (["rain"], ["bars","latitude"], "latitude", [{}]):
        assert normalize_animation(dict(cfg,links=links),[{},{}]) is None


def test_shared_numeric_sources():
    cases=[("shadow",dict(height=3,degrees=[10,20]),"bars"),
           ("altitude",dict(heights=[0,900],baseTemp=24,rate=.6),"trend"),
           ("trend",dict(labels=["春","夏"],values=[7,12],unit="℃"),"bars"),
           ("bars",dict(labels=["甲","乙"],values=[9,12],unit="米"),"trend")]
    for name,p,link in cases:
        out=normalize_animation(dict(component=name,params=p,links=[link]),[{},{}])
        assert out["links"]==[link] and out["params"]==p
    assert normalize_animation(dict(component="trend",params=dict(labels=["甲","乙"],
        values=[-1,12],unit="℃"),links=["bars"]),[{},{}]) is None
