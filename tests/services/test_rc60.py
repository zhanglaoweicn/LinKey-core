from deeptutor.api.routers import knowledge_cards as router
from deeptutor.services import curriculum_context as cc


def test_direction_and_review_filter(monkeypatch):
    def edge(i, status="human_reviewed"):
        return dict(id=i,name=i,review=status,strength="hard")
    monkeypatch.setattr(cc,"prerequisites_of",lambda *a,**kw:[edge("a"),edge("x","seed"),edge("absent")])
    monkeypatch.setattr(cc,"successors_of",lambda *a,**kw:[edge("b")])
    monkeypatch.setattr(router,"get_card",lambda i: {"id":i,"title":"test"} if i!="absent" else None)
    data=router.review_local_card("topic")
    assert data["before"]==[{"id":"a","name":"a"}]
    assert data["after"]==[{"id":"b","name":"b"}]
    assert router.review_local_card("absent")=={"review":None}


def test_local_labels(monkeypatch):
    monkeypatch.setattr(router,"get_card",lambda i:{"title":"T"})
    assert router.local_review_labels({"ids":["a","../x",None,{}]})=={"labels":{"a":"T"}}
    assert len(router.local_review_labels({"ids":list(map(str,range(200)))})["labels"])==100
