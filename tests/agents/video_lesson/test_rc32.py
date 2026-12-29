import asyncio
import json
import pytest
from fastapi import HTTPException
from deeptutor.api.routers.outputs import _connected_rebuild
from deeptutor.agents.video_lesson import versions,repair,scene_edit
from deeptutor.agents.video_lesson.narration import estimate
from deeptutor.services.teaching_policy import build_teaching_policy, policy_prompt_block, band_register_guidance
from deeptutor.services.auth import TokenPayload
from tests.api.test_output_files import output_app, _write_output


def test_disconnect():
    ended=[]
    async def work():
        try:
            await asyncio.sleep(60)
        finally:
            ended.append(True)
    class Request:
        async def is_disconnected(self):
            return True
    with pytest.raises(HTTPException) as exc:
        asyncio.run(_connected_rebuild(Request(),work()))
    assert exc.value.status_code==499 and ended


def test_isolated_revisions(output_app,tmp_path):
    client, _, users = output_app({n:TokenPayload(username=n,role="user",user_id=n) for n in ("alice","bob")})
    for n in ("alice","bob"):
        page=_write_output(users/n,"workspace/chat/video_lesson/lesson1/artifacts/lesson.html",b"original")
        root=page.parent.parent/"source"
        root.mkdir()
        (root/"lesson-spec.json").write_text(json.dumps({"scenes":[{"heading":n}]}))
        if n=="alice":
            alice=root
    temp=tmp_path/"revision"
    temp.mkdir()
    for name in versions.FILES:
        (temp/name).write_text("abc")
    a=versions.save(alice,temp,dict(index=0,mode="timing"))
    b=versions.save(alice,temp,dict(index=0,mode="timing",version=a))
    url="/files/outputs/lesson-repair/lesson1"
    with client:
        def delete(key):
            return client.request("DELETE",url,params={"version":key},json={})
        client.cookies.set("dt_token","bob")
        assert client.get(url).json()["versions"]==[]
        assert delete(a).status_code==409
        assert client.get(url,params={"version":a,"html":True}).status_code==409
        client.cookies.set("dt_token","alice")
        assert client.get(url).json()["versions"][0]["bytes"]>12
        assert delete("").status_code==409
        assert delete(a).status_code==200
        assert versions.resolve(alice,b).is_dir()
        assert (alice/"lesson-spec.json").exists()
        assert delete(a).status_code==409
        (versions.resolve(alice,b)/"extra.txt").write_text("keep")
        assert delete(b).status_code==409


@pytest.mark.parametrize("band",["primary_low","primary_high","junior","senior_high"])
def test_consistent_register(band,monkeypatch):
    p=build_teaching_policy("三角形",grade_band=band)
    guide=band_register_guidance(band)
    assert guide
    for mode in ("visual","video"):
        assert guide in policy_prompt_block(p,mode=mode)
    calls=[]
    async def fake(text,grade_band):
        calls.append(grade_band)
        clip=estimate(text,"zh")
        clip.audio=b"mock"
        return clip
    async def model(payload):
        assert payload["learner"]==guide
        return dict(heading="三角形",text="观察三条边。",blocks=[dict(type="text",text="三条边")])
    monkeypatch.setattr(scene_edit,"generate",model)
    monkeypatch.setattr(repair,"speak_with_settings",fake)
    spec=dict(gradeBand=band,scenes=[dict(voice="a",blocks=[dict(type="text",text="三条边")])],narration=[dict(id="a",text="三条边。")])
    asyncio.run(repair.revise(spec,{"a":estimate("三条边。","zh")},dict(index=0,mode="rewrite")))
    assert calls==[band]


def test_many_edits_keep_other_snapshots(tmp_path):
    root=tmp_path/"source"
    root.mkdir()
    work=tmp_path/"work"
    work.mkdir()
    keys=[]
    for i in range(40):
        for name in versions.FILES:
            (work/name).write_text(str(i))
        keys.append(versions.save(root,work,dict(index=i%3,mode="timing",version=keys[-1] if keys else "")))
    assert len(versions.history(root))==40
    for k in keys[::2]:
        versions.remove(root,k)
    assert len(versions.history(root))==20
    for i in range(1,40,2):
        assert (versions.resolve(root,keys[i])/"lesson.html").read_text()==str(i)
