"""Regression tests for duration standard, chapters, illustrations, kgraph, KB context, and QA."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[5]
VIDEO = Path(__file__).resolve().parents[3] / "deeptutor" / "agents" / "video_lesson"


def test_duration_standard_is_unified_at_one_to_three_minutes():
    from deeptutor.agents.video_lesson.lesson_spec import MAX_SCENES, PROMPT_SCENE_RANGE

    assert PROMPT_SCENE_RANGE == (6, 10)
    assert MAX_SCENES == 12
    zh = (VIDEO / "prompts" / "zh" / "scene_spec.md").read_text(encoding="utf-8")
    en = (VIDEO / "prompts" / "en" / "scene_spec.md").read_text(encoding="utf-8")
    assert "6–10 幕" in zh and "90–180 秒" in zh and "3–6 幕" not in zh
    assert "6–10 scenes" in en and "90–180 seconds" in en and "3–6 scenes" not in en
    pregen = (ROOT / "scripts" / "build_builtin_lessons.py").read_text(encoding="utf-8")
    assert "1-3 分钟" in pregen and "90–180 秒" in pregen
    assert "3-5 分钟" not in pregen


def test_build_scenes_become_chapters_and_meta_persists_them(tmp_path):
    from deeptutor.agents.video_lesson.capability import _chapters_from_build
    from deeptutor.agents.video_lesson.meta import write_meta

    scenes = [
        {"index": 0, "heading": "开场：先看条件", "start": 0, "duration": 120},
        {"index": 1, "heading": "关键一步", "start": 120, "duration": 300},
        {"index": 2, "heading": "", "start": 420, "duration": 180},
    ]
    chapters = _chapters_from_build(scenes)
    assert [c["index"] for c in chapters] == [1, 2, 3]
    assert chapters[0]["start_s"] == 0 and chapters[1]["start_s"] == 4
    assert chapters[1]["frame"] == 120 and chapters[2]["title"] == "第 3 幕"

    meta_path = tmp_path / "meta.json"
    write_meta(
        meta_path,
        title="测试",
        question="q",
        subject="math",
        duration_s=24,
        language="zh",
        chapters=chapters,
        card_id="math-001",
        card_version="sha256:abc",
        lesson_mode="knowledge_micro_lesson",
        citations=[{"source_id": "M1", "kb_name": "教材库", "title": "资料", "snippet": "片段"}],
    )
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    assert data["chapters"] == chapters
    assert data["card_version"] == "sha256:abc"
    assert data["citations"][0]["source_id"] == "M1"


def test_backend_prefers_real_meta_chapters_over_summary():
    from deeptutor.api.routers.homework import _lesson_chapters

    meta_chapters = [
        {"index": 1, "title": "开场", "start_s": 0, "frame": 0},
        {"index": 2, "title": "推理", "start_s": 12, "frame": 360},
    ]
    got = _lesson_chapters("会被切开的摘要。第二段。", 60, meta_chapters)
    assert [c["title"] for c in got] == ["开场", "推理"]
    assert got[1]["frame"] == 360
    # Legacy lessons without chapters keep working through the summary fallback.
    legacy = _lesson_chapters("第一步；第二步", 60, None)
    assert len(legacy) == 2


def test_has_picture_requests_covers_labeled_base_and_ignores_ref():
    from deeptutor.agents.video_lesson.illustrate import has_picture_requests

    labeled = {"scenes": [{"blocks": [
        {"type": "labeled", "base": {"prompt": "植物细胞"}, "parts": []}
    ]}]}
    ref = {"scenes": [{"blocks": [
        {"type": "labeled", "base": {"ref": "question_figure"}, "parts": []}
    ]}]}
    illustration = {"scenes": [{"blocks": [
        {"type": "illustration", "prompt": "细胞"}
    ]}]}
    assert has_picture_requests(labeled) is True
    assert has_picture_requests(illustration) is True
    assert has_picture_requests(ref) is False


def test_fill_illustrations_rejects_image_failing_visual_qa():
    from deeptutor.agents.video_lesson.illustrate import fill_illustrations
    from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    async def generate(prompt: str, **kwargs):
        return [(png, "image/png")]

    async def reject(data: bytes, mime: str, prompt: str):
        return False, "画面与要求无关"

    spec = normalize_lesson_spec({
        "title": "t", "summary": "s",
        "narration": [{"id": "s1", "text": "第一句。"}],
        "scenes": [{"voice": "s1", "frames": 180, "blocks": [
            {"type": "illustration", "prompt": "植物细胞"}
        ]}],
    }).spec
    assert spec is not None
    codes = [item["code"] for item in asyncio.run(
        fill_illustrations(spec, generate=generate, validate=reject)
    )]
    assert spec["scenes"][0]["blocks"] == []
    assert "illustration-dropped" in codes


def test_image_qa_parses_rejection_and_fails_open_on_unavailable():
    from deeptutor.agents.video_lesson.image_qa import assess_generated_image

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    async def reject(prompt, **kwargs):
        return '{"ok": false, "reason": "主体缺失"}'

    async def accept(prompt, **kwargs):
        return '{"ok": true, "reason": "符合要求"}'

    ok, reason = asyncio.run(assess_generated_image(png, "image/png", "植物细胞", complete=reject))
    assert ok is False and "主体缺失" in reason
    ok, _ = asyncio.run(assess_generated_image(png, "image/png", "植物细胞", complete=accept))
    assert ok is True

    async def boom(prompt, **kwargs):
        raise RuntimeError("provider down")

    ok, _ = asyncio.run(assess_generated_image(png, "image/png", "植物细胞", complete=boom))
    assert ok is True


def test_prerequisite_context_contains_prior_and_followup_links():
    from deeptutor.services.knowledge_cards.runtime_context import prerequisite_lesson_block

    block = prerequisite_lesson_block("math-003", language="zh")
    assert "先修知识回顾" in block and "math-001" in block
    assert "后续知识承接" in block
    later = prerequisite_lesson_block("math-001", language="zh")
    assert "后续知识承接" in later and "math-003" in later


def test_kb_context_is_optional_bounded_and_cited(monkeypatch):
    from deeptutor.agents.video_lesson import kb_context

    class Ctx:
        active_capability = "video_lesson"
        knowledge_bases = ["教材库"]
        config_overrides = {}

    assert kb_context.enabled(Ctx()) is True
    Ctx.config_overrides = {"video_lesson_kb": False}
    assert kb_context.enabled(Ctx()) is False
    Ctx.config_overrides = {"lesson_mode": "knowledge_micro_lesson"}
    assert kb_context.enabled(Ctx()) is False

    async def fake_search(*args, **kwargs):
        return {
            "sources": [{"title": "方程复习笔记", "content": "移项要变号，合并同类项。"}],
            "provider": "fake",
        }

    monkeypatch.setattr("deeptutor.tools.rag_tool.rag_search", fake_search)
    result = asyncio.run(kb_context.retrieve_kb_context("解方程", ["教材库"]))
    assert result["citations"][0]["source_id"] == "M1"
    assert "[M1]" in result["block"]
    assert "以知识卡" in result["block"]


def test_cache_fingerprint_changes_with_salt_and_figure():
    from deeptutor.agents.video_lesson.capability import _fingerprint

    base = _fingerprint("题", "zh", "m")
    assert base != _fingerprint("题", "zh", "m", salt="kb:abc")
    assert base != _fingerprint("题", "zh", "m", figure_hash="fig")


def test_upload_catalog_state_tracks_published_and_engine(tmp_path):
    import importlib.util

    path = ROOT / "scripts" / "upload_lesson_bundles.py"
    spec = importlib.util.spec_from_file_location("upload_lesson_bundles_test", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    (tmp_path / "catalog.json").write_text(json.dumps({
        "lessons": [{"lesson_id": "a:standard", "version": 1, "lesson_key": "k",
                     "status": "draft", "published": False, "uploaded": False}],
        "engines": [{"engine_version": "engine-1", "uploaded": False}],
    }), encoding="utf-8")
    plan = {"objects": [
        {"key": "lessons/a_standard/v1/x/manifest.json", "lesson_id": "a:standard", "version": 1},
        {"key": "engine/engine-1/engine.js"},
    ]}
    mod.update_catalog_upload_state(
        tmp_path,
        plan,
        [
            {"key": "lessons/a_standard/v1/x/manifest.json", "status": "uploaded"},
            {"key": "engine/engine-1/engine.js", "status": "uploaded"},
        ],
        backend="cloudbase",
    )
    data = json.loads((tmp_path / "catalog.json").read_text(encoding="utf-8"))
    lesson = data["lessons"][0]
    assert lesson["uploaded"] is True and lesson["published"] is True
    assert lesson["status"] == "published"
    assert data["engines"][0]["uploaded"] is True


def test_similar_normalized_cache_is_not_reused_for_different_numbers(tmp_path):
    import asyncio
    from deeptutor.agents.video_lesson import capability
    from deeptutor.services.path_service import PathService

    service = PathService(workspace_root=tmp_path / "data")
    base = service.get_agent_dir("video_lesson") / "turn-1"
    base.mkdir(parents=True, exist_ok=True)
    key = capability._normalized_fingerprint("计算 3 + 5", "zh", "m")
    cached = capability._cache_dir(service, key)
    cached.mkdir(parents=True, exist_ok=True)
    (cached / "lesson.html").write_text("<html>旧同型题</html>", encoding="utf-8")
    (cached / "meta.json").write_text('{"title": "旧"}', encoding="utf-8")
    result = asyncio.run(
        capability._try_reuse_cache("计算 7 + 9", "zh", "m", service, base, None, None, None)
    )
    assert result is None


def test_video_lesson_config_accepts_pipeline_control_keys():
    from deeptutor.runtime.request_contracts import validate_capability_config

    cleaned = validate_capability_config(
        "video_lesson",
        {
            "lesson_mode": "knowledge_micro_lesson",
            "card_id": "math-003",
            "card_version": "sha256:abc123",
            "cache_salt": "deadbeef",
            "video_lesson_kb": False,
            "k12_tutor": True,
        },
    )
    assert cleaned["lesson_mode"] == "knowledge_micro_lesson"
    assert cleaned["card_id"] == "math-003"
    assert cleaned["card_version"] == "sha256:abc123"
    assert cleaned["cache_salt"] == "deadbeef"
    assert cleaned["video_lesson_kb"] is False
    assert cleaned["k12_tutor"] is True
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        validate_capability_config("video_lesson", {"unknown_key": 1})
