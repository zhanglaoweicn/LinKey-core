from deeptutor.services.knowledge_cards.primary_pilot import cards
from deeptutor.services.knowledge_cards.match import match_question_detailed
import pytest

@pytest.mark.parametrize("question,suffix", [
    ("电子秤上的去皮是干什么的？","science-63"),
    ("量筒怎么读数才准确？","science-65"),
    ("怎么看故事中的主人公是谁？","chinese-61"),
    ("写信时落款写谁？","chinese-69"),
    ("What day is it 怎么回答？","english-62"),
    ("What time is it 是在问什么？","english-67"),
])
def test_transfer(question,suffix):
    match=match_question_detailed(question,cards=list(cards().values()))
    assert match["primary"]["id"]=="pilot61-"+suffix
