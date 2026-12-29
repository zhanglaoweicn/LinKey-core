"""缺号补读必须并行（2026-12-10）。

背景：整页读题后端实测 2.2 秒读完 9 题，但从 2.2s 走到 3.2s 的那 1 秒
全在 `_fill_missing_qnos`——它逐个缺号串行 await，每缺一个号就多一次
模型往返。缺号是独立事件（各自裁图、各自读），没有先后依赖。

这条测试用「两个缺号各花 0.3 秒」的场景锁住并行：
- 并行 → 总耗时约 0.3 秒；
- 串行 → 总耗时约 0.6 秒。
断言阈值取 0.5 秒，两种实现能明确分开。
"""

from __future__ import annotations

import asyncio
import time

import pytest

from deeptutor.api.routers import homework as hw


class _FakeAgent:
    """只实现 read_single 的读题 agent；记录每次调用的开始时刻。"""

    def __init__(self, delay: float = 0.3) -> None:
        self.delay = delay
        self.starts: list[tuple[str, float]] = []

    async def read_single(self, crop_url, *, grade_band="", subject="", brief="", page_no=""):
        self.starts.append((page_no, time.perf_counter()))
        await asyncio.sleep(self.delay)
        n = int(str(page_no).replace("miss", "") or 0)
        return {"problems": [{"question_text": f"{n}．第 {n} 题题干", "confidence": 0.9}]}


@pytest.fixture()
def patched(monkeypatch):
    monkeypatch.setattr(hw, "_crop_for_focus", lambda url, box: ("file:///fake.png", {"dummy": 1}))
    monkeypatch.setattr(hw, "_img_size", lambda url: (1000, 1000))
    monkeypatch.setattr(hw, "_remap_one", lambda box, geom, size: box)
    return monkeypatch


def _problems() -> list[dict]:
    # 只有 1 和 3，缺 2（2 的上下邻题都在，可以夹出区域）
    return [
        {"id": "p1", "question_text": "1．第一题", "bbox": {"x": 0.1, "y": 0.1, "w": 0.8, "h": 0.2}},
        {"id": "p3", "question_text": "3．第三题", "bbox": {"x": 0.1, "y": 0.5, "w": 0.8, "h": 0.2}},
    ]


def test_two_missing_qnos_are_repaired_concurrently(patched) -> None:
    agent = _FakeAgent(delay=0.3)
    start = time.perf_counter()
    out = asyncio.run(hw._fill_missing_qnos(agent, "file:///page.png", _problems()))
    elapsed = time.perf_counter() - start

    assert len(agent.starts) == 1, f"只缺 1 个号，却发了 {len(agent.starts)} 次补读"
    assert elapsed < 0.5, f"补读耗时 {elapsed:.2f}s，说明仍是串行"
    assert [p["id"] for p in out] == ["p1", "miss2", "p3"]


def test_parallel_calls_overlap_in_time(patched) -> None:
    """两个缺号时，两次 read_single 的发起时刻必须几乎重合。"""

    async def _run():
        agent = _FakeAgent(delay=0.25)
        problems = [
            {"id": "p1", "question_text": "1．一", "bbox": {"x": 0.1, "y": 0.05, "w": 0.8, "h": 0.15}},
            {"id": "p3", "question_text": "3．三", "bbox": {"x": 0.1, "y": 0.40, "w": 0.8, "h": 0.15}},
            {"id": "p5", "question_text": "5．五", "bbox": {"x": 0.1, "y": 0.75, "w": 0.8, "h": 0.15}},
        ]
        await hw._fill_missing_qnos(agent, "file:///page.png", problems)
        return agent

    agent = asyncio.run(_run())
    assert len(agent.starts) == 2, f"应并行补 2 个号，实际 {len(agent.starts)} 次"
    gap = abs(agent.starts[1][1] - agent.starts[0][1])
    assert gap < 0.1, f"两次补读间隔 {gap:.2f}s，说明是一个等一个地串行执行"


def test_failed_repair_does_not_drop_existing_problems(patched) -> None:
    class _Boom(_FakeAgent):
        async def read_single(self, *a, **kw):  # noqa: D401
            raise RuntimeError("provider down")

    before = _problems()
    out = asyncio.run(hw._fill_missing_qnos(_Boom(), "file:///page.png", before))
    assert [p["id"] for p in out] == ["p1", "p3"], "补读失败不能丢掉已有的题"
