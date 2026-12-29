"""T3.1/T3.2 验收：读题结果规范化、路由行为（agent 桩测）。"""

from __future__ import annotations

import base64
import io

import pytest
from fastapi.testclient import TestClient

from deeptutor.agents.homework_reader.homework_reader_agent import (
    MARK_HINT_KEYS,
    _coerce_marks,
    _coerce_problems,
)


# ---- _coerce_problems 规范化 ---------------------------------------------------

@pytest.fixture(autouse=True)
def _clear_read_cache(monkeypatch):
    """读题缓存是模块级 LRU：同图不同用例会互相命中，断言"agent 有没有被调"
    的用例（默认值/转发）会因此拿到别人缓存的响应而静默跳过 process。"""
    from deeptutor.api.routers import homework as hw

    from deeptutor.services.page_read_cache import PageCache
    monkeypatch.setattr(hw, "_PAGE_CACHE", PageCache())

def test_coerce_drops_empty_and_non_dict():
    raw = [{"question_text": "3+5=?", "bbox": [0.1, 0.1, 0.5, 0.3], "confidence": 0.9},
           {"question_text": ""}, "not-a-dict", None]
    out = _coerce_problems(raw)
    assert len(out) == 1
    assert out[0]["question_text"] == "3+5=?"


def test_coerce_bbox_validation():
    """bbox 契约：入参可能是 xyxy 数组，出参一律归一化 xywh [x, y, w, h]。"""
    out = _coerce_problems([
        {"question_text": "A", "bbox": [0.1, 0.1, 0.5, 0.3]},       # xyxy → xywh
        {"question_text": "B", "bbox": "bad"},                       # 非数组 → None
        {"question_text": "C"},                                      # 缺失 → None
        {"question_text": "D", "bbox": [0.1, 0.1, 0.1, 0.1]},        # 退化成一个点 → None
    ])
    # [0.1,0.1,0.5,0.3] 按左上+右下读：x=0.1 y=0.1，w=0.4 h=0.2
    assert [p["bbox"] for p in out] == [[0.1, 0.1, 0.4, 0.2], None, None, None]


def test_coerce_bbox_slightly_over_frame_is_clamped():
    """轻微越界是模型抖动（1.02/1.2），夹进图内而不是整条判死。"""
    out = _coerce_problems([
        {"question_text": "A", "bbox": [0.1, 0.1, 1.2, 0.3]},
        {"question_text": "B", "bbox": {"x": 900, "y": 950, "w": 300, "h": 200}},
    ])
    for p in out:
        b = p["bbox"]
        assert b is not None
        assert b[0] + b[2] <= 1.0 + 1e-9
        assert b[1] + b[3] <= 1.0 + 1e-9


def test_coerce_bbox_accepts_object_form():
    """模型侧当前 prompt 要求对象形 + 0-1000 栅格；归一化值也要能被接受。"""
    out = _coerce_problems([
        {"question_text": "A", "bbox": {"x": 100, "y": 200, "w": 800, "h": 150}},
        {"question_text": "B", "bbox": {"x": 0.1, "y": 0.2, "w": 0.8, "h": 0.15}},
        {"question_text": "C", "answer_bbox": {"x": 420, "y": 380, "w": 180, "h": 90}},
    ])
    assert out[0]["bbox"] == [0.1, 0.2, 0.8, 0.15]
    assert out[1]["bbox"] == [0.1, 0.2, 0.8, 0.15]
    assert out[2]["answer_bbox"] == [0.42, 0.38, 0.18, 0.09]
    assert out[2]["bbox"] is None


def test_coerce_bbox_clamped_into_frame():
    """越界框夹进图内而不是整条丢弃 —— 差一点点不该判死。"""
    out = _coerce_problems([{"question_text": "A", "bbox": {"x": 900, "y": 950, "w": 300, "h": 200}}])
    assert out[0]["bbox"] == [0.9, 0.95, 0.1, 0.05]


