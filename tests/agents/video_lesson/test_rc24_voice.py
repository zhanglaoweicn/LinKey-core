import asyncio
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from deeptutor.api.routers import settings as router
from deeptutor.services.voice import _prepare_speech
from deeptutor.services.voice.speech_text import teaching_direction, verbalize_latex_for_speech as say


def test_reaction():
    assert say("化学方程式是 2H2 + O2 → 2H2O。") == "化学方程式是 2份氢气加1份氧气反应生成2份水。"
    assert say("燃烧反应CH₄ + 2O₂ → CO₂ + 2H₂O") == "燃烧反应1份甲烷加2份氧气反应生成1份二氧化碳加2份水"
    assert say("反应X + O2 → H2O") == "反应X + O2 → H2O"
    assert say("反应X + O2 → H2O", math_speak=False) == "反应X + O2 → H2O"


def test_fraction():
    assert say("约分后，分数是3/4。") == "约分后，分数是4分之3。"
    assert say("分数 3/0。") == "分数 3/0。"
    assert say("今天是 2026/12/26。") == "今天是 2026/12/26。"


@pytest.mark.parametrize("text,part", [("为什么？", "引导"), ("别着急。", "耐心"), ("做得好！","肯定"),
                                        ("所以答案是五。","总结"), ("请听：Where is the library?", "英语")])
def test_teaching(text,part):
    assert part in teaching_direction(text)


def test_custom_instruction_and_model(monkeypatch):
    config = SimpleNamespace(provider_name="volcengine_speech",model="seed-tts-2.0",
                             instructions="", adapter="mock", language="zh",max_input_chars=200)
    monkeypatch.setattr("deeptutor.services.config.provider_runtime.resolve_tts_runtime_config",lambda **kw: config)
    monkeypatch.setattr("deeptutor.services.voice.get_tts_adapter", lambda name: None)
    _, speech, applied = _prepare_speech("做得好！", math_speak=True)
    assert "肯定" in applied.instructions and "肯定" not in speech and not config.instructions
    config.instructions = "我的风格"
    assert _prepare_speech("做得好！", math_speak=True)[2].instructions == "我的风格"
    config.instructions = ""
    config.model = "other"
    assert not _prepare_speech("做得好！", math_speak=True)[2].instructions


def test_save_voice(monkeypatch):
    model = dict(id="tts-model-agentplan", model="seed-tts-2.0", voice=router.AGENT_PLAN_TTS_VOICE)
    profile = dict(id=router.AGENT_PLAN_VOICE_PROFILE_ID,binding="volcengine_speech",models=[model])
    svc = dict(active_profile_id=profile["id"], active_model_id=model["id"],profiles=[profile])
    saved = []
    checked = []
    monkeypatch.setattr(router, "_require_settings_admin",lambda: checked.append(True))
    monkeypatch.setattr(router, "_runtime_catalog_write",lambda reset_clients:nullcontext())
    monkeypatch.setattr(router, "get_model_catalog_service",lambda: SimpleNamespace(
        load=lambda: {"services":{"tts":svc}}, save=saved.append))
    req = router.PlanSpeakerUpdate(previous=model["voice"], voice="zh_female_tianmeitaozi_uranus_bigtts")
    assert asyncio.run(router.update_plan_speaker(req)) == {"voice":req.voice}
    assert len(saved) == 1 and model["voice"] == req.voice
    with pytest.raises(HTTPException) as stale:
        asyncio.run(router.update_plan_speaker(req))
    assert stale.value.status_code == 409
    with pytest.raises(HTTPException) as bad:
        asyncio.run(router.update_plan_speaker(router.PlanSpeakerUpdate(previous=req.voice,voice="unknown")))
    assert bad.value.status_code == 400 and len(saved)==1 and len(checked)==3
