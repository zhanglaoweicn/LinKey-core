import asyncio
import json
import pytest
from deeptutor.core.context import UnifiedContext
from deeptutor.services.teaching_checks import choice_warning,check_diagram
from deeptutor.visualizers.tool import SubmitVisualizationTool
from deeptutor.visualizers.diagrams import validate_geometry_payload

points=dict(A=[0,0],B=[12,0],C=[0,5],D=[6,2.5],E=[12,5])

def payload(d,caption=""):
    return json.dumps(dict(kind="geometry",caption=caption,points=[dict(id=k,at=v) for k,v in dict(points,D=d).items()],
                      segments=[{"from":a,"to":b} for a,b in ["AB","BC","AC","AD"]]))

def test_rc97_median():
    for d in [[12,5],[4,2]]:
        assert not validate_geometry_payload(payload(d,"因为D是BC中点，所以AD=6.5。"))[0]
    assert validate_geometry_payload(payload([6,2.5],"D为斜边BC的中点，AB=12，AD=13/2。"))[0]
    assert not validate_geometry_payload(payload([6,2.5],"AB=12，AD=13。"))[0]
    check_diagram(points,"若E是BC中点，是否成立？")
    check_diagram({k:[i*20 for i in xy] for k,xy in points.items()},"AB=12，AC=5，AD=6.5。")

def test_rc97_tool_reads_question():
    c=UnifiedContext(session_id="s1",user_message="D为斜边BC的中点。求AD。")
    result=asyncio.run(SubmitVisualizationTool().execute(_visualize_context=c,visualizer="geometry",payload=payload([4,2])))
    assert result.success and result.metadata["midpoint_repaired"]
    wrong=asyncio.run(SubmitVisualizationTool().execute(_visualize_context=c,visualizer="geometry",payload=payload([4,2],"D是AC中点。")))
    assert not wrong.success

def test_rc97_options():
    assert choice_warning("","为何给妹妹看照片并选C？因此支持**B**：“He planned.” 原文中A、C与行为冲突。")
    for s in ["答案是B。误选C。","第一题答案为A。第二题答案为B。","答案是A。迁移问题：答案是B吗？","正确选项是B。不能选A。"]:
        assert not choice_warning("",s)
    assert not choice_warning("多选题","答案是A。应选B。")

def test_rc97_ratio_and_multi_item():
    assert not validate_geometry_payload(payload([3,2],"AD=BC/2=6.5。"))[0]
    assert not validate_geometry_payload(payload([3,2],"D是BC中点，求AD？"))[0]
    assert not choice_warning("","答案是A。选B不正确。")
    assert choice_warning("","1. 选A。最终答案：C。")