def test_coerce_ids_are_unique():
    """同页 id 必须唯一，否则前端 key 撞车、草稿互串。"""
    out = _coerce_problems([
        {"question_text": "A", "id": "Page-1"},
        {"question_text": "B", "id": "Page-1"},
        {"question_text": "C"},
    ])
    ids = [p["id"] for p in out]
    assert len(ids) == len(set(ids))
    assert ids[0] == "page-1"


# ---- _coerce_marks 图注收口（fail-closed）---------------------------------------

def test_marks_hint_key_closed_set():
    """不在闭集里的 hint_key 整条丢弃：宁可没圈，也不能画出没有话的圈。"""
    kept = _coerce_marks([
        {"type": "circle", "bbox": {"x": 455, "y": 395, "w": 90, "h": 70}, "hint_key": "align_columns"},
        {"type": "box", "bbox": [0.1, 0.2, 0.2, 0.26], "hint_key": "made_up_key"},
        {"type": "star", "bbox": [0.1, 0.2, 0.2, 0.26], "hint_key": "check_unit"},
        {"type": "box", "bbox": None, "hint_key": "check_unit"},
        "not-a-dict",
    ])
    assert len(kept) == 1
    assert kept[0]["hint_key"] == "align_columns"
    assert kept[0]["bbox"] == [0.455, 0.395, 0.09, 0.07]


def test_marks_hint_key_parity_with_frontend():
    """前端闭集必须与后端**一字不差**，否则一整类标注会单边失效。

    这里原来断言的是 ``len(MARK_HINT_KEYS) == 11`` —— 它只证明"没人改过个数"，
    不证明"两边一致"。真正的失败模式是：后端加了一个键、前端没加，
    模型照新 prompt 输出该键，后端放行、前端 `coerceMark` 丢掉，
    于是**只有那一类标注永远不出现**，而且日志里一条错误都没有。
    """
    from pathlib import Path
    import re

    frontend = (
        Path(__file__).resolve().parents[2]
        / "vendor" / "DeepTutor" / "web" / "components" / "kid" / "fetch-json.ts"
    )
    if not frontend.exists():
        pytest.skip("前端源码不在本工作树（vendor/ 未初始化）")

    source = frontend.read_text(encoding="utf-8")
    match = re.search(r"MARK_HINT_KEYS\s*=\s*\[(.*?)\]", source, re.S)
    assert match, "fetch-json.ts 里找不到 MARK_HINT_KEYS 数组"
    fe_keys = set(re.findall(r"'([a-z_]+)'", match.group(1)))
    assert fe_keys == set(MARK_HINT_KEYS), (
        f"前后端 hint_key 闭集不一致：仅后端有 {set(MARK_HINT_KEYS) - fe_keys}，"
        f"仅前端有 {fe_keys - set(MARK_HINT_KEYS)}"
    )


def test_marks_label_truncated():
    kept = _coerce_marks([{
        "type": "underline",
        "bbox": [0.1, 0.2, 0.2, 0.02],
        "hint_key": "check_unit",
        "label": "这一行是不是忘了写单位呢",
    }])
    assert len(kept[0]["label"]) <= 24


def test_coerce_confidence_clamped():
    out = _coerce_problems([
        {"question_text": "A", "confidence": 2.5},
        {"question_text": "B", "confidence": "oops"},
        {"question_text": "C"},
    ])
    assert [p["confidence"] for p in out] == [1.0, 0.5, 0.5]


def test_coerce_defaults_latex_and_answer():
    """无数学式的题 latex 为空是合法值（2026-11-03 输出瘦身：
    与题干重复的 latex 让纯文字页输出翻倍）。"""
    out = _coerce_problems([{"question_text": "3+5=?"}])
    assert out[0]["question_latex"] == ""
    assert out[0]["answer_text"] == ""


# ---- 路由（agent 桩测）----------------------------------------------------------

