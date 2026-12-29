from __future__ import annotations

import asyncio

import pytest

from deeptutor.agents.math_animator.models import GeneratedCode, RenderResult, VisualReviewResult
from deeptutor.agents.math_animator.renderer import ManimRenderError
from deeptutor.agents.math_animator.retry_manager import CodeRetryManager


class _FakeRenderer:
    def __init__(self) -> None:
        self.calls = 0

    async def render(self, *, code: str, output_mode: str, quality: str) -> RenderResult:
        self.calls += 1
        if self.calls == 1:
            raise ManimRenderError("first render failed")
        return RenderResult(output_mode=output_mode, artifacts=[], quality=quality)


@pytest.mark.asyncio
async def test_retry_manager_emits_status_and_recovers() -> None:
    renderer = _FakeRenderer()
    status_messages: list[str] = []

    async def _on_status(message: str) -> None:
        status_messages.append(message)

    async def _repair_callback(code: str, error_message: str, attempt: int) -> GeneratedCode:
        assert "failed" in error_message
        assert attempt == 1
        return GeneratedCode(code=code + "\n# repaired", rationale="patched")

    manager = CodeRetryManager(
        renderer=renderer,
        repair_callback=_repair_callback,
        on_status=_on_status,
        max_retries=2,
    )

    final_code, result = await manager.render_with_retries(
        initial_code="from manim import *",
        output_mode="video",
        quality="medium",
    )

    assert final_code.endswith("# repaired")
    assert result.retry_attempts == 1
    assert status_messages == [
        "Starting render attempt 1/3.",
        "Generating repaired code for retry #1.",
        "Retry #1 code generated. Re-rendering now.",
        "Starting render attempt 2/3.",
    ]


@pytest.mark.asyncio
async def test_retry_manager_times_out_repair() -> None:
    class _AlwaysFailRenderer:
        async def render(self, *, code: str, output_mode: str, quality: str) -> RenderResult:
            raise ManimRenderError("render failed")

    async def _slow_repair(_code: str, _error_message: str, _attempt: int) -> GeneratedCode:
        await asyncio.sleep(0.05)
        return GeneratedCode(code="pass", rationale="slow")

    manager = CodeRetryManager(
        renderer=_AlwaysFailRenderer(),
        repair_callback=_slow_repair,
        max_retries=1,
        repair_timeout_seconds=0.01,
    )

    with pytest.raises(ManimRenderError, match="timed out"):
        await manager.render_with_retries(
            initial_code="from manim import *",
            output_mode="video",
            quality="medium",
        )


@pytest.mark.asyncio
async def test_retry_manager_retries_on_visual_review_failure() -> None:
    class _PassRenderer:
        def __init__(self) -> None:
            self.calls = 0

        async def render(self, *, code: str, output_mode: str, quality: str) -> RenderResult:
            self.calls += 1
            return RenderResult(output_mode=output_mode, artifacts=[], quality=quality)

    renderer = _PassRenderer()
    review_calls = 0

    async def _review_callback(code: str, _render_result: RenderResult) -> VisualReviewResult:
        nonlocal review_calls
        review_calls += 1
        if review_calls == 1:
            assert "# repaired" not in code
            return VisualReviewResult(
                passed=False,
                summary="Labels overlap with the triangle edges.",
                suggested_fix="Move labels outward and increase spacing.",
                reviewed_frames=3,
            )
        assert code.endswith("# repaired")
        return VisualReviewResult(
            passed=True,
            summary="Visuals are clear.",
            reviewed_frames=3,
        )

    async def _repair_callback(code: str, error_message: str, attempt: int) -> GeneratedCode:
        assert "Visual review failed" in error_message
        assert "Move labels outward" in error_message
        assert attempt == 1
        return GeneratedCode(code=code + "\n# repaired", rationale="layout fix")

    manager = CodeRetryManager(
        renderer=renderer,
        repair_callback=_repair_callback,
        review_callback=_review_callback,
        max_retries=2,
    )

    final_code, result = await manager.render_with_retries(
        initial_code="from manim import *",
        output_mode="video",
        quality="medium",
    )

    assert review_calls == 2
    assert renderer.calls == 2
    assert final_code.endswith("# repaired")
    assert result.visual_review is not None
    assert result.visual_review.passed is True
    assert result.retry_attempts == 1


@pytest.mark.asyncio
async def test_retry_manager_returns_best_effort_result_when_visual_review_still_fails() -> None:
    class _PassRenderer:
        async def render(self, *, code: str, output_mode: str, quality: str) -> RenderResult:
            return RenderResult(output_mode=output_mode, artifacts=[], quality=quality)

    status_messages: list[str] = []

    async def _on_status(message: str) -> None:
        status_messages.append(message)

    async def _review_callback(_code: str, _render_result: RenderResult) -> VisualReviewResult:
        return VisualReviewResult(
            passed=False,
            summary="Camera framing still cuts off labels.",
            suggested_fix="Zoom out and keep labels inside frame.",
            reviewed_frames=3,
        )

    async def _repair_callback(code: str, _error_message: str, _attempt: int) -> GeneratedCode:
        return GeneratedCode(code=code + "\n# repaired", rationale="frame fix")

    manager = CodeRetryManager(
        renderer=_PassRenderer(),
        repair_callback=_repair_callback,
        review_callback=_review_callback,
        on_status=_on_status,
        max_retries=1,
    )

    final_code, result = await manager.render_with_retries(
        initial_code="from manim import *",
        output_mode="video",
        quality="medium",
    )

    assert final_code.endswith("# repaired")
    assert result.visual_review is not None
    assert result.visual_review.passed is False
    assert result.visual_review.summary == "Camera framing still cuts off labels."
    assert result.retry_attempts == 1
    assert status_messages[-1] == (
        "Visual review still found issues after all retries. Returning the best available result with a warning."
    )


