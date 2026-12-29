"""渲染后的“只记录”评审不能触发又一轮修复。

几何探测的结论只是记录：渲染前的检查已经用掉了修复预算。曾经没有这个闸门，
探测报“仍有排版问题”就会再跑一次 repair + render，单次动画因此多花几分钟。
"""

from __future__ import annotations

from typing import Any

import pytest

from deeptutor.agents.math_animator.models import RenderResult, VisualReviewResult
from deeptutor.agents.math_animator.retry_manager import CodeRetryManager


class _Renderer:
    def __init__(self) -> None:
        self.calls = 0

    async def render(self, *, code: str, output_mode: str, quality: str) -> RenderResult:
        self.calls += 1
        return RenderResult(output_mode="video")


async def _failing_review(_code: str, _result: Any) -> VisualReviewResult:
    return VisualReviewResult(passed=False, summary="title overlaps the axis label")


@pytest.mark.asyncio
async def test_advisory_review_is_recorded_without_another_repair() -> None:
    repaired: list[int] = []

    async def _repair(_code: str, _error: str, attempt: int):
        repaired.append(attempt)
        raise AssertionError("advisory review must not start a repair round")

    renderer = _Renderer()
    manager = CodeRetryManager(
        renderer=renderer,
        repair_callback=_repair,
        review_callback=_failing_review,
        review_is_advisory=True,
        max_retries=4,
    )

    code, result = await manager.render_with_retries(
        initial_code="print(1)", output_mode="video", quality="low"
    )

    assert code == "print(1)"
    assert repaired == []
    assert renderer.calls == 1, "advisory 评审不得重渲染"
    assert result.visual_review is not None
    assert result.visual_review.passed is False, "警告必须保留，UI 才能提示"


@pytest.mark.asyncio
async def test_vision_review_still_requests_a_repair() -> None:
    repaired: list[int] = []

    async def _repair(_code: str, _error: str, attempt: int):
        repaired.append(attempt)
        return type("_Generated", (), {"code": "print(2)"})()

    renderer = _Renderer()
    manager = CodeRetryManager(
        renderer=renderer,
        repair_callback=_repair,
        review_callback=_failing_review,
        review_is_advisory=False,
        max_retries=4,
    )

    await manager.render_with_retries(initial_code="print(1)", output_mode="video", quality="low")

    assert repaired, "视觉评审失败仍应触发修复"
    assert renderer.calls >= 2