@pytest.fixture()
def client(monkeypatch, tmp_path):
    # BaseAgent 需要 agents.yaml（DEEPTUTOR_HOME 下）；用仓库的 data-home
    data_home = tmp_path / "data-home"
    src = __import__("pathlib").Path(__file__).resolve().parents[2] / "data-home" / "data" / "user" / "settings"
    (data_home / "data" / "user" / "settings").mkdir(parents=True)
    for f in ("agents.yaml", "model_catalog.json", "interface.json", "main.yaml"):
        if (src / f).exists():
            (data_home / "data" / "user" / "settings" / f).write_bytes((src / f).read_bytes())
    monkeypatch.setenv("DEEPTUTOR_HOME", str(data_home))
    # agent 桩：不调真实 LLM
    async def fake_process(self, image_base64, hint_text="", session_id="default", **kwargs):
        return {"ok": True, "problems": [{
            "question_text": "小明有12颗糖，给了同学5颗，还剩几颗？",
            "question_latex": "12 - 5 = ?",
            "answer_text": "7",
            "bbox": [0.1, 0.2, 0.9, 0.4],
            "confidence": 0.92,
        }], "raw": {}}

    monkeypatch.setattr(
        "deeptutor.api.routers.homework.HomeworkReaderAgent.process", fake_process
    )
    # 同 test_homework_session：process 之后的 split_page / read_single 会打真实
    # LLM，桩掉才有无网环境可跑的确定性（走"精修失败退回原框"的线上降级路径）。
    async def fake_unavailable(self, *args, **kwargs):
        return {"ok": False, "problems": []}

    monkeypatch.setattr(
        "deeptutor.api.routers.homework.HomeworkReaderAgent.split_page", fake_unavailable
    )
    monkeypatch.setattr(
        "deeptutor.api.routers.homework.HomeworkReaderAgent.read_single", fake_unavailable
    )
    from deeptutor.api.routers.homework import router as homework_router
    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(homework_router, prefix="/api")
    return TestClient(app)


def _png_bytes() -> bytes:
    # 1x1 白色 PNG
    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4//8/AwAI/AL+"
        "hc2rNAAAAABJRU5ErkJggg=="
    )


def test_read_with_multipart_file(client):
    r = client.post("/api/homework/read",
                    files={"file": ("hw.png", _png_bytes(), "image/png")},
                    data={"hint": "小学二年级数学"})
    d = r.json()
    assert d["ok"] is True
    assert d["problems"][0]["question_text"].startswith("小明有12颗糖")
    assert d["problems"][0]["bbox"] == [0.1, 0.2, 0.9, 0.4]


def test_read_with_base64(client):
    b64 = base64.b64encode(_png_bytes()).decode()
    r = client.post("/api/homework/read", data={"image_base64": b64})
    assert r.json()["ok"] is True


def test_read_rejects_unsupported_type(client):
    r = client.post("/api/homework/read",
                    files={"file": ("x.txt", b"hello", "text/plain")})
    assert r.json()["ok"] is False
    assert "unsupported" in r.json()["error"]


def test_read_requires_image(client):
    r = client.post("/api/homework/read")
    assert r.json() == {"ok": False, "error": "missing image"}


# ---- 学科：模型判，不让孩子选 ------------------------------------------------

def test_coerce_subject_closed_set():
    from deeptutor.agents.homework_reader.homework_reader_agent import _coerce_subject

    assert _coerce_subject("Physics") == "physics"
    assert _coerce_subject("化学") == "other"          # 中文不在闭集里 → 不是猜，是退回
    assert _coerce_subject("", fallback="chinese") == "chinese"
    assert _coerce_subject("nonsense", fallback="") == "other"


def test_read_route_forwards_band_and_subject(client, monkeypatch):
    """学段/学科先验必须真的传进 agent —— 传丢了这个维度就只剩字号。

    这里用记录器而不是返回值：路由层只是转发，`_coerce_subject` 的兜底逻辑
    在 agent 里，桩一挡就测不到了。断言的是"路由有没有把它递下去"。
    """
    seen: dict[str, str] = {}

    async def recording_process(self, image_base64, hint_text="", session_id="default", **kwargs):
        seen.update(kwargs)
        return {"ok": True, "problems": [{"question_text": "题干", "bbox": None,
                                          "answer_bbox": None, "confidence": 0.9}],
                "marks": [], "subject": "physics", "raw": {}}

    monkeypatch.setattr(
        "deeptutor.api.routers.homework.HomeworkReaderAgent.process", recording_process
    )
    r = client.post(
        "/api/homework/read",
        files={"file": ("hw.png", _png_bytes(), "image/png")},
        data={"grade_band": "senior_high", "subject": ""},
    )
    assert r.json()["ok"] is True
    assert seen == {"grade_band": "senior_high", "subject": "", "focus_box": None}


