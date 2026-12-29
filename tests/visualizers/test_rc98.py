import json
import asyncio
from types import SimpleNamespace
from deeptutor.services.teaching_repair import repair_geometry, evidence_warning, median_answer
from deeptutor.visualizers.diagrams import validate_geometry_payload
from deeptutor.capabilities.solve.capability import DeepSolveCapability
from deeptutor.core.context import UnifiedContext

q="直角三角形ABC中，∠A=90°，AB=12，AC=5。D是斜边BC的中点。求AD。"

def repair(question=q,extra="",changes=None):
    coords=dict(A=[0,0],B=[12,0],C=[0,5],D=[12,5],E=[12,5])
    coords.update(changes or {})
    raw=json.dumps(dict(kind="geometry",points=[dict(id=k,at=v) for k,v in coords.items()],
                  segments=[dict(zip(["from","to"],edge)) for edge in ["AB","AC","BC","AD"]]))
    return repair_geometry(raw,question,extra,validate_geometry_payload)

def test_midpoint_constraints():
    data=repair(extra="AD=BC/2=6.5。")
    assert data["points"][3]["at"]==[6,2.5]
    assert repair(extra="答案：13。") is None
    assert repair(extra="AD=BC/2=8。") is None
    assert repair(changes={"C":[3,4]}) is None
    assert repair(changes={"E":[6,2.5]}) is None
    for ambiguous in ["证明D是BC中点。","若D是BC中点。","D是BC中点吗？","D是BC中点。D是AB中点。",""]:
        assert repair(ambiguous) is None

def test_quotes():
    for passage,quote,wrong in [("The library is closed on Monday.","closed on Monday","returned the book"),
                              ("她向旁边挪了半步，伞也跟着偏了过去。","她向旁边挪了半步","她不怕雨淋")]:
        source=f"【材料】{passage}【/材料】"
        assert not evidence_warning(source,f"原文说“{quote}”。")
        assert evidence_warning(source,f"原文说“{wrong}”。")
        assert not evidence_warning(passage,f"原文说“{wrong}”。")

def test_local_result():
    events=[]
    async def emit(e):
        events.append(e.content)
    context=UnifiedContext(session_id="rc98",user_message=q,active_capability="deep_solve")
    asyncio.run(DeepSolveCapability().run(context,SimpleNamespace(emit=emit)))
    assert len(events)>=2 and "6.5" in "".join(events)
    assert not median_answer(q+"只给提示")
    assert not median_answer(q.replace("12","10"))
