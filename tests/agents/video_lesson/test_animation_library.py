"""Regression cases for data-only subject animations and beat compilation."""
from deeptutor.agents.video_lesson.animation_library import LIBRARY, normalize_animation, animation_prompt
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.content_check import check_visual_storyboard, check_visual_variety


def test_catalog_is_executable_and_prompt_exposes_all_components():
    for intent, (name, params, _) in LIBRARY.items():
        beats = [{} for _ in range(4)]
        plan = normalize_animation(dict(intent=intent, params=params), beats)
        assert plan["component"] == name
        assert name in animation_prompt()
        assert normalize_animation(plan, beats) == plan


def test_bad_parameters_and_untrusted_actions_fall_back():
    for item in [
        dict(intent="compare",params=dict(labels=["甲","乙"],values=[0,-1],unit="米")),
        dict(intent="change",params=dict(labels=["甲","乙"],values=[1,float("nan")],unit="米")),
        dict(intent="elevation",params=dict(baseTemp=20,rate=0.6,heights=[0,800,400])),
        dict(component="rain",params=dict(windFrom="north")),
        dict(component="script",params={}),
        dict(component="latitude",params=dict(degrees=[True,25])),
        dict(component="latitude",params=dict(degrees=[30,91])),
        dict(component="latitude",params=dict(degrees=[30,40]),actions=[{}]*4),
        dict(component="trend",intent="compare",params=LIBRARY["compare"][1]),
        dict(component=[],params={}),
    ]:
        assert normalize_animation(item,[{}]*4) is None
    assert normalize_animation(dict(component="rain",params={"windFrom":"east"}),
                               [{"say":"西坡迎风"}]*4) is None


def test_return_to_first_station_without_advancing_the_story():
    item = dict(intent="compare",params=LIBRARY["compare"][1],
                actions=[dict(beat=i,target=v) for i,v in enumerate([0,1,0])])
    plan = normalize_animation(item,[{}]*3)
    assert plan["actions"][-1] == dict(beat=2,target=0)
    item["actions"][0]["target"] = 1
    assert normalize_animation(item,[{}]*3) is None


def test_real_normalizer_and_visual_quality_checks():
    s = dict(title="新课",narration=[],scenes=[])
    for i,intent in enumerate(["elevation","orographic","compare","causality"]):
        voice = f"s{i}"
        lines=["先看起点。","再看变化。","比较差异。","得出结论。"]
        s["narration"].append(dict(id=voice,text="".join(lines)))
        s["scenes"].append(dict(voice=voice,heading="读图",blocks=[dict(type="text",text="示意图")],
             beats=[dict(say=line,reveal=[] if j else [0],focus=0) for j,line in enumerate(lines)],
             animation=dict(intent=intent,params=LIBRARY[intent][1])))
    result = normalize_lesson_spec(s)
    assert all("animation" in x for x in result.spec["scenes"])
    assert not check_visual_storyboard(result.spec,"地理气候")
    assert not check_visual_variety(result.spec)
    s["scenes"][0]["animation"]["params"] = {}
    fallback = normalize_lesson_spec(s)
    assert any(d.code=="animation-fallback" for d in fallback.diagnostics)
    assert "animation" not in fallback.spec["scenes"][0]
    assert fallback.spec["scenes"][0]["blocks"]