def test_read_route_defaults_are_empty_not_primary_math(client, monkeypatch):
    """不给先验时是空串，不是 ``primary_high``/``math``。

    默认值比空值更糟：空值让 prompt 退回"按图上难度判断"，默认值会让一份高中物理卷
    被按小学算术的读法处理，而且**没有任何地方看得出这是默认值**。

    注意别把"档案学段回退"当成默认值：`_do_read` 在请求空串时会按家庭档案补
    ``grade_band``（2026-11-16 学段贯通）。这里要验的是**路由层没有硬塞常量**，
    所以把档案回退桩掉，只看路由传下去的值。
    """
    seen: dict[str, str] = {}
    monkeypatch.setattr(
        "deeptutor.services.profiles.grade_band_for", lambda *a, **k: ""
    )

    async def recording_process(self, image_base64, hint_text="", session_id="default", **kwargs):
        seen.update(kwargs)
        return {"ok": True, "problems": [{"question_text": "题干", "bbox": None,
                                          "answer_bbox": None, "confidence": 0.9}],
                "marks": [], "subject": "other", "raw": {}}

    monkeypatch.setattr(
        "deeptutor.api.routers.homework.HomeworkReaderAgent.process", recording_process
    )
    client.post("/api/homework/read",
                files={"file": ("hw.png", _png_bytes(), "image/png")})
    assert seen == {"grade_band": "", "subject": "", "focus_box": None}


# ---- _coerce_diagram 图形讲解 spec 白名单（T5.3 管线）-------------------------

from deeptutor.agents.homework_reader.homework_reader_agent import _coerce_diagram


def test_coerce_diagram_keeps_closed_kinds():
    ok = {"kind": "bar", "rows": [{"label": "整袋", "segments": [{"count": 1}]}]}
    assert _coerce_diagram(ok) == ok
    assert _coerce_diagram({"kind": "scene3d", "points": [], "edges": []}) == {
        "kind": "scene3d", "points": [], "edges": []
    }


def test_coerce_diagram_drops_unknown_kind_and_non_dict():
    assert _coerce_diagram({"kind": "free-draw"}) is None
    assert _coerce_diagram("bar") is None
    assert _coerce_diagram(None) is None
    assert _coerce_diagram(42) is None


def test_coerce_diagram_drops_oversized_spec():
    """超限 spec 整体丢弃：宁可没有图，不画失控的图。"""
    import json as _json
    big = {"kind": "bar", "rows": [{"label": "x" * 7000, "segments": []}]}
    assert len(_json.dumps(big, ensure_ascii=False)) > 6000
    assert _coerce_diagram(big) is None


# ---- 三视图：不塞无法校验的手写 3D --------------------------------------------

_SCENE3D_MIN = {
    "kind": "scene3d",
    "points": [{"id": "A", "at": [0, 0, 0]}, {"id": "B", "at": [1, 0, 0]}],
    "edges": [{"from": "A", "to": "B"}],
}


def test_coerce_drops_scene3d_for_three_view_problem():
    """三视图题的 3D 重建没有投影对齐校验；俯视图可能与原题不一致，宁可不画。"""
    out = _coerce_problems([{
        "question_text": "由小正方体组成的几何体的左视图和俯视图如图所示",
        "visualization": "scene3d",
        "diagram": _SCENE3D_MIN,
    }])
    assert len(out) == 1
    assert "diagram" not in out[0]
    assert out[0]["visualization"] == "none"


def test_coerce_keeps_scene3d_for_regular_solid():
    """普通立体几何没有三视图约束，scene3d 仍保留。"""
    out = _coerce_problems([{
        "question_text": "正方体 ABCD-A1B1C1D1 中，求体对角线 AC1 的长",
        "visualization": "scene3d",
        "diagram": _SCENE3D_MIN,
    }])
    assert out[0]["diagram"]["kind"] == "scene3d"
    assert out[0]["visualization"] == "scene3d"


