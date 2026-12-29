from deeptutor.agents.visualize.auto_route import analyze_question_route
from deeptutor.services.fraction_bars import comparison, valid_pair
from deeptutor.visualizers.builtin import core_visualizers


def test_compare_route():
    def route(q):
        return analyze_question_route(q, subject="math", grade_band="primary_high").visualizer
    assert route("用图解释为什么1/2=2/4") == "fraction-bars"
    assert route("比较 2/3 和 3/4 的大小") == "fraction-bars"
    assert route("用竖式计算324÷12") != "column-arithmetic"
    assert route("计算2.1+1.2") != "column-arithmetic"
    assert route("计算1/2+1/3") not in ("fraction-bars", "column-arithmetic")
    assert route("用竖式计算324×12") == "column-arithmetic"
    assert comparison("1/2等于2/4吗") == [[1,2],[2,4]]
    assert not comparison("比较1/0和1/2")
    assert not valid_pair([[True,2],[2,4]])
    assert not valid_pair([[1,21],[1,23]])


def test_fraction_plugin():
    plugin = next(p for p in core_visualizers() if p.manifest.id == "fraction-bars")
    ok, data, _ = plugin.validate_payload('{"kind":"fraction-bars","values":[[1,2],[2,4]],"answer":"wrong"}')
    assert ok and "answer" not in data
