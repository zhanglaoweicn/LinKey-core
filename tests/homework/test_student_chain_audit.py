"""学生链路审计修复回归（2026-12-09，10 项）。

覆盖：尾题裁剪→整页坐标映射锚点、legacy bbox 无单位归一、视觉门禁文案区分、
kp 锚定放宽、mark-solved 数据污染、归档读改写竞态、mark-verdict 多孩串扰、
读题缓存键通道隔离、三角形内角和大写角别名、MASTER_STREAK 注释一致性。
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import struct
import threading
import time
import zlib
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from deeptutor.api.routers.homework import router


# ── 通用桩件 ────────────────────────────────────────────────────────────────


def _png_bytes(tint: int = 0) -> bytes:
    """最小合法 PNG；tint 改像素颜色——读题缓存按图内容键控。"""

    def chunk(tag: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    raw = b"\x00" + bytes([(tint + 0xF0) & 0xFF, 0x10, 0x20]) + b"\x00" + b"\x00\xff\x00"
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _jpeg_data_url(w: int = 100, h: int = 200) -> str:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    """会话目录与读题缓存逐用例隔离。"""
    from deeptutor.api.routers import homework as hw

    monkeypatch.setattr(hw, "_session_dir", lambda: tmp_path)
    from deeptutor.services.page_read_cache import PageCache
    monkeypatch.setattr(hw, "_PAGE_CACHE", PageCache())


def _client() -> TestClient:
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def _stub_offline(monkeypatch) -> None:
    """桩掉会打真实 LLM 的支路（split_page / read_single）。"""
    import deeptutor.agents.homework_reader as reader_mod

    async def _unavailable(self, *args, **kwargs):
        return {"ok": False, "problems": []}

    monkeypatch.setattr(reader_mod.HomeworkReaderAgent, "split_page", _unavailable)
    monkeypatch.setattr(reader_mod.HomeworkReaderAgent, "read_single", _unavailable)


# ── 1.【P0】尾题裁剪图 → 整页坐标映射锚点 ───────────────────────────────────


def test_tail_y_full_maps_to_crop_origin():
    """映射锚点 = 裁剪原点（lowest_top-60），不再是 lowest_bottom-20 的补偿 hack。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import _tail_y_full

    lowest_top, lowest_bottom = 800.0, 950.0
    crop_frac, y_crop = 0.4, 250.0
    expected = y_crop * crop_frac + (lowest_top - 60)  # = 840.0
    got = _tail_y_full(y_crop, crop_frac, lowest_top)
    assert got == pytest.approx(expected)
    # 旧实现：y/1000*crop_frac*1000 + lowest_bottom - 20 = 1030（越出整页栅格）
    old = y_crop / 1000 * crop_frac * 1000 + lowest_bottom / 1000 * 1000 - 20
    assert got != pytest.approx(old)