# ---- 模型未配置的可读响应（真机教训：误报成"没找到题"误导重拍）----------------

from fastapi.testclient import TestClient as _TC

from deeptutor.api.routers.homework import router as _hw_router


def test_read_route_reports_model_unconfigured_readably(client, monkeypatch):
    """模型未配置时必须返回带 'Model not configured' 的 error，前端才能区分
    "系统没就位"与"这页没题"——后者会引导孩子无限重拍。"""

    async def unconfigured(self, image_url, hint_text="", session_id="default", **kwargs):
        raise ValueError(
            "Model not configured for agent homework_reader_agent. "
            "Please activate a model in Settings > Catalog."
        )

    # 读题缓存同键命中会掩盖未配置错误——测试前清缓存
    from deeptutor.services.page_read_cache import PageCache
    monkeypatch.setattr("deeptutor.api.routers.homework._PAGE_CACHE", PageCache())
    monkeypatch.setattr(
        "deeptutor.api.routers.homework.HomeworkReaderAgent.process", unconfigured
    )
    resp = client.post(
        "/api/homework/read",
        files={"file": ("hw.png", _png_bytes(), "image/png")},
    )
    body = resp.json()
    assert resp.status_code == 200
    assert body["ok"] is False
    assert "Model not configured" in body["error"]


# ---- visualization 路由声明（2026-11-03：模型声明优先，正则兜底）----------------


def test_coerce_problems_carries_visualization_declaration():
    raw = [
        {"question_text": "正方体棱长为2", "visualization": "scene3d", "bbox": None, "answer_bbox": None},
        {"question_text": "计算 12+5", "visualization": "none", "bbox": None, "answer_bbox": None},
        {"question_text": "乱写的值", "visualization": "banana", "bbox": None, "answer_bbox": None},
    ]
    out = _coerce_problems(raw)
    assert out[0]["visualization"] == "scene3d"
    assert out[1]["visualization"] == "none"
    # 闭集外 → 收敛为 none（fail-closed）
    assert out[2]["visualization"] == "none"


def test_supplement_targets_declaration_without_regex_hit():
    """模型声明 scene3d 但题面没有正则关键词（如"多面体表面涂色"）→ 仍补生成。"""
    from deeptutor.agents.homework_reader import homework_reader_agent as mod

    class _Agent:
        logger = type("L", (), {"warning": staticmethod(lambda *a, **k: None),
                                "info": staticmethod(lambda *a, **k: None)})()
        vision_model = None
        vision_max_tokens = None
        read_effort = None

        def get_model(self):
            return "fake-model"

        @staticmethod
        def _verify_scene3d(spec):
            return 1, 1, []  # 假校验：一次全过（重试逻辑另有专项）

        async def stream_llm(self, **kwargs):
            spec = ('{"kind":"scene3d","points":[{"id":"A","at":[0,0,0]},{"id":"B","at":[2,0,0]},'
                    '{"id":"C","at":[0,2,0]},{"id":"D","at":[0,0,2]}],'
                    '"edges":[{"from":"A","to":"B"},{"from":"A","to":"C"},{"from":"A","to":"D"}],"faces":[]}')
            yield spec

    agent = _Agent()
    problems = [{"id": "p1", "question_text": "多面体的表面涂色问题", "visualization": "scene3d"}]
    agent_supplement(mod, agent, problems)
    assert problems[0]["diagram"]["kind"] == "scene3d"


def test_supplement_skips_when_no_declaration_and_no_regex_hit():
    from deeptutor.agents.homework_reader import homework_reader_agent as mod

    calls: list[str] = []

    class _Agent:
        logger = type("L", (), {"warning": staticmethod(lambda *a, **k: None),
                                "info": staticmethod(lambda *a, **k: None)})()

        async def stream_llm(self, **kwargs):
            calls.append("called")
            yield "{}"

    agent = _Agent()
    problems = [{"id": "p1", "question_text": "计算 12+5", "visualization": "none"}]
    agent_supplement(mod, agent, problems)
    assert calls == []


