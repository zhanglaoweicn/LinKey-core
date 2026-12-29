from deeptutor.services.knowledge_cards.books import candidates,volume

def test_volumes():
    assert volume("必修1 分子与细胞")==volume("必修第一册")
    assert volume("选择性必修1")!=volume("必修第一册")
    assert volume("九年级全一册")==volume("九年级全")
    assert volume("八年级全一册")!=volume("八年级下")

def test_join():
    point=dict(id="1",subject="math",stage="junior",grade="七年级上",title="数")
    a=dict(pointId="1",stage="junior",subject="math",grade="七年级上册",chapter="第一章",textbook="候选",bookId="b")
    result=candidates([point],[point],[a,a,dict(a,stage="primary"),dict(a,grade="七年级下"),dict(a,subject="biology")])
    assert result["aligned"]==1 and len(result["books"][0]["items"])==1
    assert len(result["rejected"])==3
    assert not candidates([point],[point],[a],"primary","数学")["books"]
