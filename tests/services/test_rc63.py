from deeptutor.services.knowledge_cards.primary_pilot import cards
from deeptutor.services.knowledge_cards.match import match_question_detailed
import pytest

@pytest.mark.parametrize("question,suffix", [
    ("路程相同，怎样比较两辆玩具车谁更快？","science-42"),
    ("小土块入水怎么一直冒泡？","science-47"),
    ("怎么从通知里找到集合地点？","chinese-42"),
    ("这句话是事实还是看法？","chinese-48"),
    ("Who is she 这句话怎么回答？","english-43"),
    ("口渴用英文怎么表达？","english-48"),
])
def test_transfer(question,suffix):
    match=match_question_detailed(question,cards=list(cards().values()))
    assert match["primary"]["id"]=="pilot61-"+suffix