import asyncio as _asyncio


def agent_supplement(mod, agent, problems):
    """驱动 HomeworkReaderAgent._supplement_scene3d（不构造完整 agent 实例）。"""

    async def _run():
        await mod.HomeworkReaderAgent._supplement_scene3d(agent, problems)

    _asyncio.run(_run())


# ---- focus_box：裁切双输入（2026-11-04）---------------------------------------

def _box(x, y, w, h):
    return {"x": x, "y": y, "w": w, "h": h}


def test_parse_focus_box_accepts_valid_and_clamps():
    from deeptutor.api.routers.homework import _parse_focus_box

    assert _parse_focus_box('{"x":0.1,"y":0.2,"w":0.3,"h":0.4}') == _box(0.1, 0.2, 0.3, 0.4)
    # 越界夹到 0–1，不静默失败
    got = _parse_focus_box('{"x":-0.5,"y":0,"w":2,"h":0.5}')
    assert got == _box(0.0, 0.0, 1.0, 0.5)


def test_parse_focus_box_rejects_garbage_without_raising():
    from deeptutor.api.routers.homework import _parse_focus_box

    for raw in ("", "  ", "not json", "[]", '{"x":0.1}', '{"x":"a","y":0,"w":1,"h":1}',
                '{"x":0,"y":0,"w":0,"h":0}'):
        assert _parse_focus_box(raw) is None


def test_parse_focus_box_ignores_full_page_box():
    """几乎等于整页的框没有信息量，按整页处理（不额外污染 prompt）。"""
    from deeptutor.api.routers.homework import _parse_focus_box

    assert _parse_focus_box('{"x":0,"y":0,"w":1,"h":1}') is None


def test_keep_problems_in_box_keeps_overlapping_only():
    from deeptutor.agents.homework_reader.homework_reader_agent import _keep_problems_in_box

    class _L:
        def info(self, *a, **k):
            pass

    problems = [
        {"id": "p1", "bbox": [0.05, 0.05, 0.30, 0.10]},   # 完全在框内
        {"id": "p2", "bbox": [0.05, 0.70, 0.30, 0.10]},   # 框外
    ]
    kept = _keep_problems_in_box(problems, _box(0.02, 0.02, 0.40, 0.20), _L())
    assert [p["id"] for p in kept] == ["p1"]


def test_keep_problems_in_box_fails_open():
    """框与所有题框都不相交时保留全部 —— 清空是最坏结果。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import _keep_problems_in_box

    class _L:
        def info(self, *a, **k):
            pass

    problems = [
        {"id": "p1", "bbox": [0.05, 0.70, 0.30, 0.10]},
        {"id": "p2", "bbox": [0.05, 0.85, 0.30, 0.10]},
    ]
    kept = _keep_problems_in_box(problems, _box(0.02, 0.02, 0.10, 0.05), _L())
    assert len(kept) == 2


def test_keep_problems_in_box_skips_when_bbox_missing():
    """题框缺失时无从判，不猜、不删。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import _keep_problems_in_box

    class _L:
        def info(self, *a, **k):
            pass

    problems = [{"id": "p1", "bbox": None}, {"id": "p2", "bbox": [0.9, 0.9, 0.05, 0.05]}]
    kept = _keep_problems_in_box(problems, _box(0.0, 0.0, 0.2, 0.2), _L())
    assert len(kept) == 2


def test_focus_box_prompt_states_conditions_outside_must_be_read():
    """prompt 必须同时说"只看框内"和"框外条件要补齐"，只写前者会产出残题。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import _focus_box_prompt

    text = _focus_box_prompt(_box(0.1, 0.2, 0.3, 0.4))
    assert "只为这块区域里的题输出" in text
    assert "框外不是无关内容" in text
    assert "整页" in text


def test_safe_truncate_step_short_untouched():
    """未超限的步骤一个字都不动。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import _safe_truncate_step

    step = r"移项构造｜由 $\vec{OP}=\frac{1}{6}\vec{OA}$，两边减 $\vec{OC}$"
    assert _safe_truncate_step(step) == step


