"""Retry loop for render-fix-regenerate workflow."""

from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

from .error_analysis import build_localized_repair_context
from .models import GeneratedCode, RetryAttempt, VisualReviewResult
from .renderer import ManimRenderError, ManimRenderService


def _visual_review_error_text(review_result: VisualReviewResult) -> str:
    summary = review_result.summary or "Detected overlap or readability issues."
    text = "Visual review failed: " + summary
    if review_result.suggested_fix:
        text += f" Suggested fix: {review_result.suggested_fix}"
    improvements = list(getattr(review_result, "improvements", None) or [])
    if improvements:
        lines: list[str] = []
        for item in improvements[:4]:
            problem = str(item.problem or "").strip()
            change = str(item.suggested_change or "").strip()
            where: list[str] = []
            if item.line_number:
                where.append(f"line {item.line_number}")
            if item.object_affected:
                where.append(f"object {item.object_affected!r}")
            location = f" ({', '.join(where)})" if where else ""
            detail = problem
            if change:
                detail = f"{detail} -> {change}" if detail else change
            if detail:
                lines.append(f"- {detail}{location}")
        if lines:
            text += "\nStructured visual improvements:\n" + "\n".join(lines)
    return text


def _is_non_retriable_environment_error(message: str) -> bool:
    lowered = (message or "").lower()
    return (
        "no such file or directory: 'latex'" in lowered
        or 'no such file or directory: "latex"' in lowered
        or "latex could not be found" in lowered
    )


class CodeRetryManager:
    def __init__(
        self,
        *,
        renderer: ManimRenderService,
        repair_callback: Callable[[str, str, int], Awaitable[GeneratedCode]],
        review_callback: Callable[[str, object], Awaitable[VisualReviewResult | None]]
        | None = None,
        on_retry: Callable[[RetryAttempt], Awaitable[None]] | None = None,
        on_status: Callable[[str], Awaitable[None]] | None = None,
        max_retries: int = 4,
        repair_timeout_seconds: float = 180.0,
        review_timeout_seconds: float = 120.0,
        review_is_advisory: bool = False,
    ) -> None:
        self.renderer = renderer
        self.repair_callback = repair_callback
        self.review_callback = review_callback
        self.on_retry = on_retry
        self.on_status = on_status
        # 渲染后的“只记录”评审必须保持 passed=False 让警告可见，但不能因此
        # 再起一轮修复——渲染前的几何探测已经用完了修复预算。
        self.review_is_advisory = review_is_advisory
        self.max_retries = max_retries
        self.repair_timeout_seconds = repair_timeout_seconds
        self.review_timeout_seconds = review_timeout_seconds

    async def render_with_retries(
        self,
        *,
        initial_code: str,
        output_mode: str,
        quality: str,
    ):
        code = initial_code
        retry_history: list[RetryAttempt] = []

        for attempt in range(self.max_retries + 1):
            try:
                if self.on_status is not None:
                    await self.on_status(
                        f"Starting render attempt {attempt + 1}/{self.max_retries + 1}."
                    )
                render_result = await self.renderer.render(
                    code=code,
                    output_mode=output_mode,
                    quality=quality,
                )
                if self.review_callback is not None:
                    if self.on_status is not None:
                        await self.on_status(
                            "Reviewing rendered visuals for overlap, readability, and framing."
                        )
                    try:
                        review_result = await asyncio.wait_for(
                            self.review_callback(code, render_result),
                            timeout=self.review_timeout_seconds,
                        )
                    except asyncio.TimeoutError as timeout_exc:
                        raise ManimRenderError(
                            f"Visual quality review timed out after {int(self.review_timeout_seconds)}s."
                        ) from timeout_exc
                    render_result.visual_review = review_result
                    if (
                        review_result is not None
                        and not review_result.passed
                        and self.review_is_advisory
                    ):
                        # 渲染前的几何轮次已经用完，最终场景就是它了：把问题
                        # 留在结果里给 UI 提示，但不再修复重渲染。
                        if self.on_status is not None:
                            await self.on_status(
                                "Layout issues recorded after the repair rounds; "
                                "returning the rendered result with a warning."
                            )
                        render_result.retry_attempts = len(retry_history)
                        render_result.retry_history = retry_history
                        return code, render_result
                    if review_result is not None and not review_result.passed:
                        if attempt >= self.max_retries:
                            if self.on_status is not None:
                                await self.on_status(
                                    "Visual review still found issues after all retries. Returning the best available result with a warning."
                                )
                            render_result.retry_attempts = len(retry_history)
                            render_result.retry_history = retry_history
                            return code, render_result
                        retry_attempt = RetryAttempt(
                            attempt=attempt + 1,
                            error=_visual_review_error_text(review_result),
                        )
                        retry_history.append(retry_attempt)
                        if self.on_retry is not None:
                            await self.on_retry(retry_attempt)
                        if self.on_status is not None:
                            await self.on_status(
                                f"Generating repaired code for retry #{attempt + 1} from visual review feedback."
                            )
                        repair_error = build_localized_repair_context(
                            code, retry_attempt.error, attempt=attempt + 1
                        )
                        try:
                            repaired = await asyncio.wait_for(
                                self.repair_callback(code, repair_error, attempt + 1),
                                timeout=self.repair_timeout_seconds,
                            )
                        except asyncio.TimeoutError as timeout_exc:
                            raise ManimRenderError(
                                f"Code repair attempt #{attempt + 1} timed out after "
                                f"{int(self.repair_timeout_seconds)}s（本地修复截止时间，可用 capabilities.math_animator.repair_timeout 调整）。"
                            ) from timeout_exc
                        code = repaired.code.strip() or code
                        if self.on_status is not None:
                            await self.on_status(
                                f"Retry #{attempt + 1} code generated from visual review. Re-rendering now."
                            )
                        continue
                render_result.retry_attempts = len(retry_history)
                render_result.retry_history = retry_history
                return code, render_result
            except ManimRenderError as exc:
                if _is_non_retriable_environment_error(str(exc)):
                    raise ManimRenderError(
                        "Render failed because local LaTeX is missing. "
                        "Please avoid Tex/MathTex in generated code or install a LaTeX distribution."
                    ) from exc
                if attempt >= self.max_retries:
                    raise
                retry_attempt = RetryAttempt(attempt=attempt + 1, error=str(exc))
                retry_history.append(retry_attempt)
                if self.on_retry is not None:
                    await self.on_retry(retry_attempt)
                if self.on_status is not None:
                    await self.on_status(f"Generating repaired code for retry #{attempt + 1}.")
                repair_error = build_localized_repair_context(
                    code, str(exc), attempt=attempt + 1
                )
                try:
                    repaired = await asyncio.wait_for(
                        self.repair_callback(code, repair_error, attempt + 1),
                        timeout=self.repair_timeout_seconds,
                    )
                except asyncio.TimeoutError as timeout_exc:
                    raise ManimRenderError(
                        f"Code repair attempt #{attempt + 1} timed out after "
                        f"{int(self.repair_timeout_seconds)}s（本地修复截止时间，可用 capabilities.math_animator.repair_timeout 调整）。"
                    ) from timeout_exc
                code = repaired.code.strip() or code
                if self.on_status is not None:
                    await self.on_status(f"Retry #{attempt + 1} code generated. Re-rendering now.")

        raise ManimRenderError("Math animator render loop exited unexpectedly.")


__all__ = ["CodeRetryManager"]