def test_split_tail_band_maps_crop_grid_to_full_page(monkeypatch):
    """端到端：裁剪内栅格 bbox 按新锚点映射回整页。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import HomeworkReaderAgent

    payload = {"problems": [
        {"brief": "第5题", "bbox": {"x": 100, "y": 500, "w": 400, "h": 200}},
    ]}

    async def fake_stream(self, **kwargs):
        yield json.dumps(payload)

    monkeypatch.setattr(HomeworkReaderAgent, "stream_llm", fake_stream)
    agent = HomeworkReaderAgent.__new__(HomeworkReaderAgent)
    agent.read_effort = "minimal"
    agent.vision_model = "stub"
    agent.vision_max_tokens = None

    # 整页高 200px，lowest_top=800 → y0=int((0.8-0.06)*200)=148，crop_frac=0.26
    out = asyncio.run(agent._split_tail_band(_jpeg_data_url(100, 200), 800.0, 950.0))
    assert len(out) == 1
    b = out[0]["bbox"]
    assert b["x"] == 100.0 and b["w"] == 400.0 and b["h"] == 200.0
    assert b["y"] == pytest.approx(500 * 0.26 + (800 - 60))


# ── 4.【P1】split_page legacy bbox 无单位归一 ───────────────────────────────


def test_legacy_bbox_grid_normalizes_per_component():
    from deeptutor.agents.homework_reader.homework_reader_agent import _legacy_bbox_grid

    # 0-1 归一化输入 → ×1000
    assert _legacy_bbox_grid({"x": 0.1, "y": 0.2, "w": 0.8, "h": 0.15}) == [100.0, 200.0, 800.0, 150.0]
    # 已是 0-1000 栅格 → 原值
    assert _legacy_bbox_grid({"x": 100, "y": 200, "w": 800, "h": 150}) == [100.0, 200.0, 800.0, 150.0]
    # 混合单位按分量判
    assert _legacy_bbox_grid({"x": 500, "y": 0.3, "w": 300, "h": 0.2}) == [500.0, 300.0, 300.0, 200.0]
    # 非法分量 → None（fail-closed）
    assert _legacy_bbox_grid({"x": "bad", "y": 0.2, "w": 0.8, "h": 0.15}) is None


def test_split_tail_band_normalizes_legacy_bbox(monkeypatch):
    """legacy 0-1 bbox 走 _split_tail_band 时不再被当成栅格透传。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import HomeworkReaderAgent

    payload = {"problems": [
        {"brief": "第6题", "bbox": {"x": 0.1, "y": 0.2, "w": 0.8, "h": 0.15}},
    ]}

    async def fake_stream(self, **kwargs):
        yield json.dumps(payload)

    monkeypatch.setattr(HomeworkReaderAgent, "stream_llm", fake_stream)
    agent = HomeworkReaderAgent.__new__(HomeworkReaderAgent)
    agent.read_effort = "minimal"
    agent.vision_model = "stub"
    agent.vision_max_tokens = None

    out = asyncio.run(agent._split_tail_band(_jpeg_data_url(100, 200), 800.0, 950.0))
    assert len(out) == 1
    b = out[0]["bbox"]
    assert b == {"x": 100.0, "w": 800.0, "h": 150.0, "y": pytest.approx(200 * 0.26 + 740)}


# ── 5.【P1】视觉门禁 no_vision 文案区分 ─────────────────────────────────────


def test_no_vision_result_distinguishes_unconfigured(monkeypatch):
    from deeptutor.agents.homework_reader.homework_reader_agent import (
        no_vision_result,
    )

    # 空 catalog / 无密钥 → "还没有配置 AI 模型"
    for catalog in ({}, None, {"services": {"llm": {"profiles": []}}}):
        r = no_vision_result(catalog)
        assert r["ok"] is False and r["error_kind"] == "no_vision" and r["problems"] == []
        assert r["error"] == "还没有配置 AI 模型。请家长在设置里填写模型服务与密钥后再拍题。"

    # 配了密钥但只有纯文本模型 → 保留"不会看图"话术
    catalog_text_only = {"services": {"llm": {"profiles": [
        {"id": "p1", "api_key": "k", "models": [
            {"id": "m1", "model": "deepseek-chat", "capabilities": {"vision": False}}]},
    ]}}}
    r = no_vision_result(catalog_text_only)
    assert "不会看图" in r["error"] and "还没有配置" not in r["error"]
    assert r["error_kind"] == "no_vision"


def test_vision_gate_message_follows_catalog(monkeypatch):
    """门禁端到端：catalog 决定 no_vision 文案。"""
    from deeptutor.agents.homework_reader import HomeworkReaderAgent

    def _patch_catalog(monkeypatch, catalog):
        monkeypatch.setattr(
            "deeptutor.services.config.model_catalog.ModelCatalogService.get_instance",
            classmethod(lambda cls, path=None: type("S", (), {"load": lambda self: catalog})()),
        )

    agent = HomeworkReaderAgent.__new__(HomeworkReaderAgent)

    _patch_catalog(monkeypatch, {})
    err = agent._vision_gate()
    assert err["error_kind"] == "no_vision"
    assert err["error"].startswith("还没有配置 AI 模型")

    _patch_catalog(monkeypatch, {"services": {"llm": {"profiles": [
        {"id": "p1", "api_key": "k", "models": [
            {"id": "m1", "model": "deepseek-chat", "capabilities": {"vision": False}}]},
    ]}}})
    err = agent._vision_gate()
    assert err["error_kind"] == "no_vision"
    assert "不会看图" in err["error"]

    # 有 vision 模型 → 放行
    _patch_catalog(monkeypatch, {"services": {"llm": {"profiles": [
        {"id": "p1", "api_key": "k", "models": [
            {"id": "m1", "model": "glm-4v-flash", "capabilities": {"vision": True}}]},
    ]}}})
    assert agent._vision_gate() is None


