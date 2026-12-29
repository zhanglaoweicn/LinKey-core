"""整卷会话（2026-11-04）：一张完整试卷分多框/多页读题的归组 + 跨区去重。

场景：考完的整卷要完整拍照逐区分析。每次 /homework/read 带 session_id 归组；
会话内按题干 bigram 相似度去重（跨区重叠拍进两框的同一题只算一次）。
"""

from __future__ import annotations

import struct
import zlib

import pytest
from fastapi.testclient import TestClient

from deeptutor.api.routers.homework import router


def _png_bytes(tint: int = 0) -> bytes:
    """最小合法 PNG；tint 改像素颜色——读题缓存按图内容键控，两次读必须不同图。"""

    def chunk(tag: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    raw = b"\x00" + bytes([(tint + 0xF0) & 0xFF, 0x10, 0x20]) + b"\x00" + b"\x00\xff\x00"
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    """读题缓存是模块级 LRU：不隔离的话同图第二次读命中缓存，归组测试失效。"""
    from deeptutor.api.routers import homework as hw

    monkeypatch.setattr(hw, "_session_dir", lambda: tmp_path)
    from deeptutor.services.page_read_cache import PageCache
    monkeypatch.setattr(hw, "_PAGE_CACHE", PageCache())


def _fake_process(pages: list[list[dict]]):
    calls = {"i": 0}

    async def process(self, image_url, **kwargs):
        problems = pages[min(calls["i"], len(pages) - 1)]
        calls["i"] += 1
        return {"ok": True, "problems": problems, "marks": [], "subject": "math",
                "image": {"space": "original", "url": None}, "corrected": False}

    return process, calls


def _client() -> TestClient:
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def _stub_offline(monkeypatch) -> None:
    """把会打真实 LLM 的支路桩掉（2026-12-04）。

    `_do_read` 在 process 之后还会调 `split_page`（题框精修）与
    `read_single`（缺号重读）——只桩 process 时这两个会在无网/无 Key 的
    环境里挂到超时，测试变成"跑不完"而不是"失败"。桩成不可用即走
    "精修失败退回原框"的分支，正好是线上降级路径。
    """
    import deeptutor.agents.homework_reader as reader_mod

    async def _unavailable(self, *args, **kwargs):
        return {"ok": False, "problems": []}

    monkeypatch.setattr(reader_mod.HomeworkReaderAgent, "split_page", _unavailable)
    monkeypatch.setattr(reader_mod.HomeworkReaderAgent, "read_single", _unavailable)


def test_session_grouping_and_cross_region_dedupe(monkeypatch):
    process, calls = _fake_process([
        [{"id": "p1", "question_text": "一袋大米重 3/4 千克，吃了 1/3，还剩多少千克？", "confidence": 0.9},
         {"id": "p2", "question_text": "一个长方形长 8 厘米、宽 5 厘米，周长是多少？", "confidence": 0.9}],
        # 第二区与第一区重叠：第 2 题重复出现（题干相同），另有新题
        [{"id": "p2", "question_text": "一个长方形长 8 厘米、宽 5 厘米，周长是多少？", "confidence": 0.9},
         {"id": "p3", "question_text": "小明 3 分钟走 180 米，每分钟走多少米？", "confidence": 0.9}],
    ])
    import deeptutor.agents.homework_reader as reader_mod

    monkeypatch.setattr(reader_mod.HomeworkReaderAgent, "process", process)
    _stub_offline(monkeypatch)

    c = _client()
    sid = c.post("/api/homework/session").json()["session_id"]

    for i in range(2):
        res = c.post("/api/homework/read",
                     files={"file": ("hw.png", _png_bytes(tint=i), "image/png")},
                     data={"session_id": sid, "grade_band": "primary_high"})
        assert res.json()["ok"] is True
    assert calls["i"] == 2  # 两张不同图，都必须真读（不能命中缓存）

    got = c.get(f"/api/homework/session/{sid}").json()
    assert got["ok"] and got["reads"] == 2
    # 跨区重叠的第 2 题被去重：2+2 → 3
    assert got["problem_count"] == 3

    fin = c.delete(f"/api/homework/session/{sid}").json()
    assert fin["ok"] and fin["problem_count"] == 3
    # V10.1：完成 = 标记 finished（原卷档案保留），会话不再删除
    fin_get = c.get(f"/api/homework/session/{sid}").json()
    assert fin_get["ok"] is True and fin_get["finished"] is True


def test_same_page_parallel_questions_are_kept():
    """页内同模板不同数字的小题不能被 0.62 相似度吞掉（2026-11-25）。"""
    from deeptutor.api.routers.homework import _session_merged

    merged = _session_merged({
        "reads": [{
            "n": 1,
            "problems": [
                {"text": "已知函数 f(x)=x^2+2x+1，求 f(3) 的值。"},
                {"text": "已知函数 f(x)=x^2+2x+1，求 f(5) 的值。"},
            ],
        }],
    })
    assert [p["text"] for p in merged] == [
        "已知函数 f(x)=x^2+2x+1，求 f(3) 的值。",
        "已知函数 f(x)=x^2+2x+1，求 f(5) 的值。",
    ]


def test_cross_page_parallel_questions_are_kept():
    """跨页去重也要认数字差异：不同小问不是重叠拍摄。"""
    from deeptutor.api.routers.homework import _session_merged

    merged = _session_merged({
        "reads": [
            {"n": 1, "problems": [{"text": "如图，在三角形 ABC 中，AB=3，AC=4，求 BC。"}]},
            {"n": 2, "problems": [{"text": "如图，在三角形 ABC 中，AB=5，AC=6，求 BC。"}]},
        ],
    })
    assert len(merged) == 2


def test_cross_page_same_question_is_still_deduped():
    """真正重叠拍到的同一道题仍按页间去重。"""
    from deeptutor.api.routers.homework import _session_merged

    text = "一个长方形长 8 厘米、宽 5 厘米，周长是多少？"
    merged = _session_merged({
        "reads": [
            {"n": 1, "problems": [{"text": text}]},
            {"n": 2, "problems": [{"text": text}]},
        ],
    })
    assert len(merged) == 1


def test_session_merge_orders_by_page_number():
    """并行读题完成顺序不等于卷面页序；合并结果按页号排。"""
    from deeptutor.api.routers.homework import _session_merged

    merged = _session_merged({
        "reads": [
            {"n": 2, "problems": [{"text": "第二页第 1 题：计算 7+8。"}]},
            {"n": 1, "problems": [{"text": "第一页第 1 题：计算 3+4。"}]},
        ],
    })
    assert [p["read"] for p in merged] == [1, 2]


def test_session_ttl_uses_last_activity():
    """30 天保留期按最后打开/写入算，老卷子第 29 天打开不会被创建时间清掉。"""
    import time as _time

    from deeptutor.api.routers.homework import (
        _SESSION_TTL_S,
        _session_expired,
    )

    now = _time.time()
    old_created = now - _SESSION_TTL_S - 86400
    assert _session_expired({"created_at": old_created}) is True
    assert _session_expired({
        "created_at": old_created,
        "last_accessed_at": now - 3600,
    }) is False


def test_source_page_id_read_prefix_selects_correct_page(tmp_path):
    """多页收题：`sid:read_1` 必须取第 1 页，不能回退到最后一页。"""
    import base64
    import json
    import time as _time

    from deeptutor.api.routers.homework import _session_page_image

    import io

    from PIL import Image

    def data_url(red: int) -> str:
        buf = io.BytesIO()
        Image.new("RGB", (20, 30), (red, 10, 20)).save(buf, "PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

    (tmp_path / "s1.json").write_text(json.dumps({
        "id": "s1",
        "created_at": _time.time(),
        "reads": [
            {"n": 1, "image": data_url(240), "problems": []},
            {"n": 2, "image": data_url(24), "problems": []},
        ],
    }), encoding="utf-8")

    first = _session_page_image("s1:read_1")
    second = _session_page_image("s1:read_2")
    assert first is not None and first.getpixel((0, 0))[0] == 240
    assert second is not None and second.getpixel((0, 0))[0] == 24
    # 显式页号不存在时返回 None，而不是偷偷换最后一页
    assert _session_page_image("s1:read_9") is None


def test_edit_problem_bbox_updates_only_target_page(tmp_path):
    """手动调框只改目标页，且 0-1 输入落盘为 0-1000。"""
    import json
    import time as _time

    text = "计算 1+1 的值。"
    (tmp_path / "s-edit.json").write_text(json.dumps({
        "id": "s-edit",
        "created_at": _time.time(),
        "reads": [
            {"n": 1, "problems": [{"text": text, "bbox": None}]},
            {"n": 2, "problems": [{"text": text, "bbox": None}]},
        ],
    }), encoding="utf-8")

    c = _client()
    res = c.post("/api/homework/session/s-edit/edit-problem", json={
        "problem_text": text,
        "page_n": 2,
        "bbox": [0.1, 0.2, 0.3, 0.4],
    }).json()
    assert res["ok"] is True and res["updated"] == 1

    saved = json.loads((tmp_path / "s-edit.json").read_text(encoding="utf-8"))
    assert saved["reads"][0]["problems"][0]["bbox"] is None
    assert saved["reads"][1]["problems"][0]["bbox"] == [100, 200, 300, 400]


def test_read_without_session_still_works(monkeypatch):
    process, _ = _fake_process([
        [{"id": "p1", "question_text": "计算 12+5", "confidence": 0.9}],
    ])
    import deeptutor.agents.homework_reader as reader_mod

    monkeypatch.setattr(reader_mod.HomeworkReaderAgent, "process", process)
    _stub_offline(monkeypatch)

    c = _client()
    res = c.post("/api/homework/read",
                 files={"file": ("hw.png", _png_bytes(tint=9), "image/png")},
                 data={"grade_band": "primary_high"}).json()
    assert res["ok"] is True and len(res["problems"]) == 1
