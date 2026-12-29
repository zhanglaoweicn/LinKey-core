import asyncio
import sys
from types import SimpleNamespace
from deeptutor.agents.video_lesson.narration import spoken_math, estimate, speak, _pause


def test_read_math():
    assert spoken_math(r"看 $\frac{1}{2}$、$\sqrt{9}$、$x^2$。") == "看 2分之1、根号9、x的平方。"
    assert spoken_math("解 $2x+3=-11$") == "解 2乘x加3等于负11"
    for text in ("日期 2026/12/1", "看 $x^20$", "物质 H2O", "Solve $x=2$"):
        assert spoken_math(text) == text


def test_caption_preserved(monkeypatch):
    original = "解 $2x=4$"
    assert estimate(original, "zh").captions == [(0, original)]
    class Mock:
        def __init__(self, text, voice):
            assert text == "解 2乘x等于4"
        async def stream(self):
            yield {"type":"audio", "data":bytes(16000)}
    monkeypatch.setitem(sys.modules,"edge_tts",SimpleNamespace(Communicate=Mock))
    assert asyncio.run(speak(original, "local")).captions == [(0, original)]


def test_pause():
    assert len(_pause("想一想？","junior",False)) > len(_pause("两边同时","junior",False)) > len(_pause("继续","junior",False))
