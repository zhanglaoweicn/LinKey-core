from __future__ import annotations

import json
import pytest
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.content_check import check_content
from deeptutor.agents.visualize.utils import validate_visualization
from deeptutor.visualizers.registry import VisualizerRegistry
from deeptutor.visualizers.store import VisualizerStore


def lesson(values, text="甲班是10，乙班是20，丙班是30。"):
    return {"title":"读图", "summary":"逐项读数", "narration":[{"id":"s1","text":text}],
            "scenes":[{"voice":"s1","heading":"比较人数","blocks":[
                {"type":"chart","chartType":"bar","labels":["甲班","乙班","丙班"],"values":values}]}]}


@pytest.mark.parametrize("values", [[10,None,30],[10,"",30],[10,30],[10,20,30,40],[10,"NaN",30],[10,False,30]])
def test_video_never_shifts(values):
    result = normalize_lesson_spec(lesson(values))
    assert any(d.code=="chart-data-mismatch" and d.severity=="error" for d in result.diagnostics)


def test_multiseries_and_blank_labels():
    spec=lesson([10,20,30])
    chart=spec["scenes"][0]["blocks"][0]
    chart["series"]=[{"values":[1,2,3]},{"values":[4,5]}]
    assert "chart-data-mismatch" in [d.code for d in normalize_lesson_spec(spec).diagnostics]
    chart.pop("series")
    chart["labels"][1]=" "
    assert "chart-data-mismatch" in [d.code for d in normalize_lesson_spec(spec).diagnostics]


@pytest.mark.parametrize("text,flag", [
    ("甲班是10，乙班是30，丙班是20。", True),
    ("乙班的数值为20.0。",False),("乙班为-20。",True),("如果乙班是30，会怎样？",False),
    ("乙班是30吗？",False),("乙班是30%。",False),("乙班是30，甲班是10。",True)])
def test_voice_matches_labels(text,flag):
    spec=normalize_lesson_spec(lesson([10,20,30],text)).spec
    assert spec
    issues=check_content(spec)
    assert any(d["code"]=="chart-voice-mismatch" for d in issues) == flag


@pytest.mark.parametrize("values,ok", [([10,None,30],True),([0,1,2],True),([10,30],False),
                                       ([None]*3,False),([1,"NaN",3],False),([1,True,3],False)])
def test_both_visual_paths(tmp_path,values,ok):
    payload=json.dumps({"type":"bar","data":{"labels":["甲","乙","丙"],
                        "datasets":[{"label":"人数","data":values}]}})
    registry=VisualizerRegistry(store=VisualizerStore(root=tmp_path/"viz",state_file=tmp_path/"settings.json"))
    assert registry.get("chartjs").validate_payload(payload)[0] is ok
    assert validate_visualization(payload,"chartjs")[0] is ok


def test_experiment_vs_repeated_template():
    from deeptutor.agents.video_lesson.content_check import check_visual_variety
    def scene(angle, decompose):
        return {"blocks":[{"type":"force","surface":{"type":"incline","angle":angle},
                           "forces":[{"dir":"down","mag":10}],"decompose":decompose}]}
    base=scene(25,False)
    assert check_visual_variety({"scenes":[base,scene(25,True),scene(50,True),base]}) == []
    assert check_visual_variety({"scenes":[base]*4})
    assert check_visual_variety({"scenes":[base,base,scene(50,True),scene(75,True)]})


@pytest.mark.parametrize("q,subject",[
    ("分子不变时，分母变大，分数怎样变化？","math"),
    ("一条绳子绕过定滑轮，怎样判断拉力方向？","physics"),
    ("实验室要配制稀盐酸，应如何计算浓度？","chemistry"),
    ("探究温度是否影响种子的生长，哪组是对照组？","biology"),
    ("根据两地降水量对比判断气候差异。","geography"),
    ("分析下面议论文的论据是否支持论点。","chinese"),
    ("选择正确形式：Tom (play/plays) chess.","english"),
    ("比较两则史料，指出记载差异。","history"),
    ("乱扔垃圾为什么有损公共秩序？","politics"),
    ("photograph","general"),("分享一次成功的经历","general"),
])
def test_unseen_subject_variants(q,subject):
    from deeptutor.services.teaching_policy import resolve_subject
    assert resolve_subject(q)==subject
    assert resolve_subject(q,subject_hint="physics")=="physics"
