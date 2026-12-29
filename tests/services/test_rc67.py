from deeptutor.services.knowledge_cards.primary_pilot import cards
from deeptutor.services.knowledge_cards.match import match_question_detailed
import pytest

@pytest.mark.parametrize("question,suffix", [
    ("跷跷板的支点在哪里？","science-89"),
    ("定滑轮可以省力吗？","science-90"),
    ("提示语放在句末怎么标点？","chinese-88"),
    ("提示语在中间用什么标点？","chinese-89"),
    ("What are you doing 怎么翻译？","english-88"),
    ("I am reading 是什么时态？","english-89"),
])
def test_transfer(question,suffix):
    match=match_question_detailed(question,cards=list(cards().values()))
    assert match["primary"]["id"]=="pilot61-"+suffix


def test_work_review():
    from deeptutor.agents.homework_reader.homework_reader_agent import _work_review
    raw=dict(steps=["1+2=3","3+1=5"],suspect=2,reason="计算")
    assert _work_review(raw,"1+2=3；3+1=5")["suspect"]==1
    assert _work_review(raw,"1+2=3") is None
    assert _work_review(raw,"") is None
    assert "suspect" not in _work_review(dict(raw,suspect=3),"1+2=3；3+1=5")
