import pytest
from deeptutor.agents.video_lesson.process_movie import make_draft
from deeptutor.agents.video_lesson.content_check import check_content

QUESTIONS = ["甲在乙后方60千米，两车同时同向行驶，速度分别为80千米/小时和50千米/小时，几小时后甲追上乙？","甲乙两车相距210千米，同时相向而行，速度分别为40千米/小时和30千米/小时，几小时后相遇？","甲单独完成需要8天，乙单独完成需要12天，两人合作多少天完成？","120克浓度为12.5%的盐水加入30克水后浓度是多少？"]


QUESTIONS += ["先以40千米/小时行驶2小时，再以60千米/小时行驶3小时，共行驶多少千米？",
              "甲乙丙单独完成一项工程分别需要6天、8天和12天，三人合作几天完成？"]


@pytest.mark.parametrize("q,expected",list(zip(QUESTIONS, ["2 小时","3 小时","24/5 天","10%","260 千米","丙 2/9"])))
def test_rate_scene(q, expected):
    spec = make_draft(q).spec
    assert not check_content(spec)
    model = spec["scenes"][1]["process"]
    assert expected in model["labels"][-1]
    model["numbers"][0] += 10
    assert any(d["code"] == "process-mismatch" for d in check_content(spec))


def test_no_fixed_fallback():
    assert make_draft(QUESTIONS[0].replace("80千米","40千米")) is None
    assert make_draft(QUESTIONS[1]+"中途休息5分钟") is None
    assert make_draft(QUESTIONS[2].replace("8天","0天")) is None
    assert make_draft(QUESTIONS[3].replace("12.5%","150%")) is None
