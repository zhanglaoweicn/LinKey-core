from types import SimpleNamespace

from deeptutor.agents.video_lesson.beats import stamp_beats
from deeptutor.agents.video_lesson.narration import Clip, narration_profile, narration_status


def test_voice_revision(monkeypatch):
    cfg = SimpleNamespace(provider_name="volcengine_speech", model="seed-tts-2.0", voice="a", speed=1)
    monkeypatch.setattr("deeptutor.services.config.provider_runtime.resolve_tts_runtime_config", lambda: cfg)
    first, provider = narration_profile()
    cfg.voice = "b"
    assert narration_profile()[0] != first
    cfg.voice = "a"
    cfg.speed = 1.25
    assert narration_profile()[0] != first
    clip = Clip("x", 48, [], b"bytes", source=provider)
    assert not narration_status({"x":clip}, provider)["degraded"]
    clip.source = "edge"
    assert narration_status({"x":clip}, provider)["degraded"]
    clip.audio = None
    assert narration_status({"x":clip}, provider)["sources"] == ["silent"]


def test_parts_follow_mentions_and_retime():
    block = {"type":"labeled", "parts":[{"label":"液泡"},{"label":"细胞核"}]}
    beats = [{"say":"细胞核。","reveal":[0]}, {"say":"液泡。","reveal":[]}]
    spec = {"scenes":[{"voice":"a","blocks":[block],"beats":beats}]}
    for t in [60,90]:
        stamp_beats(spec, {"a":Clip("细胞核。液泡。",150,[(0,"细胞核。"),(t,"液泡。")])})
        assert block["partFrames"] == [10+t,10]
        assert block["spotSpans"][0] == [10,10+t,"part:1"]
    beats[0]["say"] = "细胞核和液泡。"
    stamp_beats(spec, {})
    assert "partFrames" not in block