# ── 6.【P1】kp 锚定放宽到 24 字 + 兜底 label 用结构卡标题 ────────────────────


def test_kp_labels_truncated_to_24(monkeypatch):
    from deeptutor.agents.homework_reader.homework_reader_agent import _coerce_problems

    long_label = "二次函数的图象与顶点坐标公式推导"  # 15 字
    out = _coerce_problems([{"question_text": "计算 3+5=?", "kp_labels": [long_label]}])
    assert out[0]["kp_labels"] == [long_label]
    assert out[0]["kp_tags"][0]["label"] == long_label


def test_kp_fallback_label_uses_structure_title(monkeypatch):
    import deeptutor.agents.homework_reader.homework_reader_agent as hra

    hit = SimpleNamespace(structure_id="kp_buoyancy", title="浮力")
    monkeypatch.setattr(hra, "match_structure", lambda text: hit)
    out = hra._coerce_problems([{"question_text": "铁块放进水里为什么向上浮？"}])
    assert out[0]["kp_tags"][0]["label"] == "浮力"
    assert out[0]["kp_tags"][0]["structure_id"] == "kp_buoyancy"


# ── 2.【P0】mark-solved 数据污染 ────────────────────────────────────────────


def test_mark_solved_keeps_kp_tags_dicts_and_solved_kps_strings(tmp_path):
    text = "为什么铁块浮在水面上？"
    (tmp_path / "s1.json").write_text(json.dumps({
        "id": "s1",
        "created_at": time.time(),
        # 历史污染现场：solved_kps 里混着 dict；kp_tags 是合法 dict 列表
        "solved_kps": [{"kp_id": "kp_old", "label": "旧知识点"}, "旧知识点"],
        "reads": [{"n": 1, "problems": [
            {"text": text,
             "kp_tags": [{"kp_id": "kp_1", "structure_id": "kp_1", "label": "浮力"}]},
        ]}],
    }), encoding="utf-8")

    c = _client()
    res = c.post("/api/homework/session/s1/mark-solved",
                 json={"problem_text": text, "kps": ["浮力", "压强"]}).json()
    assert res["ok"] is True

    saved = json.loads((tmp_path / "s1.json").read_text(encoding="utf-8"))
    tags = saved["reads"][0]["problems"][0]["kp_tags"]
    assert all(isinstance(t, dict) for t in tags)
    # "浮力" 已存在（按 label 比对）不重复追加；"压强" 以结构化形态追加
    assert {"kp_id": "kp_1", "structure_id": "kp_1", "label": "浮力"} in tags
    assert {"kp_id": "压强", "structure_id": None, "label": "压强"} in tags

    solved = saved["solved_kps"]
    assert all(isinstance(s, str) for s in solved)
    assert len(solved) == len(set(solved))  # 无重复
    assert "kp_old" in solved and "kp_1" in solved and "压强" in solved
    assert res["solved_kps"] == solved


# ── 3.【P1】_archive_session_read 读改写全程持锁 ────────────────────────────


def test_archive_session_read_holds_lock_during_load_modify_save(tmp_path, monkeypatch):
    from deeptutor.api.routers import homework as hw

    (tmp_path / "s1.json").write_text(json.dumps({
        "id": "s1", "created_at": time.time(), "reads": [],
    }), encoding="utf-8")

    probe = {"locked": None}
    orig_save = hw._save_session

    def spy_save(sess):
        # 持锁时 acquire(blocking=False) 必然失败；未持锁则说明读改写在锁外
        acquired = hw._SESSIONS_LOCK.acquire(blocking=False)
        probe["locked"] = not acquired
        if acquired:
            hw._SESSIONS_LOCK.release()
        return orig_save(sess)

    monkeypatch.setattr(hw, "_save_session", spy_save)
    # 本测试只关心"读改写全程持锁"，档案归属校验不属于被测行为，直接放行
    # （真实 fixture 的 child_id 需要走 profiles.resolve，与锁语义无关）。
    monkeypatch.setattr(hw, "_session_belongs_to", lambda sess, child_id: True)
    n = hw._archive_session_read(
        "s1", "child_a", "primary", "math",
        "data:image/png;base64,AAAA", {"problems": []})
    assert n == 1
    assert probe["locked"] is True


