from deeptutor.services.subject_activities import activity
from deeptutor.services.physics_labs import render, TOPICS


def test_area_requires_both_topic_and_geometry():
    assert activity("平行四边形", "面积", [{"type":"geometry"}])
    assert not activity("平行四边形", "面积", [{"type":"flow"}])
    assert "梯形面积推导" in activity("梯形面积", "", [{"type":"geometry"}])
    assert not activity("梯形周长", "", [{"type":"geometry"}])
    assert "扇形重排" in activity("圆的面积", "", [{"type":"geometry"}])
    assert not activity("椭圆面积", "", [{"type":"geometry"}])
    assert not activity("半圆面积", "", [{"type":"geometry"}])
    assert not activity("扇形面积", "", [{"type":"geometry"}])


def test_only_water_synthesis():
    block = {"type":"chemEq", "left":["O₂", "2 H₂"], "right":["2H2O"]}
    assert "配平与原子守恒" in activity("", "", [block])
    assert not activity("", "", [dict(block, right=["H2O2"])])
    assert not activity("", "", [dict(block, left=block["right"], right=block["left"])])


def test_challenges_available_in_both_players():
    for topic in TOPICS:
        for board in [True, False]:
            page = render(topic, board=board)
            assert "__TASK__" not in page
            assert "先预测" in page and "返回原实验" in page


def test_specific_activities():
    for shape in ("三角形", "梯形"):
        assert shape + "面积推导" in activity("", shape + "面积", [{"type":"geometry"}])
    assert not activity("", "三角形和梯形面积", [{"type":"geometry"}])
    assert "const ammonia=true" in activity("", "", [
        {"type":"chemEq", "left":["3H₂","N₂"], "right":["2NH₃"]}])
    cell = {"type":"labeled", "parts":[{"label":"细胞核"},{"label":"线粒体"}]}
    assert activity("", "动物细胞", [cell])
    assert not activity("", "植物细胞", [cell])


def test_prediction_is_scored_once_and_does_not_replace_authored_questions():
    from deeptutor.agents.video_lesson.capability import _checkpoints_from_spec
    from deeptutor.services.physics_labs import predictions
    scene = {"heading":"杠杆平衡","blocks":[{"type":"flow"}]}
    spec = {"scenes":[dict(scene, checkpoint={"question":"原题"}),scene,scene]}
    assert list(predictions(spec)) == [1]
    rows = _checkpoints_from_spec(spec, [])
    assert [r["scene_index"] for r in rows] == [0, 1]
    assert rows[1]["options"][rows[1]["answer"]] == "6 cm"
    assert not predictions({"scenes":[spec["scenes"][0]]*8+[scene]})


def test_parameter_controls():
    from deeptutor.services.subject_activities import function_controls
    for expr, expected in [("2*x+1", [2,1]), ("-x²", None), ("x^2-2x-3",[1,-2,-3]),
                           ("-0.25*x**2",[-.25,0,0]), ("x", [1,0]), ("1/x",None),
                           ("sin(x)",None), ("1+2",None), ("2*x+12", None)]:
        result = function_controls({"series":[{"expression":expr}]})
        assert (result and [p["value"] for p in result["parameters"]]) == expected
    assert not function_controls({"series":[{"expression":"x"}]*2})


def test_picture_controls_crop_and_sources():
    from deeptutor.services.subject_activities import picture_controls
    block = dict(body=dict(x=10,y=20,w=200,h=100),
                 parts=[dict(label="核",at=[60,70])],base=dict(src="https://example.com/a.png"))
    assert not picture_controls(block)
    block["base"]["src"] = "data:image/png;base64,AAAA"
    assert picture_controls(block)["parts"] == [dict(label="核",u=.25,v=.5)]
    block["base"]["crop"] = dict(x=.8,y=0,w=.5,h=1)
    assert not picture_controls(block)
