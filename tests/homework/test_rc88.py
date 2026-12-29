from types import SimpleNamespace
import pytest
from deeptutor.services.quick_geometry import solve_request, local_board

Q = "2. 如图，直角三角形 ABC 中，∠A = 90°，AB = 6，AC = 8。D 为斜边 BC 的中点。求 AD 的长度，并说明理由。"


@pytest.mark.parametrize("b,c,answer", [(6,8,"5"), (3,4,"5/2"), (12,5,"13/2"), (8,6,"5")])
def test_median(b,c,answer):
    q = Q.replace("= 6",f"= {b}").replace("= 8。",f"= {c}。")
    page, board, _ = solve_request(q,q,{},[],[])
    assert "<svg" in page and 'id="guide"' in page
    assert board.splitlines()[0] == f"**答案：AD = {answer}**"
    assert local_board(SimpleNamespace(user_message=q,language="zh"),q) == board


@pytest.mark.parametrize("q", [Q+"只给提示",Q.replace("中点","任意点"),Q.replace("90°","60°"),
    Q.replace("= 6","= 3 6"),Q.replace("= 6","= 0"),Q.replace("= 6","= 7"),Q+"<img>"])
def test_fallback(q):
    assert solve_request(q,q,{},[],[]) is None


def test_no_shortcut():
    for opts, files in [({"hint_only":True},[]),({},["photo"])]:
        assert solve_request(Q,Q,opts,files,[]) is None


def test_shared_text_only_for_named_siblings():
    from deeptutor.agents.homework_reader.homework_reader_agent import _coerce_problems
    text = "Read the passage and answer questions 5 and 6.\nMia helped her teacher carry books.\n5. Why did she go?\nA. Rain. B. Snow."
    raw = [{"question_text": t} for t in (text,"6. What did they do?", "7. What is next?")]
    a,b,c = _coerce_problems(raw)
    assert "Mia helped" in b["question_text"] and "Why did" not in b["question_text"]
    assert "Rain" not in b["question_text"] and "Mia" not in c["question_text"]
    assert "Mia" not in raw[1]["question_text"]
    assert _coerce_problems([raw[1]])[0]["question_text"] == raw[1]["question_text"]
    assert "Mia" not in _coerce_problems([raw[0],raw[2]])[1]["question_text"]
    assert "Mia" not in _coerce_problems([raw[0],dict(raw[1],section="Other")])[1]["question_text"]
