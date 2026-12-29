from types import SimpleNamespace
from xml.etree.ElementTree import fromstring

from deeptutor.agents.video_lesson import kg_check
from deeptutor.agents.video_lesson.capability import _build_length
from deeptutor.agents.video_lesson.narration import split_captions
from deeptutor.agents.visualize.utils import _svg_layout_error
from deeptutor.services.knowledge_cards.runtime_context import _card_band, grade_bridge


def test_nested_translation():
    def check(offset):
        return _svg_layout_error(fromstring(f"""<svg viewBox="0 0 200 90">
            <text x="60" y="40">甲乙</text>
            <g transform="translate(10, 20)"><g transform="translate({offset})">
            <text x="10" y="20">丙丁</text></g></g></svg>"""))
    assert "overlap" in check(40)
    assert "outside" in check(190)
    assert not check(90)


def test_duration_uses_scene_end():
    build = SimpleNamespace(frames=[{"frame": 55}], scenes=[
        {"start": 0, "duration": 40}, {"start": 40, "duration": 80}])
    assert _build_length(build) == 120
    build.scenes = []
    assert _build_length(build) == 56


def test_cues_fit_clip():
    assert split_captions([(0, "甲"), (99, "乙"), (99, "丙")], 20) == [
        (0, "甲"), (18, "乙"), (19, "丙")]
    assert split_captions([(0, "甲"), (0, "乙")], 1) == [(0, "甲 乙")]


def test_grade_bridge():
    assert _card_band({"grade": "小学二年级下册"}) == "primary_low"
    assert grade_bridge({"grade": "三年级"}, "primary_low")
    assert grade_bridge({"grade": "高中物理"}, "junior")
    assert not grade_bridge({"grade": "七年级"}, "senior_high")
    assert not grade_bridge({"grade": ""}, "primary_low")


def test_question_does_not_cover_prerequisites(monkeypatch):
    monkeypatch.setenv("KG_LESSON_GATE_ENABLED", "1")
    monkeypatch.setattr(kg_check.curriculum_context, "related_context",
                        lambda *a, **kw: {"prerequisites": [{"strength": "hard", "name": "相似三角形"}]})
    def check(text):
        return kg_check.check_kg_consistency({"scenes": [{"heading": text}]},
                                             card_id="test", question="用相似三角形求解")
    assert check("直接计算")[0]["code"] == "kg-prerequisite-missing"
    assert not check("回顾相似三角形")


def test_settings_marks_exclude_sentence_pause(monkeypatch):
    import asyncio
    from deeptutor.agents.video_lesson import narration

    async def synthesize(*args, **kwargs):
        return b"pcm", "audio/pcm;rate=24000;channels=1"

    async def convert(args, data):
        return bytes(narration._PCM_BYTES_PER_SECOND)

    monkeypatch.setattr("deeptutor.services.voice.synthesize_speech", synthesize)
    monkeypatch.setattr(narration, "_ffmpeg", convert)
    clip = asyncio.run(narration.speak_with_settings("第一句。第二句。"))
    second = clip.captions[1][0]
    assert second > 30
    assert max(m["end"] for m in clip.marks if m["at"] < second) == 30
    assert clip.marks[-1]["end"] == second + 30
