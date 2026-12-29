from deeptutor.agents.video_lesson.beats import stamp_beats
from deeptutor.agents.video_lesson.content_check import check_content
from deeptutor.agents.video_lesson.lesson_spec import _normalize_plot_block


def test_arithmetic_in_worked_steps():
    def errors(text, heading="算斜率"):
        flow = {"type": "flow", "steps": [{"title": text}]}
        spec = {"scenes": [{"heading": heading, "blocks": [flow]}]}
        return [d for d in check_content(spec) if d["code"] == "arithmetic-mismatch"]

    assert errors("纵坐标差：5 - (-3) = 2")
    assert errors("8÷（−2）＝−4＝4")
    assert not errors("8÷（−2）＝−4")
    assert not errors("1/3+1/6=1/2")
    assert not errors("2+2=5", "易错示例")
    assert not errors("x+1=3")
    assert not errors("1/3=0.33")


def test_spoken_labels_follow_order_and_fallback():
    flow = {"type": "flow", "steps": [{"title": x} for x in
            ["纵坐标差：8", "横坐标差：-2", "斜率：-4"]]}
    beats = [{"focus": 0, "say": s, "reveal": [0] if i == 0 else []}
             for i, s in enumerate(["求斜率，先看纵坐标差。", "再算横坐标差。", "所以斜率是负四。"])]
    spec = {"scenes": [{"blocks": [flow], "beats": beats, "frames": 320}]}
    stamp_beats(spec, {})
    assert flow["stepFrames"] == [b["atFrames"] for b in beats]
    beats[1]["say"] = "接着计算。"
    stamp_beats(spec, {})
    assert "stepFrames" not in flow


def test_perpendicular_plot_preserves_angles():
    data = {"type": "plot", "title": "中垂线", "xRange": [-1, 3], "yRange": [-6, 8],
            "series": [{"label": "y=x", "points": [[0, 0], [1, 1], [2, 2]]}]}
    assert _normalize_plot_block(data, "plot", [])["equalScale"]
    data["title"] = "增长趋势"
    assert "equalScale" not in _normalize_plot_block(data, "plot", [])
