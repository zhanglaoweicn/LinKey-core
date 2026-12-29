import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tests.services.test_material_links import library
from deeptutor.services import material_links as ml, student_kb as kb, teaching_context as tc
from deeptutor.services.k12_study import evidence
from deeptutor.services.mistakes import Mistake, MistakeStore
from deeptutor.services.tutor_study import practice
from deeptutor.services.knowledge_cards import store
from deeptutor.core.context import UnifiedContext


@pytest.fixture
def teaching(library, monkeypatch):
    owner, folder, add, paths = library
    add("七年级数学老师讲义.md", "绝对值：先画数轴，再量到原点的距离。参考答案：保密内容", 2)
    source = ml.report(owner)["selected"]
    add("七年级数学期中试卷.md", "1. 绝对值与数轴的关系是什么？", 1)
    ml.report(owner, ml._hash("file/七年级数学期中试卷.md"))
    monkeypatch.setattr(store, "get_card",lambda key, **kwargs: {"id":key,"subject":"math","title":"绝对值"})
    monkeypatch.setattr(evidence,"get_node",lambda child,key: {"node":{"mastery_level":1}})
    config = dict(k12_tutor=True,child_id=owner,teaching_point="a",subject="math")
    token = kb.scope.set((folder.name,folder))
    try:
        yield config, source, folder, paths
    finally:
        kb.scope.reset(token)


@pytest.mark.parametrize("scene", ["chat","deep_solve","visualize","video","micro","practice"])
@pytest.mark.asyncio
async def test_modes(teaching,scene):
    config, source, folder, paths = teaching
    plan = await tc.build(config,"绝对值",scene)
    assert plan.sources[0]["kind"] == ("paper" if scene == "practice" else "handout")
    assert "先画数轴" in plan.block and "保密内容" not in plan.block
    assert "前置概念" in plan.block and tc._GUIDE[scene] in plan.block
    assert len(plan.block)<2100 and plan.sources[0]["source_id"] in plan.block


@pytest.mark.asyncio
async def test_selection_change_and_owner(teaching, monkeypatch):
    config, source, folder, _ = teaching
    opts = dict(config,teaching_source=source)
    first = await tc.build(opts, "test", "micro")
    assert len(first.sources) == 1 and first.sources[0]["locator"].startswith("第3页")
    monkeypatch.setattr(evidence,"get_node",lambda child,key: {"node":{"mastery_level":4}})
    second = await tc.build(opts, "test", "micro")
    assert second.revision != first.revision and "迁移" in second.block
    (folder / "raw/七年级数学老师讲义.md").unlink()
    missing = await tc.build(opts,"test","micro")
    assert "指定资料未能核验" in missing.note and not missing.sources
    assert not (await tc.build(dict(config,child_id="missing"),"test","video")).block
    assert not (await tc.build(dict(config,k12_tutor=False),"test","video")).block
    assert not (await tc.build(dict(config,video_lesson_kb=False),"test","video")).sources


@pytest.mark.asyncio
async def test_generate(teaching,tmp_path):
    config, source, _, _ = teaching
    calls = []
    async def generate(prompt):
        calls.append(prompt)
        return json.dumps({"questions":[dict(question="计算绝对值 |-8|", correct_answer="8")]})
    result = await practice.generate_questions(config["child_id"],topic="绝对值",subject="math",
        kp_ids=["a"],generator=generate,home=tmp_path)
    assert "数学期中试卷" in calls[0] and "前置概念" in calls[0]
    assert result["generated"] == 1 and result["teaching_sources"][0]["locator"]
    with pytest.raises(ValueError):
        await practice.generate_questions(config["child_id"],topic="绝对值",subject="math",
            kp_ids=["a"],generator=generate,home=tmp_path, teaching_source="bad")
    assert len(calls)==1


@pytest.mark.asyncio
async def test_variants_cached_by_revision(teaching,monkeypatch,tmp_path):
    from deeptutor.services.mistakes import variants
    config, _, _, _ = teaching
    calls=[]
    class Agent:
        async def process(self, payload, count):
            calls.append(payload["_teaching_context"])
            return [dict(text="3+5=?", answer="8"),dict(text="3+5=?",answer="7")]
    monkeypatch.setattr(variants,"VariantGeneratorAgent",Agent)
    m = Mistake(child_id=config["child_id"],card_id="a",subject="math",question_text="绝对值")
    db = MistakeStore(tmp_path)
    db.add(m)
    result = await variants.generate_variants(db,m)
    assert len(result)==1 and "试卷" in calls[0]
    await variants.generate_variants(db,m)
    assert len(calls)==1
    monkeypatch.setattr(evidence,"get_node",lambda child,key: {"node":{"mastery_level":4}})
    await variants.generate_variants(db,m)
    assert len(calls)==2


