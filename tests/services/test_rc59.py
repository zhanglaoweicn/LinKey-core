from deeptutor.services.card_practice import PROBES, VARIANTS
from deeptutor.services.teaching_plan import _review_card


def test_split_and_precedence():
    assert len(VARIANTS) == 210
    for cid, (q,a) in VARIANTS.items():
        assert q and a and "答案：" not in q
    c={"id":"physics-s046","diagnostic":{"prompt":"原条件"}}
    r=_review_card(c, [], None)
    assert r["variant"] and "0.00625" in r["transfer_answer"]
    c["example_problems"]=[{"question":"新题","answer":"新答案"}]
    r=_review_card(c, [], None)
    assert not r["variant"] and r["transfer_answer"]=="新答案"


def test_probe_contract():
    for cid,(q,choices,correct,feedback,contrast) in PROBES.items():
        assert len(choices)==len(feedback) and 0<=correct<len(choices)
        assert contrast and all(feedback)
        assert _review_card({"id":cid,"diagnostic":{"prompt":q}},[],None)["probe"]["correct"]==correct
