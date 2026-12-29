"""Orchestrates the math animator generation flow."""

from __future__ import annotations

from pathlib import Path
import asyncio
import hashlib
import time
from typing import Any, Callable

from deeptutor.core.context import Attachment
from deeptutor.services.config.capabilities_settings import get_math_animator_params
from deeptutor.services.model_selection.task_agent import task_model_agent

from .agents import (
    CodeGeneratorAgent,
    ConceptAnalysisAgent,
    ConceptDesignAgent,
    SummaryAgent,
    VisualReviewAgent,
)
from .duration_utils import parse_target_duration_seconds
from .models import RenderResult, VisualReviewResult
from .renderer import ManimRenderError, ManimRenderService
from .request_config import MathAnimatorRequestConfig
from .retry_manager import CodeRetryManager
from .visual_review import VisualReviewService

# Layout repair rounds checked before rendering (a dry run, seconds each).
MAX_LAYOUT_ROUNDS = 3


def _record_only_review(
    review: VisualReviewResult | None,
) -> VisualReviewResult | None:
    """保留渲染后的几何报告，但不请求下一轮修复。

    修复预算归渲染前的检查所有。那些轮次用完之后，渲染出的课件就是最终版，
    剩下的问题只记进 ``render_result.visual_review``。它保持 ``passed=False``
    好让 UI 显示警告，靠 ``CodeRetryManager(review_is_advisory=True)`` 阻止
    再起一轮修复。之前这里没有这个闸门，几何探测报「仍有排版问题」就会触发
    一次完整的修复+重渲染，单次动画因此多花几分钟。
    """
    if review is None:
        return None
    if not review.passed:
        review.summary = "Layout issues remain after repair rounds: " + review.summary
    return review


