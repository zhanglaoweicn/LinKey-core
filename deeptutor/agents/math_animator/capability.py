"""Math animator capability."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
import shutil
import time
from typing import Any

from deeptutor.agents._shared.capability_result import emit_capability_result
from deeptutor.agents.math_animator.cache import (
    _fingerprint,
    cache_dir,
    normalized_fingerprint,
    prune_cache,
)
from deeptutor.core.capability_protocol import TurnCapability
from deeptutor.core.context import UnifiedContext
from deeptutor.core.trace import build_trace_metadata, merge_trace_metadata, new_call_id
from deeptutor.i18n import StatusI18n
from deeptutor.runtime.agentic.usage import UsageTracker
from deeptutor.runtime.bootstrap.builtin_capabilities import builtin_capability_manifest
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.path_service import get_path_service


#: 动画是 5 段串行 LLM + Manim 渲染；没有硬上限时，一次卡死会让页面
#: 永远停在“探索中”。超过这个时间直接失败，让用户改「画图讲」。
ANIMATION_TIMEOUT_S = 360.0


class MathAnimatorCapability(TurnCapability):
    manifest = builtin_capability_manifest("math_animator")

    async def run(self, context: UnifiedContext, stream: StreamBus) -> None:
        # 动画解题只覆盖数学/物理过程；生物、化学、语文等题目用 Manim
        # 既慢又容易失败，先快速拒绝，别让用户等满 4 分钟再看到超时。
        from deeptutor.agents.video_lesson.meta import infer_subject
        from deeptutor.services.teaching_policy import normalize_subject

        overrides = getattr(context, "config_overrides", None) or {}
        explicit = normalize_subject(overrides.get("subject") if isinstance(overrides, dict) else "")
        subject = explicit if explicit != "general" else infer_subject(str(context.user_message or ""))
        context.metadata["subject"] = subject
        if subject in {"biology", "chemistry", "chinese", "english", "geography"}:
            raise ValueError(
                "这道题不属于数学/物理过程，动画解题不适合它；"
                "请改用「画图讲」，几秒就能出图示。"
            )
        try:
            async with asyncio.timeout(ANIMATION_TIMEOUT_S):
                await self._run_inner(context, stream)
        except TimeoutError as exc:
            raise TimeoutError(
                "动画生成超过 6 分钟，已停止。可以改用「画图讲」，或把题目拆小一点再试。"
            ) from exc

    async def _run_inner(self, context: UnifiedContext, stream: StreamBus) -> None:
        if importlib.util.find_spec("manim") is None:
            raise RuntimeError(
                "math_animator requires optional dependencies. "
                "Install the math-animator dependencies with the full LinKey installer, "
                "or run `pip install -r requirements/math-animator.txt` in a source checkout."
            )
        from deeptutor.agents.math_animator.pipeline import MathAnimatorPipeline
        from deeptutor.agents.math_animator.request_config import (
            validate_math_animator_request_config,
        )
        from deeptutor.services.llm.config import get_llm_config

        llm_config = get_llm_config()
        request_config = validate_math_animator_request_config(context.config_overrides)
        usage = UsageTracker(model=getattr(llm_config, "model", None))
        i18n = StatusI18n(self.name, context.language, module="math_animator")
        workspace = context.runtime.workspace

        # 同题缓存（精确 → 归一化两级）：已经生成过同型题动画时直接复用成品，
        # 省掉 5 段串行 LLM + 最多 5 次 Manim 渲染。这是旁路加速，未命中照常走完整管线。
        model = str(getattr(llm_config, "model", "") or "")
        question = str(context.user_message or "")
        cache_base = get_path_service().get_agent_dir("math_animator")
        cache_keys = [
            ("exact", _fingerprint(question, context.language, model, request_config.output_mode, request_config.quality), False),
            ("similar", normalized_fingerprint(question, context.language, model, request_config.output_mode, request_config.quality), True),
        ]
        cached_payload = None
        cached_mode = None
        for mode, key, is_similar in cache_keys:
            entry = cache_dir(cache_base, key)
            if not ((entry / "meta.json").is_file()):
                continue
            try:
                payload = json.loads((entry / "meta.json").read_text(encoding="utf-8"))
                # 校验缓存里有产物文件
                if payload.get("artifacts") and not any(
                    (entry / (a.get("filename") or "")).is_file() for a in payload["artifacts"]
                ):
                    continue
                cached_payload = payload
                cached_mode = mode
                break
            except (OSError, ValueError, KeyError):
                continue
        pipeline = MathAnimatorPipeline(
            api_key=llm_config.api_key,
            base_url=llm_config.base_url,
            api_version=llm_config.api_version,
            language=context.language,
            enable_visual_review=request_config.enable_visual_review,
            trace_callback=self._build_trace_bridge(stream, i18n=i18n),
            workspace_output_dir=workspace.output_dir if workspace else None,
            workspace_root=workspace.root if workspace else None,
            workspace_id=workspace.workspace_id if workspace else "",
        )

        timings: dict[str, float] = {}
        turn_id = str(context.metadata.get("turn_id", "") or context.session_id or "math-animator")
        history_context = str(context.metadata.get("conversation_context_text", "") or "").strip()

        if cached_payload is not None:
            await self._emit_cached_result(
                stream=stream,
                payload=cached_payload,
                mode=cached_mode,
                question=question,
                model=model,
                language=context.language,
                output_mode=request_config.output_mode,
                quality=request_config.quality,
                workspace=workspace,
                turn_id=turn_id,
                i18n=i18n,
                usage=usage,
            )
            return

        render_call_meta = build_trace_metadata(
            call_id=new_call_id("math-render"),
            phase="render_output",
            label="Render output",
            call_kind="math_render_output",
            trace_role="render",
            trace_kind="progress",
            output_mode=request_config.output_mode,
            quality=request_config.quality,
        )

        stage_start = time.perf_counter()
        async with stream.stage("concept_analysis", source=self.name):
            # 知识卡口径注入（2026-12-03 四链路同源）：动画分镜按过审核卡的
            # 讲法步骤推进；未命中知识卡落入兜底教学边界块（Phase 6：没卡≠没边界）。
            from deeptutor.services.knowledge_cards.runtime_context import teaching_block
            from deeptutor.services.teaching_policy import (
                build_teaching_policy,
                policy_prompt_block,
            )

            overrides = getattr(context, "config_overrides", None)
            subject = str(context.metadata.get("subject") or "")
            policy_block = policy_prompt_block(
                build_teaching_policy(
                    question,
                    subject_hint=str(subject if subject else ""),
                    overrides=overrides,
                    language=str(context.language or "zh"),
                ),
                mode="visual",
                language=str(context.language or "zh"),
            )
            card_block = teaching_block(question, mode="visual", overrides=overrides)
            analysis = await pipeline.run_analysis(
                user_input=context.user_message,
                history_context=history_context,
                request_config=request_config,
                attachments=context.attachments,
                teaching_context="\n\n".join(
                    part for part in (policy_block, card_block) if part.strip()
                ),
            )
        timings["concept_analysis"] = round(time.perf_counter() - stage_start, 3)

        # 渐进式交付：概念分析一完成就先把「讲什么」发给前端，用户在等 Manim
        # 渲染（最慢的一段）时已经有内容可看，而不是盯着进度条干等。
        preview = _format_analysis_preview(analysis, language=context.language)
        if preview:
            await stream.content(
                preview,
                source=self.name,
                stage="analysis",
                metadata={"trace_kind": "analysis_preview", "trace_layer": "summary"},
            )

        stage_start = time.perf_counter()
        async with stream.stage("concept_design", source=self.name):
            design = await pipeline.run_design(
                user_input=context.user_message,
                request_config=request_config,
                analysis=analysis,
            )
        timings["concept_design"] = round(time.perf_counter() - stage_start, 3)

        stage_start = time.perf_counter()
        async with stream.stage("code_generation", source=self.name):
            generated = await pipeline.run_code_generation(
                user_input=context.user_message,
                request_config=request_config,
                analysis=analysis,
                design=design,
            )
            await stream.progress(
                message=i18n.t("code_prepared", "Manim code prepared."),
                source=self.name,
                stage="code_generation",
            )
        timings["code_generation"] = round(time.perf_counter() - stage_start, 3)

        async def _on_retry(retry_attempt) -> None:
            await stream.progress(
                message=i18n.t(
                    "retry",
                    f"Retry {retry_attempt.attempt}: {retry_attempt.error}",
                    attempt=retry_attempt.attempt,
                    error=retry_attempt.error,
                ),
                source=self.name,
                stage="code_retry",
                metadata={**render_call_meta, "trace_layer": "raw"},
            )

        async def _on_render_progress(message: str, raw: bool) -> None:
            await stream.progress(
                message=message,
                source=self.name,
                stage="render_output",
                metadata={
                    **render_call_meta,
                    "trace_layer": "raw" if raw else "summary",
                },
            )

        async def _on_retry_status(message: str) -> None:
            await stream.progress(
                message=message,
                source=self.name,
                stage="code_retry",
                metadata={"trace_layer": "summary"},
            )

        stage_start = time.perf_counter()
        async with stream.stage("code_retry", source=self.name):
            await stream.progress(
                message=i18n.t(
                    "rendering",
                    f"Rendering {request_config.output_mode} with quality={request_config.quality}.",
                    mode=request_config.output_mode,
                    quality=request_config.quality,
                ),
                source=self.name,
                stage="code_retry",
                metadata={**render_call_meta, "call_state": "running"},
            )
            final_code, render_result = await pipeline.run_render(
                turn_id=turn_id,
                user_input=context.user_message,
                request_config=request_config,
                initial_code=generated.code,
                on_retry=_on_retry,
                on_render_progress=_on_render_progress,
                on_retry_status=_on_retry_status,
                template_scene=bool(getattr(generated, "is_template", False)),
            )
        timings["code_retry"] = round(time.perf_counter() - stage_start, 3)

        stage_start = time.perf_counter()
        async with stream.stage("summary", source=self.name):
            summary = await pipeline.run_summary(
                user_input=context.user_message,
                request_config=request_config,
                analysis=analysis,
                design=design,
                render_result=render_result,
            )
            if summary.summary_text:
                await stream.content(summary.summary_text, source=self.name, stage="summary")
        timings["summary"] = round(time.perf_counter() - stage_start, 3)

        async with stream.stage("render_output", source=self.name):
            artifact_count = len(render_result.artifacts)
            artifact_key = "artifacts_one" if artifact_count == 1 else "artifacts_many"
            await stream.progress(
                message=i18n.t(
                    artifact_key,
                    (
                        f"Prepared {artifact_count} "
                        f"{'artifact' if artifact_count == 1 else 'artifacts'}."
                    ),
                    count=artifact_count,
                ),
                source=self.name,
                stage="render_output",
                metadata={**render_call_meta, "call_state": "complete"},
            )
        timings["render_output"] = 0.0
        visual_review = getattr(render_result, "visual_review", None)
        workspace_items = list(getattr(render_result, "workspace_items", []) or [])
        if workspace_items:
            await stream.sources(
                [{"type": "workspace_item", **item} for item in workspace_items],
                source=self.name,
                stage="render_output",
            )

        await emit_capability_result(
            stream,
            {
                "response": summary.summary_text,
                "summary": summary.model_dump(),
                "code": {
                    "language": "python",
                    "content": final_code,
                },
                "output_mode": request_config.output_mode,
                "artifacts": [artifact.model_dump() for artifact in render_result.artifacts],
                "workspace_items": workspace_items,
                "timings": timings,
                "render": {
                    "quality": request_config.quality,
                    "retry_attempts": render_result.retry_attempts,
                    "retry_history": [item.model_dump() for item in render_result.retry_history],
                    "source_code_path": render_result.source_code_path,
                    "visual_review": visual_review.model_dump() if visual_review else None,
                },
                "analysis": analysis.model_dump(),
                "design": design.model_dump(),
            },
            source=self.name,
            usage=usage,
        )

        # 写缓存：精确键 + 归一化键都写，让同型题（换数字）下次直接命中。
        self._write_cache(
            question=question,
            model=model,
            language=context.language,
            output_mode=request_config.output_mode,
            quality=request_config.quality,
            payload={
                "summary": summary.model_dump(),
                "analysis": analysis.model_dump(),
                "design": design.model_dump(),
                "code": final_code,
                "artifacts": [artifact.model_dump() for artifact in render_result.artifacts],
                "render": {
                    "retry_attempts": render_result.retry_attempts,
                    "source_code_path": render_result.source_code_path,
                },
            },
            artifact_files=list(render_result.artifacts),
            workspace=workspace,
        )

    @staticmethod
    def _write_cache(
        *,
        question: str,
        model: str,
        language: str,
        output_mode: str,
        quality: str,
        payload: dict[str, Any],
        artifact_files: list[Any],
        workspace: Any,
    ) -> None:
        """把成品动画写入两级缓存；失败静默，绝不影响主链路。"""
        try:
            cache_base = get_path_service().get_agent_dir("math_animator")
            # 先复制产物文件到缓存，再写 meta.json（meta 引用 filename）。
            for key in (
                _fingerprint(question, language, model, output_mode, quality),
                normalized_fingerprint(question, language, model, output_mode, quality),
            ):
                entry = cache_dir(cache_base, key)
                entry.mkdir(parents=True, exist_ok=True)
                for art in artifact_files:
                    src = _resolve_artifact_src(art, workspace)
                    if src is None:
                        continue
                    try:
                        shutil.copy2(src, entry / (art.filename or "artifact"))
                    except OSError:
                        continue
                (entry / "meta.json").write_text(
                    json.dumps(payload, ensure_ascii=False), encoding="utf-8"
                )
            prune_cache(cache_base / "_cache")
        except (OSError, ValueError, KeyError):
            pass

    async def _emit_cached_result(
        self,
        *,
        stream: StreamBus,
        payload: dict[str, Any],
        mode: str,
        question: str,
        model: str,
        language: str,
        output_mode: str,
        quality: str,
        workspace: Any,
        turn_id: str,
        i18n: StatusI18n,
        usage: UsageTracker,
    ) -> None:
        """缓存命中：把缓存产物复制回当前 turn 的 artifacts 目录并 emit。"""
        is_similar = mode == "similar"
        # 复制产物文件到当前 turn 的 artifacts 目录（与 renderer 相同的 base_dir）。
        artifacts = list(payload.get("artifacts") or [])
        if workspace is not None and getattr(workspace, "output_dir", None):
            out_dir = Path(workspace.output_dir) / "artifacts"
        else:
            out_dir = get_path_service().get_agent_dir("math_animator") / turn_id / "artifacts"
        out_dir.mkdir(parents=True, exist_ok=True)

        cache_base = get_path_service().get_agent_dir("math_animator")
        key = (
            normalized_fingerprint(question, language, model, output_mode, quality)
            if is_similar
            else _fingerprint(question, language, model, output_mode, quality)
        )
        entry = cache_dir(cache_base, key)
        workspace_root = getattr(workspace, "root", None) if workspace is not None else None
        for art in artifacts:
            filename = art.get("filename") or ""
            if not filename:
                continue
            src = entry / filename
            if not src.is_file():
                continue
            try:
                shutil.copy2(src, out_dir / filename)
            except OSError:
                continue
            # 重建定位信息，指向复制后的当前 turn 产物（与 renderer 口径一致）。
            if workspace_root is not None:
                try:
                    art["relative_path"] = (out_dir / filename).resolve().relative_to(
                        Path(workspace_root).resolve()
                    ).as_posix()
                except ValueError:
                    pass

        if is_similar:
            await stream.progress(
                message=i18n.t(
                    "cached_similar",
                    "这是一道同类题的动画，数字略有不同，方法一致。",
                ),
                source=self.name,
                stage="render_output",
            )
        else:
            await stream.progress(
                message=i18n.t("cached", "同一道题生成过动画，直接复用。"),
                source=self.name,
                stage="render_output",
            )

        summary = payload.get("summary") or {}
        if is_similar:
            summary = dict(summary)
            summary["summary_text"] = (
                str(summary.get("summary_text") or "") + "（同类题复用：数字略有不同，方法一致）"
            )
        await emit_capability_result(
            stream,
            {
                "response": summary.get("summary_text", ""),
                "summary": summary,
                "code": {"language": "python", "content": payload.get("code", "")},
                "output_mode": output_mode,
                "artifacts": artifacts,
                "workspace_items": [],
                "timings": {"cached": True},
                "render": {
                    "quality": quality,
                    "retry_attempts": payload.get("render", {}).get("retry_attempts", 0),
                    "retry_history": [],
                    "source_code_path": payload.get("render", {}).get("source_code_path", ""),
                    "visual_review": None,
                    "cached": True,
                },
                "analysis": payload.get("analysis", {}),
                "design": payload.get("design", {}),
            },
            source=self.name,
            usage=usage,
        )

    def _build_trace_bridge(self, stream: StreamBus, i18n: StatusI18n | None = None):
        async def _trace_bridge(update: dict[str, Any]) -> None:
            event = str(update.get("event", "") or "")
            stage = str(update.get("phase") or update.get("stage") or "concept_analysis")
            base_metadata = {
                key: value
                for key, value in update.items()
                if key
                not in {"event", "state", "response", "chunk", "result", "tool_name", "tool_args"}
            }

            if event != "llm_call":
                return

            state = str(update.get("state", "running"))
            label = str(base_metadata.get("label", "") or stage.replace("_", " ").title())
            if state == "running":
                await stream.progress(
                    message=label,
                    source=self.name,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        base_metadata,
                        {"trace_kind": "call_status", "call_state": "running"},
                    ),
                )
                return
            if state == "streaming":
                chunk = str(update.get("chunk", "") or "")
                if chunk:
                    await stream.thinking(
                        chunk,
                        source=self.name,
                        stage=stage,
                        metadata=merge_trace_metadata(
                            base_metadata,
                            {"trace_kind": "llm_chunk"},
                        ),
                    )
                return
            if state == "complete":
                was_streaming = update.get("streaming", False)
                if not was_streaming:
                    response = str(update.get("response", "") or "")
                    if response:
                        await stream.thinking(
                            response,
                            source=self.name,
                            stage=stage,
                            metadata=merge_trace_metadata(
                                base_metadata,
                                {"trace_kind": "llm_output"},
                            ),
                        )
                await stream.progress(
                    message=label,
                    source=self.name,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        base_metadata,
                        {"trace_kind": "call_status", "call_state": "complete"},
                    ),
                )
                return
            if state == "error":
                fallback = (
                    i18n.t("llm_call_failed", "LLM call failed.")
                    if i18n is not None
                    else "LLM call failed."
                )
                await stream.error(
                    str(update.get("response", "") or fallback),
                    source=self.name,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        base_metadata,
                        {"trace_kind": "call_status", "call_state": "error"},
                    ),
                )

        return _trace_bridge


def _format_analysis_preview(analysis: Any, language: str) -> str:
    """把概念分析结果格式化成一段简洁的「讲解预览」，渲染等动画时可看。"""
    goal = str(getattr(analysis, "learning_goal", "") or "").strip()
    focus = [str(x).strip() for x in (getattr(analysis, "math_focus", None) or []) if str(x).strip()]
    steps = [str(x).strip() for x in (getattr(analysis, "narrative_steps", None) or []) if str(x).strip()]
    if not (goal or focus or steps):
        return ""
    lines: list[str] = []
    if language == "zh":
        if goal:
            lines.append(f"**讲解目标**：{goal}")
        if focus:
            lines.append("**核心概念**：" + "、".join(focus[:5]))
        if steps:
            lines.append("**讲解步骤**：" + " → ".join(steps[:6]))
        lines.append("动画正在后台生成，稍候即可观看。")
    else:
        if goal:
            lines.append(f"**Goal**: {goal}")
        if focus:
            lines.append("**Focus**: " + ", ".join(focus[:5]))
        if steps:
            lines.append("**Steps**: " + " -> ".join(steps[:6]))
        lines.append("The animation is rendering in the background.")
    return "\n\n".join(lines)


def _resolve_artifact_src(artifact: Any, workspace: Any) -> Path | None:
    """定位一个 artifact 的源文件，用于复制进缓存。

    优先用 ``relative_path``（相对 workspace_root）；退回按 filename 在
    workspace.output_dir/artifacts 下找。
    """
    rel = getattr(artifact, "relative_path", "") or ""
    filename = getattr(artifact, "filename", "") or ""
    workspace_root = getattr(workspace, "root", None) if workspace is not None else None
    if rel and workspace_root is not None:
        candidate = Path(workspace_root) / rel
        if candidate.is_file():
            return candidate
    output_dir = getattr(workspace, "output_dir", None) if workspace is not None else None
    if output_dir and filename:
        candidate = Path(output_dir) / "artifacts" / filename
        if candidate.is_file():
            return candidate
    return None


__all__ = ["MathAnimatorCapability"]