def test_safe_truncate_step_never_splits_math_segment():
    """截点落在未闭合 $ 区间内 → 回退到该 $ 开头截断，绝不把公式切一半（真机 2026-11-07）。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import _safe_truncate_step

    step = (
        r"移项构造｜由 $\vec{OP}=\frac{1}{6}\vec{OA}+\frac{1}{3}\vec{OB}+\frac{1}{2}\vec{OC}$，"
        r"两边减 $\vec{OC}$，得 $\vec{OP}-\vec{OC}=\frac{1}{6}(\vec{OA}+\vec{OB}+\vec{OC})-\vec{OC}$"
    )
    cut = _safe_truncate_step(step)
    assert len(cut) <= 120
    assert cut.count("$") % 2 == 0  # $ 必须成对
    assert "\frac{1}{6}(\vec" not in cut  # 残缺公式不上屏
    assert cut.endswith("，得")  # 悬空连接词保留（比源码裸奔体面）


def test_safe_truncate_step_even_cut_keeps_complete_math():
    """截点没落在数学段里 → 直接截断即可。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import _safe_truncate_step

    step = "验系数和｜计算 " + "很" * 130
    cut = _safe_truncate_step(step)
    assert len(cut) == 120
    assert cut.startswith("验系数和｜计算")


# ── 视觉能力门禁（2026-11-08，声明驱动）────────────────────────────────────
# 读题执行者 = model_catalog 里声明 capabilities.vision:true 的模型条目（分工：
# 辅导/批改用主模型，读图不挤占）；一个声明都没有 → no_vision 结构化错误。


def test_vision_gate_blocks_when_no_vision_declared(monkeypatch):
    """配置里没有任何 vision:true 声明 → no_vision，不发模型调用。"""
    import asyncio
    import logging

    from deeptutor.agents.homework_reader import HomeworkReaderAgent
    from deeptutor.agents.homework_reader.homework_reader_agent import select_vision_profile

    monkeypatch.setattr(
        "deeptutor.services.config.model_catalog.ModelCatalogService.get_instance",
        classmethod(lambda cls, path=None: type("S", (), {"load": lambda self: {"services": {"llm": {"profiles": [
            {"id": "p1", "api_key": "k", "models": [{"id": "m1", "model": "deepseek-chat", "capabilities": {"vision": False}}]}
        ]}}}})()),
    )
    agent = HomeworkReaderAgent.__new__(HomeworkReaderAgent)
    agent.logger = logging.getLogger("test")
    monkeypatch.setattr(agent, "_vision_gate", lambda: None)  # 门禁本身单独测
    # select 直接断言
    assert select_vision_profile({"services": {"llm": {"profiles": []}}}) is None

    # process 层：无视觉声明 → 门禁返回结构化错误且不调模型
    async def boom(*a, **k):
        raise AssertionError("不应发起模型调用")

    monkeypatch.setattr(HomeworkReaderAgent, "_analyze", boom)
    agent2 = HomeworkReaderAgent.__new__(HomeworkReaderAgent)
    agent2.logger = logging.getLogger("test")
    monkeypatch.setattr(HomeworkReaderAgent, "_vision_gate", lambda self: {"ok": False, "error_kind": "no_vision", "error": "x"})
    result = asyncio.run(agent2.process("aGVsbG8="))
    assert result["error_kind"] == "no_vision"


