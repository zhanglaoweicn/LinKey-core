from deeptutor.services.knowledge_cards.primary_pilot import cards
from deeptutor.services.knowledge_cards.match import match_question_detailed
import pytest

@pytest.mark.parametrize("question,suffix", [
    ("气候和天气有哪些不同？","science-91"),
    ("Whose pencils are those?","english-98"),
    ("this 和 these 有什么区别？","english-11"),
    ("天气与气候有什么区别？","science-91"),
    ("岩石由矿物组成吗？","science-97"),
    ("目录中的页码怎么用？","chinese-92"),
    ("怎样按游览顺序写作文？","chinese-97"),
    ("What is your favorite season 是什么意思？","english-94"),
    ("Whose book is this 怎么翻译？","english-98"),
])
def test_transfer(question,suffix):
    match=match_question_detailed(question,cards=list(cards().values()))
    assert match["primary"]["id"]=="pilot61-"+suffix

def test_hundred():
    for subject in ("science","chinese","english"):
        sub=[c for c in cards().values() if c["subject"]==subject]
        assert len(sub)==100 and sub[-1]["id"]=="pilot61-"+subject+"-100"

def test_subject_guard():
    for q in ("天气与气候有什么区别？", "Whose book is this?"):
        hit=match_question_detailed(q,cards=list(cards().values()),subject="math")
        assert not hit["primary"] or hit["primary"]["subject"]=="math"
