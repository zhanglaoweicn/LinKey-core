"""渲染预算：模板场景只探测、不修复；同一份代码的探测结论只算一次。

2026-12-10 实测（磁场方向题，turn_1796904943777）：整条动画 199 秒里，
`code_retry` 占 180.3 秒 —— 模板代码 0.0 秒就生成好了，却被渲染前的布局
探测判为"文字与自己重叠"（探测把同时挂在 scene 根节点和 VGroup 里的同一个
mobject 收集了两遍），于是 3 轮 (探测 14-16s + 推理模型修复 25-47s) 全跑满，
最后仍在第 4 轮把被"判错"的代码渲染出去。修复后的代码依旧带着同样 4 个
"问题"，说明这三轮一分钱没买到。
"""

from __future__ import annotations

from typing import Any

import pytest

from deeptutor.agents.math_animator import layout_probe, pipeline as pipeline_module
from deeptutor.agents.math_animator.models import RenderResult, VisualReviewResult
from deeptutor.agents.math_animator.pipeline import MathAnimatorPipeline
from deeptutor.agents.math_animator.request_config import MathAnimatorRequestConfig


class _FakeRenderService:
    instances: list["_FakeRenderService"] = []

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.calls = 0
        _FakeRenderService.instances.append(self)

    async def render(self, *, code: str, output_mode: str, quality: str) -> RenderResult:
        self.calls += 1
        return RenderResult(output_mode=output_mode)


def _build_pipeline() -> MathAnimatorPipeline:
    return MathAnimatorPipeline(api_key=None, base_url=None, api_version=None, language="zh")


def _fail_repair(pipeline: MathAnimatorPipeline) -> None:
    async def _repair(**_kwargs: Any):
        raise AssertionError("模板场景不该交给修复模型重写")

    pipeline.repair_agent = type("_NoRepair", (), {"repair": staticmethod(_repair)})()


@pytest.mark.asyncio
async def test_template_scene_records_layout_issue_without_repair(monkeypatch) -> None:
    _FakeRenderService.instances.clear()
    monkeypatch.setattr(pipeline_module, "ManimRenderService", _FakeRenderService)
    probe_calls: list[str] = []

    async def _failing_probe(code: str) -> VisualReviewResult:
        probe_calls.append(code)
        return VisualReviewResult(passed=False, summary="text overlaps text")

    monkeypatch.setattr(layout_probe, "geometry_review", _failing_probe)

    pl = _build_pipeline()
    _fail_repair(pl)

    _code, result = await pl.run_render(
        turn_id="t1",
        user_input="磁场方向",
        request_config=MathAnimatorRequestConfig(output_mode="video"),
        initial_code="class Lesson(Scene): ...",
        template_scene=True,
    )

    # 渲染照常发生，修复一次都没有
    assert _FakeRenderService.instances[0].calls == 1
    assert result.retry_attempts == 0
    # 问题记录在结果里（给 UI 提示），且带上了"修复轮次耗尽"的说明
    assert result.visual_review is not None and not result.visual_review.passed
    assert "Layout issues remain" in result.visual_review.summary
    # 探测只跑了一次：渲染后复用同一份结论
    assert len(probe_calls) == 1


@pytest.mark.asyncio
async def test_probe_result_is_reused_after_render(monkeypatch) -> None:
    _FakeRenderService.instances.clear()
    monkeypatch.setattr(pipeline_module, "ManimRenderService", _FakeRenderService)
    probe_calls: list[str] = []

    async def _passing_probe(code: str) -> VisualReviewResult:
        probe_calls.append(code)
        return VisualReviewResult(passed=True, summary="ok")

    monkeypatch.setattr(layout_probe, "geometry_review", _passing_probe)

    pl = _build_pipeline()
    _code, result = await pl.run_render(
        turn_id="t2",
        user_input="等比数列",
        request_config=MathAnimatorRequestConfig(output_mode="video"),
        initial_code="class Lesson(Scene): ...",
        template_scene=False,
    )

    assert _FakeRenderService.instances[0].calls == 1
    assert result.visual_review is not None and result.visual_review.passed
    # 渲染前探一次，渲染后不再跑第二遍（省 18 秒）
    assert len(probe_calls) == 1