class MathAnimatorPipeline:
    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str | None,
        api_version: str | None,
        language: str = "zh",
        trace_callback: Callable[[dict[str, Any]], Any] | None = None,
        enable_visual_review: bool = False,
        workspace_output_dir: str | Path | None = None,
        workspace_root: str | Path | None = None,
        workspace_id: str = "",
    ) -> None:
        self.enable_visual_review = enable_visual_review
        self.workspace_output_dir = (
            Path(workspace_output_dir).resolve() if workspace_output_dir else None
        )
        self.workspace_root = Path(workspace_root).resolve() if workspace_root else None
        self.workspace_id = workspace_id
        self.analysis_agent = ConceptAnalysisAgent(
            api_key=api_key,
            base_url=base_url,
            api_version=api_version,
            language=language,
        )
        self.design_agent = ConceptDesignAgent(
            api_key=api_key,
            base_url=base_url,
            api_version=api_version,
            language=language,
        )
        self.code_agent = CodeGeneratorAgent(
            api_key=api_key,
            base_url=base_url,
            api_version=api_version,
            language=language,
        )
        # Repairs are targeted edits to a working script; the task model does them in
        # seconds where a reasoning chat model can take several minutes.
        self.repair_agent = (
            task_model_agent(lambda **kw: CodeGeneratorAgent(language=language, **kw))
            or self.code_agent
        )
        self.summary_agent = SummaryAgent(
            api_key=api_key,
            base_url=base_url,
            api_version=api_version,
            language=language,
        )
        self.visual_review_agent = (
            VisualReviewAgent(
                api_key=api_key,
                base_url=base_url,
                api_version=api_version,
                language=language,
            )
            if enable_visual_review
            else None
        )
        self.set_trace_callback(trace_callback)

    def set_trace_callback(self, callback: Callable[[dict[str, Any]], Any] | None) -> None:
        for agent in (
            self.analysis_agent,
            self.design_agent,
            self.code_agent,
            self.repair_agent,
            self.summary_agent,
            self.visual_review_agent,
        ):
            if agent is not None:
                agent.set_trace_callback(callback)

    async def run_analysis(
        self,
        *,
        user_input: str,
        history_context: str,
        request_config: MathAnimatorRequestConfig,
        attachments: list[Attachment],
        teaching_context: str = "",
    ):
        return await self.analysis_agent.process(
            user_input=user_input,
            history_context=history_context,
            output_mode=request_config.output_mode,
            style_hint=request_config.style_hint,
            attachments=attachments,
            teaching_context=teaching_context,
        )

    async def run_design(
        self,
        *,
        user_input: str,
        request_config: MathAnimatorRequestConfig,
        analysis,
    ):
        return await self.design_agent.process(
            user_input=user_input,
            output_mode=request_config.output_mode,
            analysis=analysis,
            style_hint=request_config.style_hint,
        )

    async def run_code_generation(
        self,
        *,
        user_input: str,
        request_config: MathAnimatorRequestConfig,
        analysis,
        design,
    ):
        duration_target_seconds = parse_target_duration_seconds(
            " ".join(
                part.strip()
                for part in (user_input, request_config.style_hint)
                if isinstance(part, str) and part.strip()
            )
        )
        if duration_target_seconds is None:
            # 不给目标时按 30 秒短视频生成：2-3 分钟的长片会让代码生成和
            # Manim 渲染都超出能力时限，学生也看不完。
            duration_target_seconds = 30.0
        # 设计阶段已经给出 3–5 个 beat 时，用固定模板生成 Manim 代码。
        # 不再让推理模型写整段脚本：这正是 5 分钟卡死的来源。
        if request_config.output_mode != "image":
            from .visual_templates import build_visual_template_code

            visual = build_visual_template_code(
                user_input=user_input,
                analysis=analysis,
                design=design,
            )
            if visual is not None:
                code, rationale = visual
                from .models import GeneratedCode

                return GeneratedCode(
                    code=code,
                    rationale=rationale,
                    is_template=True,
                )
        if getattr(design, "steps", None) or getattr(design, "scene_outline", None):
            from .models import GeneratedCode
            from .scene_template import build_scene_code_from_design

            return GeneratedCode(
                code=build_scene_code_from_design(design),
                rationale=f"template scene from {len(design.steps)} planned steps",
                is_template=True,
            )

        # 设计阶段什么都没给（模型只回了思考）时，用概念分析里的讲解步骤兜底，
        # 仍然是模板，不是自由写代码。之前这里直接落到 code_agent，推理模型
        # 常把整段输出预算烧在思考上，5–7 分钟后超时——这条慢路径现在只在
        # 连讲解步骤都拿不到时才走。
        narrative = [
            str(x).strip()
            for x in (getattr(analysis, "narrative_steps", None) or [])
            if str(x).strip()
        ]
        if narrative:
            from .models import AnimationStep, GeneratedCode
            from .scene_template import build_scene_code

            steps = [AnimationStep(headline=text[:24], formula="", note="") for text in narrative[:5]]
            return GeneratedCode(
                code=build_scene_code(getattr(analysis, "learning_goal", "") or "", steps),
                rationale="template scene from analysis narrative steps",
                is_template=True,
            )
        return await self.code_agent.generate(
            user_input=user_input,
            output_mode=request_config.output_mode,
            analysis=analysis,
            design=design,
            duration_target_seconds=duration_target_seconds,
        )

    async def run_render(
        self,
        *,
        turn_id: str,
        user_input: str,
        request_config: MathAnimatorRequestConfig,
        initial_code: str,
        on_retry: Callable[[Any], Any] | None = None,
        on_render_progress: Callable[[str, bool], Any] | None = None,
        on_retry_status: Callable[[str], Any] | None = None,
        template_scene: bool = False,
    ) -> tuple[str, RenderResult]:
        renderer = ManimRenderService(
            turn_id,
            progress_callback=on_render_progress,
            output_dir=self.workspace_output_dir,
            workspace_root=self.workspace_root,
        )
        duration_target_seconds = parse_target_duration_seconds(
            " ".join(
                part.strip()
                for part in (user_input, request_config.style_hint)
                if isinstance(part, str) and part.strip()
            )
        )
        if duration_target_seconds is None:
            duration_target_seconds = 30.0
        review_callback: Callable[[str, RenderResult], Any] | None = None
        # 只有渲染后的几何探测是“只记录”；视觉评审的结论才允许触发修复。
        review_is_advisory = False
        if self.enable_visual_review and self.visual_review_agent is not None:
            review_service = VisualReviewService(
                turn_id,
                progress_callback=on_render_progress,
                output_dir=self.workspace_output_dir,
            )

            async def _review_callback(
                current_code: str, render_result: RenderResult
            ) -> VisualReviewResult:
                attachments = await review_service.build_attachments(render_result)
                return await self.visual_review_agent.process(
                    user_input=user_input,
                    output_mode=request_config.output_mode,
                    current_code=current_code,
                    render_result=render_result,
                    attachments=attachments,
                )

            review_callback = _review_callback
        elif request_config.output_mode == "video":
            # No vision model: measure the scene's geometry instead. The dry-run check takes
            # seconds, so it gates each render: a failing layout goes back for repair before
            # any frame is drawn. After the rounds run out the scene renders as it stands.
            from .layout_probe import geometry_review

            layout_rounds = {"left": 1 if template_scene else MAX_LAYOUT_ROUNDS}
            # 同一份代码只探一次：渲染前的探测与渲染后的“复审”结论完全一致
            # （两者跑的都是同一个 dry run），再跑一遍纯属白等——实测每次
            # 18 秒，占整条动画的近 10%。
            probe_cache: dict[str, VisualReviewResult | None] = {}

            async def _notify(message: str) -> None:
                if on_retry_status is not None:
                    await on_retry_status(message)

            async def _probe(code: str) -> VisualReviewResult | None:
                key = hashlib.sha1(code.encode("utf-8")).hexdigest()
                if key not in probe_cache:
                    probe_cache[key] = await geometry_review(code)
                return probe_cache[key]

            render_scene = renderer.render

            async def _checked_render(*, code: str, output_mode: str, quality: str) -> RenderResult:
                if template_scene:
                    # 模板场景是确定性的：探测只作为警告记录下来，不交给修复模型
                    # 重写。让推理模型去“修”一个固定模板，结果是布局漂移
                    # （实测出现过模型自造 SLOT_YS 重排），且并没有解决问题。
                    # 既然探测改变不了结果，就让它和渲染并行跑：实测各自
                    # 17s / 21s，串行白等 38 秒，并行后取两者的较大值。
                    probe_task = asyncio.create_task(_probe(code))
                    try:
                        result = await render_scene(
                            code=code, output_mode=output_mode, quality=quality
                        )
                    except BaseException:
                        await asyncio.gather(probe_task, return_exceptions=True)
                        raise
                    review = await probe_task
                    if review is not None and not review.passed:
                        await _notify(
                            "Layout check (advisory) on the template scene: " + review.summary
                        )
                    return result
                if layout_rounds["left"] > 0:
                    review = await _probe(code)
                    if review is not None and not review.passed:
                        layout_rounds["left"] -= 1
                        raise ManimRenderError(
                            "Layout check (before rendering) failed. "
                            + review.summary
                            + " Suggested fix: "
                            + review.suggested_fix
                        )
                return await render_scene(code=code, output_mode=output_mode, quality=quality)

            renderer.render = _checked_render  # type: ignore[method-assign]

            async def _geometry_callback(
                current_code: str, render_result: RenderResult
            ) -> VisualReviewResult | None:
                # Record-only: what the rendered scene still has, for the result payload.
                # 渲染前已探过同一份代码就直接复用结论；只有渲染前没探到（预算用尽
                # 时的那次渲染、或代码被修复过）才补跑一次。
                cached = await _probe(current_code)
                return _record_only_review(cached)

            review_is_advisory = True
            review_callback = _geometry_callback

        # 读一次、本次渲染用到底：渲染途中改设置不会把已跑了一半的修复循环
        # 的中断线突然挪走。所有调用方（动画能力、visualize、书籍动画）都走这里。
        repair_timeout_seconds = float(get_math_animator_params()["repair_timeout"])
        retry_manager = CodeRetryManager(
            renderer=renderer,
            max_retries=4,
            repair_timeout_seconds=repair_timeout_seconds,
            on_retry=on_retry,
            on_status=on_retry_status,
            review_callback=review_callback,
            review_is_advisory=review_is_advisory,
            repair_callback=lambda current_code, error_message, attempt: self.repair_agent.repair(
                user_input=user_input,
                output_mode=request_config.output_mode,
                current_code=current_code,
                error_message=error_message,
                attempt=attempt,
                duration_target_seconds=duration_target_seconds,
            ),
        )
        final_code, render_result = await retry_manager.render_with_retries(
            initial_code=initial_code,
            output_mode=request_config.output_mode,
            quality=request_config.quality,
        )
        result = RenderResult.model_validate(render_result.model_dump())
        self._publish_workspace_artifacts(result)
        return final_code, result

    def _publish_workspace_artifacts(self, render_result: RenderResult) -> None:
        """Snapshot final Manim files into the universal presentation layer."""
        if not self.workspace_id or self.workspace_root is None:
            return
        rows = [
            {
                "path": artifact.relative_path,
                "title": artifact.label or artifact.filename,
            }
            for artifact in render_result.artifacts
            if artifact.relative_path
        ]
        if not rows:
            return
        from deeptutor.services.workspace import get_content_workspace_service

        service = get_content_workspace_service()
        binding = service.binding_by_id(self.workspace_id)
        items = service.publish(binding, rows)
        by_path = {item.relative_path: item for item in items}
        for artifact in render_result.artifacts:
            item = by_path.get(artifact.relative_path)
            if item is not None:
                artifact.url = item.url
        render_result.workspace_items = [item.to_dict() for item in items]

    async def run_summary(
        self,
        *,
        user_input: str,
        request_config: MathAnimatorRequestConfig,
        analysis,
        design,
        render_result: RenderResult,
    ):
        return await self.summary_agent.process(
            user_input=user_input,
            output_mode=request_config.output_mode,
            analysis=analysis,
            design=design,
            render_result=render_result,
        )

    async def run(
        self,
        *,
        turn_id: str,
        user_input: str,
        history_context: str,
        request_config: MathAnimatorRequestConfig,
        attachments: list[Attachment],
    ) -> dict[str, Any]:
        timings: dict[str, float] = {}

        start = time.perf_counter()
        analysis = await self.run_analysis(
            user_input=user_input,
            history_context=history_context,
            request_config=request_config,
            attachments=attachments,
        )
        timings["concept_analysis"] = round(time.perf_counter() - start, 3)

        start = time.perf_counter()
        design = await self.run_design(
            user_input=user_input,
            request_config=request_config,
            analysis=analysis,
        )
        timings["concept_design"] = round(time.perf_counter() - start, 3)

        start = time.perf_counter()
        generated = await self.run_code_generation(
            user_input=user_input,
            request_config=request_config,
            analysis=analysis,
            design=design,
        )
        timings["code_generation"] = round(time.perf_counter() - start, 3)

        start = time.perf_counter()
        final_code, render_result = await self.run_render(
            turn_id=turn_id,
            user_input=user_input,
            request_config=request_config,
            initial_code=generated.code,
            template_scene=bool(getattr(generated, "is_template", False)),
        )
        timings["code_retry"] = round(time.perf_counter() - start, 3)

        start = time.perf_counter()
        summary = await self.run_summary(
            user_input=user_input,
            request_config=request_config,
            analysis=analysis,
            design=design,
            render_result=render_result,
        )
        timings["summary"] = round(time.perf_counter() - start, 3)

        timings["render_output"] = timings["code_retry"]
        return {
            "analysis": analysis,
            "design": design,
            "code": final_code,
            "render_result": render_result,
            "summary": summary,
            "timings": timings,
        }


__all__ = ["MathAnimatorPipeline"]