def test_archive_session_read_dedup_still_works(tmp_path):
    """锁内 return 的去重分支行为不变。"""
    from deeptutor.api.routers import homework as hw

    (tmp_path / "s1.json").write_text(json.dumps({
        "id": "s1", "created_at": time.time(), "reads": [],
    }), encoding="utf-8")
    url = "data:image/png;base64,BBBB"
    assert hw._archive_session_read("s1", "", "", "math", url, {"problems": []}) == 1
    assert hw._archive_session_read("s1", "", "", "math", url, {"problems": []}) == 1  # 同图去重


# ── 7.【P1】mark-verdict 判对只清本孩子的错题 ───────────────────────────────


def test_mark_verdict_correct_only_resolves_same_child(monkeypatch, tmp_path):
    from deeptutor.api.routers import homework as hw
    import deeptutor.services.mistakes.store as store_mod

    text = "计算 12+5 的值。"
    (tmp_path / "s-v.json").write_text(json.dumps({
        "id": "s-v", "created_at": time.time(), "child_id": "child_a",
        "reads": [{"n": 1, "problems": [{"text": text}]}],
    }), encoding="utf-8")

    mistake_a = SimpleNamespace(id="m_a", child_id="child_a", question_text=text, status="open")
    mistake_b = SimpleNamespace(id="m_b", child_id="child_b", question_text=text, status="open")
    probe = {"queried_child": None, "resolved": []}

    class FakeStore:
        def list(self, *, child_id=None, **kwargs):
            probe["queried_child"] = child_id
            return [m for m in (mistake_a, mistake_b)
                    if child_id is None or m.child_id == child_id]

        def update(self, m):
            probe["resolved"].append(m.id)

    monkeypatch.setattr(store_mod, "MistakeStore", FakeStore)

    c = _client()
    res = c.post("/api/homework/session/s-v/mark-verdict",
                 json={"problem_text": text, "verdict": "correct"}).json()
    assert res["ok"] is True and res["updated"] == 1
    assert probe["queried_child"] == "child_a"
    assert probe["resolved"] == ["m_a"]  # child_b 的相似题不被置 resolved
    assert mistake_a.status != "open" and mistake_b.status == "open"


# ── 8.【P2】读题缓存键带通道 + 命中浅拷贝 ───────────────────────────────────


def test_read_cache_key_includes_reader_channel(monkeypatch):
    import deeptutor.agents.homework_reader as reader_mod
    import deeptutor.agents.homework_reader.baidu_ocr as baidu_mod

    state = {"channel": "baidu_ocr", "calls": 0}

    async def process(self, image_url, **kwargs):
        state["calls"] += 1
        return {"ok": True, "marks": [], "subject": "math",
                "reader_channel": state["channel"],
                "reader_engine": "paper_cut_edu" if state["channel"] == "baidu_ocr" else "",
                "problems": [{"id": "p1", "question_text": f"题-{state['channel']}", "confidence": 0.9}],
                "image": {"space": "original", "url": None}, "corrected": False}

    monkeypatch.setattr(reader_mod.HomeworkReaderAgent, "process", process)
    _stub_offline(monkeypatch)
    monkeypatch.setattr(baidu_mod, "resolve_reader_channel", lambda: state["channel"])
    monkeypatch.setattr(baidu_mod, "resolve_engine", lambda settings=None: "paper_cut_edu")

    c = _client()
    img = _png_bytes(tint=3)
    r1 = c.post("/api/homework/read",
                files={"file": ("hw.png", img, "image/png")},
                data={"grade_band": "primary_high"}).json()
    assert r1["ok"] is True and r1["reader_channel"] == "baidu_ocr"
    assert state["calls"] == 1

    # 同一张图换通道：缓存键不同 → 必须真读第二次
    state["channel"] = "vision_llm"
    r2 = c.post("/api/homework/read",
                files={"file": ("hw.png", img, "image/png")},
                data={"grade_band": "primary_high"}).json()
    assert r2["ok"] is True and r2["reader_channel"] == "vision_llm"
    assert state["calls"] == 2

    # 同通道重读命中缓存，且命中返回是拷贝——调用方改写不污染缓存
    r3 = c.post("/api/homework/read",
                files={"file": ("hw.png", img, "image/png")},
                data={"grade_band": "primary_high"}).json()
    assert state["calls"] == 2
    r3["subject"] = "hacked"
    r4 = c.post("/api/homework/read",
                files={"file": ("hw.png", img, "image/png")},
                data={"grade_band": "primary_high"}).json()
    assert r4["subject"] == "math"


