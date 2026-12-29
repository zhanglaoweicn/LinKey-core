import asyncio,json,tempfile,unittest
from unittest.mock import patch,AsyncMock
from types import SimpleNamespace
from pathlib import Path
from deeptutor.agents.video_lesson import first_audio as audio, picture_reuse as pics, narration as n, illustrate as il

class Preview(unittest.IsolatedAsyncioTestCase):
    async def test_early(self):
        done=asyncio.Event()
        async def speak(text):
            if text=="later": await done.wait()
            return n.Clip(text,60,[(0,text)],b"sound")
        async def ready(clip):
            done.set()
        lines=[n.NarrationLine("b","later"),n.NarrationLine("a","intro"),n.NarrationLine("c","intro")]
        with patch.object(n,"_configured_voice",return_value=None), patch.object(n,"_settings_provider",return_value="agent-plan"),patch.object(n,"speak_with_settings",side_effect=speak) as fake,patch.object(n.importlib.util,"find_spec",return_value=None):
            result=await asyncio.wait_for(n.narrate(lines,"zh",first_id="a",on_first=ready),2)
            self.assertTrue(done.is_set())
            self.assertEqual(fake.await_count,2)
            self.assertIs(result["a"],result["c"])

    async def test_scope(self):
        s=SimpleNamespace(progress=AsyncMock())
        a=audio.FirstAudio()
        clip=SimpleNamespace(audio=b"sound",source="agent")
        with patch.object(audio,"location",return_value="one"):
            await a.offer(s,"x","wrong",clip)
            self.assertFalse(a.token)
            await a.offer(s,"x","agent",clip)
            t=a.token
            self.assertNotIn("sound",str(s.progress.call_args))
            self.assertEqual(audio.read(t,"one","x"),b"sound")
            self.assertIsNone(audio.read(t,"one","y"))
            self.assertIsNone(audio.read(t,"two","x"))
            a.clear()
            self.assertIsNone(audio.read(t,"one","x"))
            await a.offer(s,"x","agent",clip)
            with patch.object(audio,"monotonic",return_value=float("inf")):
                self.assertIsNone(audio.read(a.token,"one","x"))

    async def test_images(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            folder=root/("a"*20)
            folder.mkdir()
            block={"type":"illustration","prompt":"red flower","labels":[]}
            k=il._picture_key(block,"zh")
            uri="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
            file=folder/"lesson-spec.json"
            file.write_text(json.dumps({"scenes":[{"blocks":[dict(block,src=uri)]}]}))
            pics.index(folder,"scope","zh",{})
            self.assertFalse(pics.recover(root,"scope","zh",{k},1))
            pics.index(folder,"scope","zh",{k:uri})
            self.assertFalse(pics.recover(root,"other","zh",{k},1))
            self.assertFalse(pics.recover(root,"scope","zh",{k},0))
            hits=pics.recover(root,"scope","zh",{k},1)
            self.assertEqual(hits,{k:uri})
            generate=AsyncMock()
            await il.fill_illustrations({"scenes":[{"blocks":[block]}]},cache=hits,require_review=True,generate=generate)
            generate.assert_not_awaited()
            self.assertEqual(block["src"],uri)
            file.write_text("{}")
            self.assertFalse(pics.recover(root,"scope","zh",{k},1))
