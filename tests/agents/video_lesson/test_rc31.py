import asyncio
import json
import pytest
from deeptutor.agents.video_lesson import scene_edit, repair, versions
from deeptutor.agents.video_lesson.narration import estimate


def test_atomic_versions(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    tmp = tmp_path / "new"
    tmp.mkdir()
    data = {"mode":"timing","index":0}
    with pytest.raises(FileNotFoundError):
        versions.save(root,tmp,data)
    assert versions.history(root)==[]
    for name in versions.FILES:
        (tmp/name).write_text("first")
    a = versions.save(root,tmp,data)
    (tmp/"lesson.html").write_text("second")
    b = versions.save(root,tmp,dict(data,version=a))
    assert (versions.resolve(root,a)/"lesson.html").read_text()=="first"
    assert (versions.resolve(root,b)/"lesson.html").read_text()=="second"
    assert {r["parent"] for r in versions.history(root)}=={"",a}
    for invalid in ("../source","unknown",None,1):
        with pytest.raises(repair.RepairError):
            versions.resolve(root,invalid)


def test_rewrite(monkeypatch):
    spec={"scenes":[{"voice":"a","blocks":[{"type":"text","text":"先看条件"}]}],
          "narration":[{"id":"a","text":"先看已知条件。"}]}
    clips={"a":estimate("先看已知条件。","zh")}
    async def gen(payload):
        assert payload["instruction"]=="简单一些"
        return {"heading":"已知条件","text":"看看题目给了什么。","blocks":[{"type":"text","text":"圈出已知条件"}]}
    async def tts(text):
        clip=estimate(text,"zh")
        clip.audio=b"mock"
        return clip
    monkeypatch.setattr(scene_edit,"generate",gen)
    monkeypatch.setattr(repair,"speak_with_settings",tts)
    asyncio.run(repair.revise(spec,clips,dict(mode="rewrite",index=0,instruction="简单一些")))
    assert spec["scenes"][0]["blocks"][0]["text"]=="圈出已知条件"
    assert clips["a"].text==spec["narration"][0]["text"]=="看看题目给了什么。"


def test_reject_bad_ai(monkeypatch):
    async def gen(payload):
        return {"heading":"新","text":"新","blocks":[{"type":"external"}]}
    monkeypatch.setattr(scene_edit,"generate",gen)
    with pytest.raises(repair.RepairError):
        asyncio.run(scene_edit.rewrite({"blocks":[{"type":"text"}]},{"text":"原文"},""))


def test_redraw(monkeypatch):
    from deeptutor.agents.video_lesson import illustrate
    scene={"blocks":[{"type":"illustration","prompt":"植物","src":"old"}]}
    async def fill(spec,**kw):
        block=spec["scenes"][0]["blocks"][0]
        assert "src" not in block and "白底" in block["prompt"]
        block["src"]="new"
        return []
    monkeypatch.setattr(illustrate,"fill_illustrations",fill)
    asyncio.run(scene_edit.redraw(scene,"白底"))
    assert scene["blocks"][0]["src"]=="new"
    assert not scene_edit.targets({"blocks":[{"type":"labeled","base":{"ref":"question_figure","prompt":"x"}}]})