@pytest.mark.asyncio
async def test_visual_review_timeout_respects_retry_limit() -> None:
    class Renderer:
        async def render(self, *, code, output_mode, quality):
            return RenderResult(output_mode=output_mode, quality=quality)

    review_calls = 0
    repair_calls = 0

    async def slow_review(code, result):
        nonlocal review_calls
        review_calls += 1
        await asyncio.sleep(1)

    async def repair(code, error, attempt):
        nonlocal repair_calls
        repair_calls += 1
        assert "Visual quality review timed out" in error
        return GeneratedCode(code=code)

    manager = CodeRetryManager(
        renderer=Renderer(),
        repair_callback=repair,
        review_callback=slow_review,
        review_timeout_seconds=0.01,
        max_retries=1,
    )
    with pytest.raises(ManimRenderError, match="Visual quality review timed out"):
        await manager.render_with_retries(
            initial_code="pass", output_mode="video", quality="medium"
        )
    assert review_calls == 2
    assert repair_calls == 1


@pytest.mark.asyncio
async def test_unavailable_review_is_not_recorded_as_passed():
    class Renderer:
        async def render(self, **kwargs):
            return RenderResult(output_mode="video", quality="low")

    async def repair(*args):
        raise AssertionError("unavailable review is not a layout failure")

    async def review(*args):
        return None

    manager = CodeRetryManager(renderer=Renderer(), repair_callback=repair, review_callback=review)
    _, result = await manager.render_with_retries(
        initial_code="scene", output_mode="video", quality="low"
    )
    assert result.visual_review is None


@pytest.mark.asyncio
async def test_geometry_probe_error_is_unavailable(monkeypatch):
    from deeptutor.agents.math_animator import layout_probe

    def fake_run(cmd, cwd, timeout):
        raise RuntimeError("boom")

    monkeypatch.setattr(layout_probe, "_run_probe_subprocess", fake_run)
    assert await layout_probe.geometry_review("class Demo(Scene): pass") is None


@pytest.mark.asyncio
async def test_geometry_probe_timeout_returns_none(monkeypatch):
    from deeptutor.agents.math_animator import layout_probe

    def fake_run(cmd, cwd, timeout):
        import time

        time.sleep(30)

    monkeypatch.setattr(layout_probe, "_run_probe_subprocess", fake_run)
    monkeypatch.setattr(layout_probe, "PROBE_TIMEOUT_S", 0.05)
    assert await layout_probe.geometry_review("class Demo(Scene): pass") is None


@pytest.mark.asyncio
async def test_geometry_probe_nonzero_returncode_is_unavailable(monkeypatch):
    from deeptutor.agents.math_animator import layout_probe

    def fake_run(cmd, cwd, timeout):
        return (1, b'{"issues": []}')

    monkeypatch.setattr(layout_probe, "_run_probe_subprocess", fake_run)
    assert await layout_probe.geometry_review("class Demo(Scene): pass") is None


@pytest.mark.asyncio
async def test_geometry_probe_detects_issues(monkeypatch):
    from deeptutor.agents.math_animator import layout_probe

    def fake_run(cmd, cwd, timeout):
        return (0, b'{"issues": ["text \\"x\\" overlaps text \\"y\\" at (1,2)"]}')

    monkeypatch.setattr(layout_probe, "_run_probe_subprocess", fake_run)
    result = await layout_probe.geometry_review("class Demo(Scene): pass")
    assert result is not None
    assert result.passed is False
    assert "overlaps" in result.summary


@pytest.mark.asyncio
async def test_geometry_probe_passes_when_no_issues(monkeypatch):
    from deeptutor.agents.math_animator import layout_probe

    def fake_run(cmd, cwd, timeout):
        return (0, b'{"issues": []}')

    monkeypatch.setattr(layout_probe, "_run_probe_subprocess", fake_run)
    result = await layout_probe.geometry_review("class Demo(Scene): pass")
    assert result is not None
    assert result.passed is True


@pytest.mark.asyncio
async def test_geometry_probe_subprocess_reaps_on_timeout(monkeypatch, tmp_path):
    """_run_probe_subprocess 超时后必须收割子进程（用真实 python 子进程验证）。"""
    import sys

    from deeptutor.agents.math_animator import layout_probe

    cmd = [sys.executable, "-c", "import time; time.sleep(30)"]
    returncode, stdout = layout_probe._run_probe_subprocess(cmd, str(tmp_path), timeout=0.5)
    assert returncode is not None
    assert stdout == b""


@pytest.mark.asyncio
async def test_geometry_probe_timeout_preserves_rendered_video(monkeypatch):
    from deeptutor.agents.math_animator import layout_probe

    class Renderer:
        async def render(self, **kwargs):
            return RenderResult(output_mode="video", quality="low")

    async def repair(*args):
        raise AssertionError("An unavailable advisory check must not repair a valid render")

    async def review(code, result):
        return await layout_probe.geometry_review(code)

    def fake_run(cmd, cwd, timeout):
        # 模拟布局检查超时：返回空 stdout + 非零返回码（不可用）。
        return (1, b"")

    monkeypatch.setattr(layout_probe, "_run_probe_subprocess", fake_run)

    manager = CodeRetryManager(
        renderer=Renderer(), repair_callback=repair, review_callback=review, max_retries=0
    )
    _, result = await manager.render_with_retries(
        initial_code="class Demo(Scene): pass", output_mode="video", quality="low"
    )
    # 不可用的布局检查（返回 None）不应触发修复，也不应被记为失败。
    assert result.visual_review is None
    assert result.retry_attempts == 0