@pytest.mark.asyncio
@pytest.mark.parametrize("cap",["chat","visualize","deep_solve"])
async def test_first_prompt(teaching, monkeypatch, cap):
    from tests.agents.chat.test_kb_seed_context import _SeedRegistry, _make_pipeline, _run, _ScriptedChatClient, _llm_chunk
    config,source,folder,paths=teaching
    paths.get_settings_file = lambda key: folder.parent / (key + ".json")
    client = _ScriptedChatClient([[_llm_chunk(content="提示 [K1]")]])
    pipeline = _make_pipeline(monkeypatch,_SeedRegistry(),client)
    context = UnifiedContext(session_id="s1",user_message="讲绝对值",knowledge_bases=[folder.name],
        active_capability=None if cap=="chat" else cap,language="zh",
        config_overrides=dict(config,teaching_source=source),metadata={"turn_id":"t1"})
    from deeptutor.services.path_service import PathService
    actual = PathService.get_instance()
    paths.get_workspace_dir=actual.get_workspace_dir
    paths.get_workspace_dir().mkdir(exist_ok=True,parents=True)
    await _run(pipeline,context)
    sent = str(client.calls[0]["messages"])
    assert "先画数轴" in sent and "前置概念" in sent and "[K1]" in sent and "保密内容" not in sent


@pytest.mark.asyncio
@pytest.mark.parametrize("mode",["question","personal_micro_lesson","knowledge_micro_lesson"])
async def test_writer(teaching,monkeypatch,tmp_path,mode):
    from deeptutor.agents.video_lesson import capability,lesson_writer
    from deeptutor.services.llm import config as llm
    config, source, folder, paths = teaching
    paths.get_agent_dir=lambda name:tmp_path/name
    monkeypatch.setattr(llm,"get_llm_config",lambda:SimpleNamespace(model="demo",api_key="",base_url="",api_version="",binding="openai"))
    captured = {}
    class Stop(Exception): pass
    class Writer:
        def __init__(self, **kwargs): pass
        def set_trace_callback(self,*args): pass
        def start_spec(self,**opts):
            captured.update(opts)
            raise Stop()
        start = start_spec
    monkeypatch.setattr(lesson_writer,"LessonWriterAgent",Writer)
    monkeypatch.setattr(capability,"_try_reuse_cache",AsyncMock(return_value=None))
    ctx = UnifiedContext(session_id="video",user_message="讲绝对值",language="zh",
        knowledge_bases=[folder.name],active_capability="video_lesson",
        config_overrides=dict(config,card_id="a",lesson_mode=mode,teaching_source=source))
    with pytest.raises(Stop):
        await capability.VideoLessonCapability()._run_locked(ctx,AsyncMock())
    text=captured["teaching_context"]
    assert ("先画数轴" in text) == (mode!="knowledge_micro_lesson")
    assert ("[M1]" in text) == (mode!="knowledge_micro_lesson")
    if mode=="personal_micro_lesson":
        assert "个人微课" in text and "前置概念" in text


@pytest.mark.asyncio
async def test_error_guidance_is_scoped(teaching):
    config, source, _, _ = teaching
    db = MistakeStore()
    for child, tag in [(config["child_id"], "calculation"), ("another", "misread")]:
        db.add(Mistake(child_id=child, card_id="a", subject="math", error_tags=[tag],
                       question_text="private-" + child))
    plan = await tc.build(dict(config, teaching_source=source), "绝对值", "chat")
    assert "符号和运算顺序" in plan.block
    assert "圈出限制条件" not in plan.block and "private-" not in plan.block


def test_profile_does_not_require_false_history(teaching):
    from deeptutor.capabilities.k12_tutor.block import _child_memory_digest

    config, _, _, _ = teaching
    child = config["child_id"]
    MistakeStore().add(Mistake(child_id=child, question_text="三角形的内角和",
                               error_tags=["concept_confusion"], subject="math"))
    digest = _child_memory_digest(child)
    assert "禁止声称学生之前做错过" in digest
    assert "开头必须" not in digest
