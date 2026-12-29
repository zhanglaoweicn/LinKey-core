import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from deeptutor.agents.video_lesson import narration as n
from deeptutor.agents.video_lesson.voice_reuse import audio_scope, index_voice, recover_voice


class TestVoiceReuse(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / ("a" * 20)
        self.folder.mkdir()
        self.args = ["student-a","space-a","zh","junior","agent-plan","revision","problem-x","figure-y"]
        self.scope = audio_scope(*self.args)
        self.file = self.folder / "voice.ts"

    def save(self, clips):
        self.file.write_text(n.voice_module(clips), encoding="utf8")
        index_voice(self.folder,self.scope)

    def load(self, *texts):
        return recover_voice(self.root,self.scope,"agent-plan",set(texts))

    async def test_only_changed_line_uses_settings(self):
        old = {str(i):n.Clip(f"讲稿{i}",45,[(0,f"讲稿{i}")],b"fake-audio",
                     [{"at":0,"end":18,"text":"讲"}],"agent-plan") for i in range(6)}
        self.save(old)
        lines = [n.NarrationLine(str(i), "第4幕修改" if i==3 else c.text)
                 for i,c in enumerate(old.values())]
        cache = self.load(*(line.text for line in lines))
        calls = []
        async def fake(text, band):
            calls.append(text)
            return n.Clip(text,60,[(0,text)],b"new")
        with patch.object(n,"_configured_voice",return_value=None), \
             patch.object(n,"_settings_provider",return_value="agent-plan"), \
             patch.object(n,"speak_with_settings",side_effect=fake), \
             patch.object(n.importlib.util,"find_spec",return_value=None):
            result = await n.narrate(lines,"zh",cache,grade_band="junior")
        self.assertEqual(calls,["第4幕修改"])
        self.assertEqual(result["3"].audio,b"new")
        self.assertEqual(result["1"].marks,old["1"].marks)
        self.assertEqual(result["1"].captions,old["1"].captions)
        self.assertFalse(n.narration_status(result,"agent-plan")["degraded"])

    def test_exact_keys_and_privacy(self):
        self.save({"1":n.Clip("六牛",30,[(0,"六牛")],b"audio")})
        self.assertTrue(self.load("六牛"))
        self.assertFalse(self.load("七牛"))
        for i in range(len(self.args)):
            other = self.args.copy()
            other[i] += "-other"
            self.assertFalse(recover_voice(self.root,audio_scope(*other),"agent-plan",{"六牛"}))
        marker=(self.folder/"voice-index-v1.json").read_text()
        for text in self.args+["六牛"]:
            self.assertNotIn(text,marker)
        for pos in (0,4,5):
            other=self.args.copy()
            other[pos]=""
            self.assertFalse(audio_scope(*other))

    def test_invalid_or_corrupt_cache(self):
        self.save({"1":n.Clip("a",30,[(0,"a")],None),
                   "2":n.Clip("b",0,[(0,"b")],b"x"),
                   "3":n.Clip("c",30,[(32,"c")],b"x")})
        # The normal writer clamps out-of-bounds cues. Corrupt the serialized timeline instead.
        raw=self.file.read_text(encoding="utf8").replace('"at": 29', '"at": 32')
        self.assertIn('"at": 32',raw)
        self.file.write_text(raw,encoding="utf8")
        index_voice(self.folder,self.scope)
        self.assertFalse(self.load("a","b","c"))
        self.save({"1":n.Clip("a",30,[(0,"a")],b"a")})
        self.file.write_bytes(self.file.read_bytes()+b" ")
        self.assertFalse(self.load("a"))
        self.file.unlink()
        self.assertFalse(self.load("a"))
        (self.folder/"voice-index-v1.json").write_bytes(b"{")
        self.assertFalse(self.load("a"))

    def test_new_process_can_restore_existing_track(self):
        import subprocess
        import sys
        self.save({"one":n.Clip("same",40,[(0,"same")],b"voice")})
        child = (
            "import sys; from pathlib import Path;"
            "from deeptutor.agents.video_lesson.voice_reuse import recover_voice;"
            "r=recover_voice(Path(sys.argv[1]),sys.argv[2],'agent-plan',{'same'});"
            "assert r['same'].audio==b'voice' and r['same'].frames==40"
        )
        subprocess.run([sys.executable,"-B","-c",child,str(self.root),self.scope],
                       cwd=Path(__file__).resolve().parents[1],check=True,timeout=15)
