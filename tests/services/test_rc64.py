from deeptutor.services.knowledge_cards.primary_pilot import cards
from deeptutor.services.knowledge_cards.match import match_question_detailed
import pytest

@pytest.mark.parametrize("question,suffix", [
    ("月相过多久会重复？","science-52"),
    ("月亮会自己发光吗？","science-54"),
    ("观察日记怎么写出前后变化？","chinese-52"),
    ("诗句里如何判断季节？","chinese-57"),
    ("Touch your ear 是什么意思？","english-53"),
    ("I can hear 怎么翻译？","english-55"),
])
def test_transfer(question,suffix):
    match=match_question_detailed(question,cards=list(cards().values()))
    assert match["primary"]["id"]=="pilot61-"+suffix