def test_select_vision_profile_picks_declared_model():
    """有 vision:true 且带 key 的条目 → 选中并带出凭据与 binding。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import select_vision_profile

    catalog = {"services": {"llm": {"profiles": [
        {"id": "p1", "binding": "deepseek", "api_key": "k1", "models": [
            {"id": "m1", "model": "deepseek-chat", "capabilities": {"vision": False}}]},
        {"id": "p2", "binding": "zhipu", "base_url": "https://open.bigmodel.cn/api/paas/v4",
         "api_key": "k2", "models": [
            {"id": "m2", "model": "glm-4v-flash", "capabilities": {"vision": True, "reasoning": False}}]},
    ]}}}
    prof = select_vision_profile(catalog)
    assert prof is not None
    assert prof["model"] == "glm-4v-flash"
    assert prof["binding"] == "zhipu"
    assert prof["api_key"] == "k2"


def test_vision_gate_passes_when_vision_available(monkeypatch):
    """有视觉声明 → gate 放行（None）。"""
    from deeptutor.agents.homework_reader import HomeworkReaderAgent
    import deeptutor.agents.homework_reader.homework_reader_agent as hra

    monkeypatch.setattr(hra, "select_vision_profile", lambda catalog=None: {"model": "glm-4v-flash"})
    agent = HomeworkReaderAgent.__new__(HomeworkReaderAgent)
    assert agent._vision_gate() is None


def test_pdf_pages_endpoint(tmp_path, monkeypatch):
    """演示需求对齐：PDF 作业 → 逐页 JPEG 进读题流（多页关联管线复用）。"""
    import asyncio
    import pymupdf
    from deeptutor.api.routers.homework import pdf_to_pages

    pdf_path = tmp_path / "hw.pdf"
    doc = pymupdf.open()
    for i in range(2):
        page = doc.new_page()
        page.insert_text((72, 100), f"page {i+1}")
    doc.save(str(pdf_path))
    doc.close()

    class FakeUpload:
        content_type = "application/pdf"

        async def read(self):
            return pdf_path.read_bytes()

    result = asyncio.run(pdf_to_pages(FakeUpload(), dpi=120))
    assert result["ok"] is True and result["total"] == 2
    assert len(result["pages"]) == 2
    assert result["pages"][0]["data_url"].startswith("data:image/jpeg;base64,")


def test_long_pdf_import_by_original_page_numbers():
    import asyncio
    import pymupdf
    from deeptutor.api.routers.homework import pdf_to_pages

    with pymupdf.open() as doc:
        for n in range(14):
            doc.new_page(width=150 + n, height=240)
        data = doc.tobytes()

    class Upload:
        content_type = "application/pdf"

        async def read(self):
            return data

    def render(first=None, last=None):
        return asyncio.run(pdf_to_pages(Upload(), dpi=96, start_page=first, end_page=last))

    prompt = render()
    assert not prompt["ok"] and prompt["total"] == 14
    assert len(render(1, 12)["pages"]) == 12
    assert [p["page"] for p in render(13, 14)["pages"]] == [13, 14]
    for first, last in [(0, 2), (1, 13), (14, 13), (14, 15)]:
        assert not render(first, last)["ok"]


def test_pdf_pages_rejects_non_pdf_and_overlong(tmp_path):
    from deeptutor.api.routers.homework import pdf_to_pages

    class FakeUpload:
        def __init__(self, ctype):
            self.content_type = ctype

        async def read(self):
            return b"whatever"

    import asyncio
    r1 = asyncio.run(pdf_to_pages(FakeUpload("image/jpeg")))
    assert r1["ok"] is False and "仅支持 PDF" in r1["error"]


# ---- _step_text：题目级 steps 的 JSON 污染净化（真机 2026-11-10 第 6 题）--------

from deeptutor.agents.homework_reader.homework_reader_agent import _step_text


def test_step_text_dict_takes_claim_only():
    d = {"claim": "连接底对角线表示AC", "view": {"yaw": -60, "pitch": 20}, "focus": ["A", "B"]}
    assert _step_text(d) == "连接底对角线表示AC"


def test_step_text_stringified_json_extracts_claim():
    s = "{'claim': '展开模长平方', 'view': {'yaw': -60, 'pitch': 20}, 'focus': ['A', 'C']}"
    assert _step_text(s) == "展开模长平方"


def test_step_text_plain_step_passthrough():
    assert _step_text("化斜截式｜由 √3y=−x+5 得 k=−√3/3") == "化斜截式｜由 √3y=−x+5 得 k=−√3/3"


def test_step_text_junk_without_claim_is_dropped():
    assert _step_text("{'view': {'yaw': -60, 'pitch': 20}}") == ""
    assert _step_text("") == ""
