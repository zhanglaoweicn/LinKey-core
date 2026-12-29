import asyncio
import json
from deeptutor.services.voice.partials import transcript_events, preview
from deeptutor.services.knowledge_cards.primary_pilot import cards, extend_graph


def test_partial_isolation():
    async def run(label):
        async def recognize():
            preview(label)
            await asyncio.sleep(0)
            preview(label)
            return label+"!"
        values=[json.loads(row) async for row in transcript_events(recognize)]
        assert values==[{"partial":label},{"done":True,"text":label+"!"}]
    async def together():
        await asyncio.gather(run("甲"),run("乙"))
    asyncio.run(together())


def test_interrupted():
    async def run():
        async def failure():
            preview("临时")
            raise RuntimeError("private")
        values=[json.loads(row) async for row in transcript_events(failure)]
        assert "error" in values[-1] and "private" not in str(values)
        stopped=asyncio.Event()
        async def hold():
            try:
                preview("开头")
                await asyncio.sleep(10)
            finally:
                stopped.set()
        stream=transcript_events(hold)
        await anext(stream)
        await asyncio.wait_for(stream.aclose(),1)
        assert stopped.is_set()
    asyncio.run(run())


def test_grade_three_pilot():
    items=cards()
    assert len(items)==300
    assert len({c["title"] for c in items.values()})==300
    for c in items.values():
        assert c["stage"]=="primary" and c["review"]=="seed"
        assert all(i in items and items[i]["subject"] == c["subject"] and int(i.split("-")[-1]) < int(c["id"].split("-")[-1]) for i in c["prerequisites"])
        a,b=c["example_problems"]
        assert a["question"]!=b["question"] and a["answer"] and b["answer"]
    nodes=[{"id":i} for i in ("math-001","biology-001","physics-004")]
    edges=[]
    extend_graph(nodes,edges)
    extend_graph(nodes,edges)
    assert len(nodes)==303 and len(edges)==sum(len(c["prerequisites"]) for c in items.values())


def test_plan_route():
    from deeptutor.services.voice.adapters.volcengine import _is_plan, VolcengineTTSAdapter
    from deeptutor.services.voice.config import TTSConfig, STTConfig
    for kind in (TTSConfig,STTConfig):
        assert _is_plan(kind(model="configured",base_url="https://example.invalid/api/v3/plan/"))
        assert not _is_plan(kind(model="configured",base_url="https://example.invalid/planet?next=/plan"))
    assert VolcengineTTSAdapter().stream_pcm("hi",TTSConfig(model="chosen",base_url="https://example.invalid/plan")) is None


def test_stream_endpoint(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from deeptutor.api.routers import voice
    app=FastAPI()
    app.include_router(voice.router)
    async def fake(*args,**kwargs):
        preview("我想")
        return "我想试试"
    monkeypatch.setattr(voice,"transcribe_audio",fake)
    with TestClient(app) as c:
        res=c.post("/stt",headers={"Accept":"application/x-ndjson"},files={"file":("a.webm",b"sample")})
        assert [json.loads(l) for l in res.iter_lines()]==[{"partial":"我想"},{"done":True,"text":"我想试试"}]
        assert c.post("/stt",files={"file":("a.webm",b"sample")}).json()=={"text":"我想试试"}


def test_trial_questions():
    from deeptutor.services.knowledge_cards.match import match_question_detailed
    pool=list(cards().values())
    for question,suffix in [("冰块变成了水叫什么？","science-11"),("往北吹的风叫北风吗？","science-28"),
                            ("怎么找一段话的中心句？","chinese-24"),("this 和 these 有什么区别？","english-11"),
                            ("怎么用英语问年龄？","english-22")]:
        assert match_question_detailed(question,cards=pool)["primary"]["id"]=="pilot61-"+suffix
    h=match_question_detailed("怎么区分比喻句和拟人句？",cards=pool,top_k=1)
    assert h["primary"]["id"]=="pilot61-chinese-19"
    assert h["related"][0]["id"]=="pilot61-chinese-20"
