from deeptutor.services.knowledge_cards.primary_pilot import cards
from deeptutor.services.knowledge_cards.match import match_question_detailed
import pytest

@pytest.mark.parametrize("question,suffix", [
    ("如何比较杯子的保温效果？","science-74"),
    ("电路里开关的作用是什么？","science-78"),
    ("童话续写要照顾前文吗？","chinese-74"),
    ("说明文里的通常可以删掉吗？","chinese-80"),
    ("next to 是什么意思？","english-73"),
    ("on foot 怎么翻译？","english-78"),
])
def test_transfer(question,suffix):
    match=match_question_detailed(question,cards=list(cards().values()))
    assert match["primary"]["id"]=="pilot61-"+suffix


def test_grounded_cues():
    from deeptutor.agents.homework_reader.homework_reader_agent import _teaching_cues
    cue=dict(role="已知量",text="3千克")
    assert _teaching_cues([cue, cue, None, dict(role="答案",text="3千克"),dict(role="条件",text="5千克")],"有3千克糖")==[cue]
    assert not _teaching_cues("bad", "题目")
