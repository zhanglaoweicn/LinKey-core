from deeptutor.services.knowledge_cards.inventory import inventory

def test_inventory_distinguishes_gaps():
    cards=[dict(id="a",subject="math",grade="七年级上",chapter="数",prerequisites=["missing"]),
           dict(id="pilot61-science-100",stage="primary",grade="三年级",subject="science",review="seed")]
    data=inventory(cards,[dict(id="a",stage="junior"),dict(id="b",stage="senior")])
    groups={(r["stage"],r["name"]):r for r in data["rows"]}
    assert data["missingCards"]==1
    assert groups["primary","科学"]["status"]=="仅试学"
    assert groups["junior","数学"]["dangling"]==1
    assert groups["primary","数学"]["status"]=="暂无独立卡"
    assert sum(r["count"] for r in data["rows"])==2

def test_unknown_retained():
    data=inventory([dict(id="extra",subject="other")],[])
    assert data["rows"][-1]["stage"]=="unknown"
    assert data["rows"][-1]["unindexed"]==1