# ── 9.【P2】三角形内角和大写角别名 ──────────────────────────────────────────


def test_triangle_angle_uppercase_aliases():
    from deeptutor.services.mistakes.knowledge_points import _RULES, canonicalize

    assert "∠A" in _RULES["math"]["三角形内角和"]
    points = canonicalize("math", "如图，在三角形 ABC 中，∠A=50°，∠B=60°，求∠C。")
    assert "三角形内角和" in points


# ── 10.【P2】MASTER_STREAK 与注释一致（3）──────────────────────────────────


def test_master_streak_is_three():
    from deeptutor.services.mistakes import review

    assert review.MASTER_STREAK == 3


def test_two_more_correct_due_reviews_needed_to_resolve():
    """行为验证：连对到第 3 次才毕业（streak 1 → 2 不出队）。"""
    from deeptutor.learning.models import RepetitionState
    from deeptutor.services.mistakes import review
    from deeptutor.services.mistakes.models import MistakeStatus

    class FakeStore:
        def __init__(self, m):
            self.m = m

        def get(self, mistake_id):
            return self.m

        def update(self, m):
            pass

    mistake = SimpleNamespace(
        id="m1", child_id="child_a", question_text="1+1=?", status=MistakeStatus.ACTIVE,
        master_streak=1, needs_review=False, error_tags=[],
        repetition=RepetitionState(next_review_at=time.time() - 3600),
        mastery_probability=0.0, mastery_reason="", mastery_source="rule",
    )
    out = review.record_review_result(FakeStore(mistake), "m1", correct=True)
    assert out["mastered"] is False
    assert out["master_streak"] == 2
    assert mistake.status == "active"  # 旧的 MASTER_STREAK=2 会在此处提前毕业


# ── 11.【模型匹配】视觉模型优先选专职读题配置 ─────────────────────────────────


def test_select_vision_profile_prefers_dedicated_vision_profile():
    """多个 vision:true 配置并存时，优先选名字/ID 专职视觉的（如"智谱视觉（读题）"）。

    真机 2026-12-09：用户把 AgentPlan、DeepSeek 都声明了 vision:true，
    按顺序命中了 DeepSeek（读题质量未验证），而用户明确命名了"智谱视觉（读题）"
    专职读题——选择器应尊重这个意图。
    """
    from deeptutor.agents.homework_reader.homework_reader_agent import select_vision_profile

    catalog = {"services": {"llm": {"profiles": [
        {"id": "p-deepseek", "name": "DeepSeek", "binding": "deepseek", "api_key": "k1", "models": [
            {"id": "m1", "model": "deepseek-flash", "capabilities": {"vision": True}}]},
        {"id": "p-zhipu-vision", "name": "智谱视觉（读题）", "binding": "zhipu",
         "base_url": "https://open.bigmodel.cn/api/paas/v4", "api_key": "k2", "models": [
            {"id": "m2", "model": "glm-4v-flash", "capabilities": {"vision": True}}]},
        {"id": "p-agentplan", "name": "火山方舟 AgentPlan", "binding": "openai", "api_key": "k3", "models": [
            {"id": "m3", "model": "deepseek-v4.1-flash", "capabilities": {"vision": True}}]},
    ]}}}
    prof = select_vision_profile(catalog)
    assert prof is not None
    assert prof["profile_id"] == "p-zhipu-vision"
    assert prof["model"] == "glm-4v-flash"


def test_select_vision_profile_falls_back_to_first_when_no_hint():
    """没有专职命名的配置时保持旧行为：按顺序取第一个 vision:true。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import select_vision_profile

    catalog = {"services": {"llm": {"profiles": [
        {"id": "p-a", "name": "通用A", "api_key": "k1", "models": [
            {"id": "m1", "model": "model-a", "capabilities": {"vision": True}}]},
        {"id": "p-b", "name": "通用B", "api_key": "k2", "models": [
            {"id": "m2", "model": "model-b", "capabilities": {"vision": True}}]},
    ]}}}
    prof = select_vision_profile(catalog)
    assert prof is not None and prof["profile_id"] == "p-a"
