from deeptutor.services.knowledge_cards.connections import GRAPH,connections
from deeptutor.services.knowledge_cards.primary_pilot import cards

def test_symmetric():
    for source,edges in GRAPH.items():
        assert len({e[0] for e in edges})==len(edges)
        for target,kind,note in edges:
            assert source!=target and note and kind in ("related","contrast")
            assert (source,kind,note) in GRAPH[target]

def test_skip_missing_or_other_subject():
    card=cards()["pilot61-science-11"]
    assert connections(card,lambda _:None)==[]
    assert connections(card,lambda _:{"title":"其他","subject":"english"})==[]
    assert connections(card,cards().get)[0]["id"]=="pilot61-science-12"

def test_no_prerequisite_mutation():
    for cid,card in cards().items():
        before=list(card["prerequisites"])
        assert len(connections(card,cards().get))==len(GRAPH.get(cid,[]))
        assert before==card["prerequisites"]
