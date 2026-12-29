import json
from deeptutor.visualizers.diagrams import validate_geometry_payload
from deeptutor.services.quick_median import median_lesson
from deeptutor.services.figure_math import align_geometry


def example():
    return {"kind":"geometry","caption":"以 AB、AC 为邻边补成矩形 ABEC。",
            "points":[{"id":k,"at":xy} for k,xy in zip("ABCDE",[[0,0],[6,0],[0,8],[3,4],[6,8]])],
            "segments":[{"from":a,"to":b} for a,b in ("BA","BC","CA","AD","AE","DE")]}


def check(data):
    return validate_geometry_payload(json.dumps(data))


def test_rectangle_repair_is_idempotent():
    ok, result, _ = check(example())
    assert ok
    assert [(e["from"],e["to"]) for e in result["segments"] if e.get("style")=="aux"]==[("B","E"),("E","C")]
    assert check(result)[1]==result


def test_refuse_inconsistent_geometry():
    for point in [[6,9],[0,0],[3,4]]:
        d=example()
        d["points"][-1]["at"]=point
        assert not check(d)[0]
    d=example()
    d["points"].pop()
    assert not check(d)[0]
    d=example()
    d["rectangles"]=[list("ABCE")]
    assert not check(d)[0]
    d=example()
    d["caption"]="构造正方形 ABEC"
    assert not check(d)[0]


def test_no_guessing_or_cross_scene_changes():
    d=example()
    for text in ("能否补成矩形ABEC？","不要画出矩形ABEC","证明 ABEC 是矩形"):
        d["caption"]=text
        assert len(check(d)[1]["segments"])==6
    d["rectangles"]=[list("ABEC")]
    assert len(check(d)[1]["segments"])==8
    block=dict(type="geometry",points=[dict(id=p["id"],x=p["at"][0],y=p["at"][1]) for p in d["points"]],segments=d["segments"])
    assert align_geometry([{"heading":"补成矩形 ABEC","blocks":[block]}])[0][1]=="info"
    assert len(block["segments"])==8


def test_local_median():
    page, board, _=median_lesson("直角三角形ABC中，∠A=90°，AB=6，AC=8。D为斜边BC的中点。求AD。")
    assert 'id="rectangle"' in page and 'AD = 5' in board


def test_midpoint_and_right_marker():
    d=example()
    d["checks"]=[{"kind":"midpoint","point":"D","edge":["B","C"]}]
    d["angles"]=[{"vertex":"A","from":"B","to":"C","right":True}]
    assert check(d)[0]
    d["points"][3]["at"]=[2,4]
    assert not check(d)[0]
    d["checks"]=[]
    d["angles"][0]["to"]="D"
    assert not check(d)[0]
