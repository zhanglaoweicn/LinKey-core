import asyncio

def test_duplicate_edit(monkeypatch):
    from deeptutor.api.routers import homework as hw
    a,b,c = [{"id":i,"text":"same"} for i in ("a","b","b")]
    session = {"reads":[{"n":1,"problems":[a,b]},{"n":2,"problems":[c]}]}
    monkeypatch.setattr(hw,"_load_session",lambda sid:session)
    monkeypatch.setattr(hw,"_save_session",lambda s:None)
    def edit(**kwargs):
        return asyncio.run(hw.edit_session_problem("s",dict(problem_text="same",page_n=1,question_text="new",options={"b":"2"},**kwargs)))
    assert not edit()["ok"]
    assert not edit(problem_id="missing")["ok"]
    assert edit(problem_id="b")["ok"]
    assert b["text"]=="new" and b["options"]=={"B":"2"}
    assert a["text"]==c["text"]=="same"
