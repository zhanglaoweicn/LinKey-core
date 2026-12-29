import json
import math
import pytest
from deeptutor.services.geometry_relations import check_relations
from deeptutor.services.teaching_repair import repair_geometry
from deeptutor.visualizers.diagrams import validate_geometry_payload

def fix(coords,q):
    data={"kind":"geometry","points":[dict(id=k,at=v) for k,v in coords.items()]}
    return repair_geometry(json.dumps(data),q,"",validate_geometry_payload)

def test_bisect():
    coords=dict(A=[0,0],B=[8,0],C=[0,6],D=[4,3])
    q="AD 平分 ∠BAC，D 在边 BC 上。"
    with pytest.raises(ValueError):
        check_relations(coords,q)
    assert fix(coords,"AD平分∠BAC。") is None
    assert fix(coords,"证明AD平分∠BAC，D在边BC上。") is None
    p=fix(coords,q)["points"][-1]["at"]
    assert p==pytest.approx([24/7,24/7])
    check_relations(dict(coords,D=p),"AD平分∠BAC。BD:DC=4:3。")
    with pytest.raises(ValueError):
        check_relations(dict(coords,D=p),"BD:DC=3:4。")
    with pytest.raises(ValueError):
        check_relations(dict(coords,D=[-1,-1]),"AD平分∠BAC。")

def test_meet():
    coords=dict(A=[0,0],B=[4,4],C=[0,4],D=[4,0],P=[2,1])
    assert fix(coords,"线段AB与CD交于P。")["points"][-1]["at"]==[2,2]
    assert fix(dict(coords,D=[4,8]),"直线AB与CD交于P。") is None
    assert fix(dict(coords,D=[1,3]),"线段AB与CD交于P。") is None
    assert fix(coords,"若直线AB与CD交于P。") is None

def test_orientation():
    coords=dict(A=[0,0],B=[1,0],C=[1,2],D=[0,2])
    check_relations(coords,"AB∥CD，AB垂直于BC。")
    for text in ["AB⊥CD","AB平行于BC","AB∥BA"]:
        with pytest.raises(ValueError):
            check_relations(coords,text)
    check_relations(coords,"证明AB⊥CD。AB平行于BC吗？")
