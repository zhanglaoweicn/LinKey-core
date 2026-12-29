import asyncio
import json
import io
import base64
from copy import deepcopy
import pytest
from deeptutor.agents.video_lesson import repair
from deeptutor.agents.video_lesson.narration import estimate


def specimen():
    return {"narration":[{"id":"v","text":"先看。再看。"}],
            "scenes":[{"voice":"v","frames":180,"blocks":[{"type":"text","text":"原式"}]}]}


def test_layout():
    raw=repair.record_layout(b"{}",["at frame 80 (2.67s): overlap"],[{"start":0,"duration":80},{"start":80,"duration":50}])
    assert json.loads(raw)["layout_scenes"]==[2]
    assert json.loads(repair.record_layout(b"{}",None,[]))["layout"]=="unknown"


def test_picture():
    from PIL import Image
    buf=io.BytesIO()
    Image.new("RGB",(10,10)).save(buf,"PNG")
    spec=specimen()
    block={"type":"illustration"}
    spec["scenes"][0]["blocks"]=[block]
    asyncio.run(repair.revise(spec,{},dict(index=0,mode="picture",image="data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode())))
    assert block["src"].startswith("data:image/jpeg;base64,")
    with pytest.raises(repair.RepairError):
        repair.clean_picture("data:image/png;base64,AAAA")


def test_voice(monkeypatch):
    calls=[]
    async def fake(text):
        calls.append(text)
        clip=estimate(text,"zh")
        clip.audio=b"mock"
        return clip
    monkeypatch.setattr(repair,"speak_with_settings",fake)
    spec=specimen()
    clips={"v":estimate("先看。再看。","zh")}
    asyncio.run(repair.revise(spec,clips,dict(index=0,mode="voice",text="新旁白。")))
    assert spec["narration"][0]["text"]=="新旁白。"
    assert clips["v"].audio==b"mock"
    spec["scenes"].append(deepcopy(spec["scenes"][0]))
    with pytest.raises(repair.RepairError):
        asyncio.run(repair.revise(spec,clips,dict(index=0,mode="voice",text="共享。")))
    assert calls==["新旁白。"]


@pytest.mark.parametrize("index",[-1,1,True,"0"])
def test_invalid(index):
    with pytest.raises(repair.RepairError):
        asyncio.run(repair.revise(specimen(),{},dict(index=index,mode="timing")))
