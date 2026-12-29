"""Plugin-driven visualization capability built on the shared chat loop."""

from __future__ import annotations

import json
import logging
from typing import Any

from deeptutor.agents._shared.capability_result import emit_capability_result
from deeptutor.core.capability_protocol import TurnCapability
from deeptutor.core.context import UnifiedContext
from deeptutor.core.trace import merge_trace_metadata
from deeptutor.i18n import StatusI18n
from deeptutor.runtime.agentic.usage import UsageTracker
from deeptutor.runtime.bootstrap.builtin_capabilities import builtin_capability_manifest
from deeptutor.runtime.request_contracts import (
    VisualizeRequestConfig,
    validate_visualize_request_config,
)
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.config.capabilities_settings import get_visualize_params
from deeptutor.visualizers.protocol import (
    PREVIOUS_ERRORS_KEY,
    REQUESTED_VISUALIZER_KEY,
    ROUTE_HINT_KEY,
    VISUALIZATION_RESULT_KEY,
    VISUALIZE_MODE_KEY,
)
from deeptutor.visualizers.registry import get_visualizer_registry
from deeptutor.visualizers.store import VisualizerStoreError

logger = logging.getLogger(__name__)

# Default (English) copy for the tool-calling diagnosis, kept beside the code
# that emits it. StatusI18n prefers the localized strings in this capability's
# prompt files and falls back to these.
_TOOL_CALLING_DISABLED_WARNING = (
    "Tool calling is disabled for {target}, but a visualization only reaches "
    "the canvas through the submit_visualization tool call. Enable it in "
    "Settings → Language models → Model capabilities → Tool calling → Supported."
)
_NO_PAYLOAD_TOOL_CALLING_DISABLED = (
    "No visualization was committed: tool calling is disabled for {target}, so "
    "the model could not call submit_visualization — the only way to hand a "
    "payload to the canvas. Local servers (LM Studio, Ollama, vLLM, llama.cpp) "
    "are opted out by default; declare the model as tool-capable in "
    "Settings → Language models → Model capabilities → Tool calling → Supported, "
    "then run the visualization again."
)
_NO_PAYLOAD = (
    "The visualization agent finished without a valid canvas payload. A "
    "reasoning model can spend most of its output budget on internal "
    "thinking before the submit_visualization call is even written, which "
    "cuts the call off mid-argument. If this repeats, raise Max tokens for "
    "Visualize in Settings → Capabilities → Visualize."
)

# Stages exposed in the manifest. The first three cover the text-emitting
# path (svg/chartjs/mermaid/html); the rest cover the manim subprocess
# path. A given turn only streams a subset of these.
_VISUALIZE_STAGES = [
    "analyzing",
    "generating",
    "reviewing",
    "concept_analysis",
    "concept_design",
    "code_generation",
    "code_retry",
    "summary",
    "render_output",
]

_MANIM_RENDER_TYPES = {"manim_video", "manim_image"}

#: Bindings whose "none" is translated into an explicit thinking-off control.
#: Visualize generation writes a tool-call payload, not a long derivation; on
#: these providers "low" still turns thinking ON and can consume the whole
#: output budget before submit_visualization is written (2026-12-06: 24k
#: reasoning tokens, finish_reason=length, no output).
_VISUALIZE_THINKING_OFF_BINDINGS = frozenset(
    {
        "deepseek",
        "volcengine",
        "volcengine_coding_plan",
        "volcengine_agent_plan",
        "byteplus",
        "byteplus_coding_plan",
        "dashscope",
        "minimax",
        "openrouter",
    }
)


def _visualize_reasoning_effort(binding: str, configured: str) -> str:
    """Explicit user effort wins; otherwise disable thinking where supported."""
    if configured:
        return configured
    return (
        "none"
        if binding.strip().lower() in _VISUALIZE_THINKING_OFF_BINDINGS
        else "low"
    )


#: Stronger vision readers first. Grid transcription is a perception task; a
#: fast general model can mirror or merge the two views (2026-12-06: DeepSeek
#: read 左视图 2/3/1 as 3/2/3 and the 俯视图 2/3/1 as 3/3/1). Doubao Seed 2.1
#: Pro read both correctly on the same image. Only models already present in
#: the active profile are eligible; otherwise the active model stays.
_VIEWS3D_VISION_PREFERENCE = ("doubao-seed-2.1-pro", "kimi-k3.1-pro")


def _views3d_transcription_model() -> str:
    """Pick a vision model from the active LLM profile for three-view reading."""
    try:
        from deeptutor.services.config.model_catalog import get_model_catalog_service

        catalog = get_model_catalog_service().load()
        services = catalog.get("services") or {}
        llm = services.get("llm") or {}
        active = str(llm.get("active_profile_id") or "")
        profiles = llm.get("profiles") or []
        profile = next((p for p in profiles if str(p.get("id") or "") == active), None)
        models = (profile or {}).get("models") or []
        for wanted in _VIEWS3D_VISION_PREFERENCE:
            if any(str(m.get("model") or "") == wanted for m in models):
                return wanted
        for model in models:
            if (model.get("capabilities") or {}).get("vision") is True:
                return str(model.get("model") or "")
    except Exception:  # noqa: BLE001 — model choice must never block visualize
        logger.debug("three-view transcription model lookup failed", exc_info=True)
    return ""

# Visualizer packages contribute model-facing payload documentation. Keep the
# reused chat loop's read/grounding surface, but never let package instructions
# unlock state-changing built-ins such as exec, write_memory, write_note, cron,
# github or deferred tool loading.
_VISUALIZE_SAFE_BUILTINS = (
    "rag",
    "kb_files",
    "read_source",
    "read_memory",
    "list_notebook",
    "read_skill",
    "web_fetch",
    "ask_user",
)


class VisualizeCapability(TurnCapability):
    manifest = builtin_capability_manifest("visualize")

    async def run(self, context: UnifiedContext, stream: StreamBus) -> None:
        request_config = validate_visualize_request_config(context.config_overrides)
        render_mode = request_config.render_mode
        i18n = StatusI18n(self.name, context.language, module="visualize")
        registry = get_visualizer_registry()

        bio = None
        gas_lab = None
        local_lab = None
        history_context = str(context.metadata.get("conversation_context_text", "") or "").strip()
        async with stream.stage("analyzing", source=self.name):
            await stream.progress(
                i18n.t("analyzing", "Analyzing visualization requirements..."),
                source=self.name,
                stage="analyzing",
            )
            if render_mode != "auto" and registry.get(render_mode) is None:
                available = ", ".join(plugin.manifest.id for plugin in registry.installed())
                raise VisualizerStoreError(
                    f"visualizer '{render_mode}' is not installed or is disabled. "
                    f"Available: {available or 'none'}"
                )
            # ③ 题型自动路由：先识别题型（选择题/逻辑题/实验题/证明题/图像题…）
            # 再识别题面里的图形对象。强信号直接钉死具体组件；没有强信号时保留
            # auto，并把题型路由提示交给模型（见 VisualizationLoopCapability）。
            context.metadata.pop(ROUTE_HINT_KEY, None)
            from deeptutor.services.knowledge_cards.runtime_context import (
                grade_band_from,
            )
            from deeptutor.services.question_text import extract_question_text
            from deeptutor.services.teaching_policy import resolve_subject

            # 只按题面路由：错题交接会带“我当时的作答 / 错因：概念记混了”，
            # 一个“概念”标签不该把整式题拐到 Mermaid。
            clean_question = extract_question_text(str(context.user_message or ""))
            overrides_map = (
                context.config_overrides
                if isinstance(context.config_overrides, dict)
                else {}
            )
            subject = resolve_subject(
                clean_question,
                subject_hint=str(overrides_map.get("subject") or ""),
            )
            band = grade_band_from(overrides_map)
            context.metadata["subject"] = subject
            context.metadata["grade_band"] = band
            from deeptutor.services import physics_labs
            demo = physics_labs.identify(clean_question) if render_mode == "auto" else None
            quick = None
            raw_question = str(context.user_message or "").strip()
            if (render_mode == "auto" and not demo and registry.get("html") is not None
                    and str(context.language).startswith("zh")):
                from deeptutor.services.quick_geometry import solve_request
                quick = solve_request(raw_question, clean_question, overrides_map,
                                      getattr(context, "attachments", None),
                                      getattr(context, "knowledge_bases", None))
            if render_mode in ("auto","labeled","html") and "气孔导度" in clean_question and registry.get("html") is not None:
                try:
                    import asyncio as aio
                    from deeptutor.services.gas_exchange_lab import render
                    gas_lab = await aio.to_thread(render, clean_question, context.attachments, context.session_id)
                except Exception:
                    gas_lab = None
            if render_mode in ("auto", "labeled", "html") and registry.get("html") is not None:
                from deeptutor.services.biology_diagrams import render as bio_render
                bio = bio_render(clean_question)
            if bio:
                local_lab, render_mode = bio[0], "html"
            elif gas_lab:
                local_lab = gas_lab
                render_mode = "html"
            elif quick:
                local_lab = quick[0]
                render_mode = "html"
            elif demo and registry.get("html") is not None:
                local_lab = physics_labs.render(*demo)
                render_mode = "html"
            elif render_mode == "auto":
                from deeptutor.agents.visualize.auto_route import (
                    analyze_question_route,
                    route_hint_text,
                )

                route = analyze_question_route(
                    clean_question, subject=subject, grade_band=band
                )
                if route.visualizer is not None and registry.get(route.visualizer) is not None:
                    render_mode = route.visualizer
                    if render_mode == "geometry" and registry.get("html") is not None:
                        from deeptutor.services.bisector_lab import from_question
                        local_lab = from_question(clean_question)
                    elif render_mode == "force" and registry.get("html") is not None:
                        from deeptutor.services.incline_lab import from_question
                        local_lab = from_question(clean_question)
                    await stream.progress(
                        f"已根据题型选择可视化组件:{route.label}",
                        source=self.name,
                        stage="analyzing",
                    )
                else:
                    context.metadata[ROUTE_HINT_KEY] = route_hint_text(
                        route, language=str(context.language or "zh")
                    )

        # Artifact renderers retain their specialized subprocess pipeline.
        if render_mode in _MANIM_RENDER_TYPES:
            from deeptutor.services.llm.config import get_llm_config

            llm_config = get_llm_config()
            await self._run_manim_path(
                context=context,
                stream=stream,
                render_type=render_mode,
                visualize_config=request_config,
                history_context=history_context,
                usage=UsageTracker(model=getattr(llm_config, "model", None)),
                i18n=i18n,
            )
            return

        if local_lab:
            from deeptutor.visualizers.tool import SubmitVisualizationTool

            context.metadata.pop(VISUALIZATION_RESULT_KEY, None)
            if bio:
                local_lab, message, title = bio
                lab_name = "biology_diagram"
            elif gas_lab:
                lab_name = "gas_exchange"
                title = "气孔导度与二氧化碳吸收 · 双曲线联读"
                message = "拖动时间，对照夜间气孔张开与白天关闭时的净吸收量。夜间吸收、暂存的碳可在白天再利用。"
            elif quick:
                lab_name = ("math_local" if " · " in quick[2] else
                            "rectangle_local" if quick[2] == "长方形" else "geometry_local")
                title, message = quick[2] + " · 画图解题", quick[1]
            elif render_mode == "html" and demo:
                lab_name = demo[0] + "_lab"
                title, message = physics_labs.TOPICS[demo[0]]
            elif render_mode == "force":
                lab_name = "incline_lab"
                title = "粗糙斜面 · 力与运动" if "粗糙斜面实验室" in local_lab else "光滑斜面 · 力与运动"
                message = "拖动倾角，切换实际受力和重力分解，再释放物块比较下滑时间。"
            else:
                lab_name = "bisector_lab"
                title = "垂直平分线 · 动态作图"
                message = "点击下一步完成作图，再拖动 P，观察 PA 和 PB 是否相等。"
            from deeptutor.services import teaching_context
            prepared = await teaching_context.for_turn(context, "visualize", local=True)
            if prepared.sources:
                await teaching_context.emit(stream, prepared, self.name, "reviewing")
                first = prepared.sources[0]
                message += f"\n\n对照《{first['title']}》{first['locator']}，先在图中找到对应条件，再改变一个量观察结果。"
            if prepared.note:
                message += "\n\n先指出图中的已知条件，再解释变化原因。" if "先复习" in prepared.note else "\n\n试着只改一个条件，预测图形怎样变化。"
            submitted = await SubmitVisualizationTool().execute(
                _visualize_context=context, _visualizer_registry=registry,
                _requested_visualizer="html", visualizer="html", payload=local_lab,
                title=title, description=message, alt_text=title + "。" + message,
            )
            local_result = context.metadata.get(VISUALIZATION_RESULT_KEY)
            if submitted.success and isinstance(local_result, dict):
                context.metadata[REQUESTED_VISUALIZER_KEY] = "html"
                context.metadata[VISUALIZE_MODE_KEY] = True
                await stream.content(message, source=self.name, stage="reviewing")
                await emit_capability_result(stream, {
                    **local_result, "response": message, "engine": lab_name,
                    "code": {"language": "html", "content": local_lab},
                    "analysis": {"render_type": "html", "requested_type": render_mode,
                                 "description": message, "engine": lab_name},
                }, source=self.name, usage=UsageTracker(model="local"))
                return

        # The generic capability only marks the turn and owns the final
        # envelope. Generation, retrieval, repair and tool dispatch all run in
        # the shared Chat Engine through VisualizationLoopCapability.
        from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline

        # A visualization only reaches the canvas through the
        # submit_visualization tool call, so a provider that is never handed
        # tool schemas has no way to commit one: it answers in prose, and the
        # loop capability's output policy discards that prose. Local
        # OpenAI-compatible servers (LM Studio, Ollama, vLLM, llama.cpp) are
        # opted out of native tools by default, which used to surface only as
        # a bare "no valid canvas payload" error after a full five-round loop.
        # Say so up front, and keep the finding for the failure message.
        #
        # This deliberately does not abort the turn: the DSML fallback still
        # recovers text-format tool calls from some local DeepSeek
        # deployments, so a run without native tools can still succeed.
        tool_calling_disabled_for = self._tool_calling_disabled_for()
        if tool_calling_disabled_for:
            await stream.progress(
                i18n.t(
                    "tool_calling_disabled",
                    _TOOL_CALLING_DISABLED_WARNING,
                    target=tool_calling_disabled_for,
                ),
                source=self.name,
                stage="generating",
                metadata={"trace_kind": "warning"},
            )

        context.metadata[VISUALIZE_MODE_KEY] = True
        context.metadata[REQUESTED_VISUALIZER_KEY] = render_mode
        context.metadata.pop(VISUALIZATION_RESULT_KEY, None)
        previous_errors = request_config.previous_errors.strip()[:2000]
        if previous_errors:
            context.metadata[PREVIOUS_ERRORS_KEY] = previous_errors
        else:
            context.metadata.pop(PREVIOUS_ERRORS_KEY, None)
        if context.allowed_builtin_tools is None:
            context.allowed_builtin_tools = list(_VISUALIZE_SAFE_BUILTINS)
        else:
            allowed = set(context.allowed_builtin_tools)
            context.allowed_builtin_tools = [
                name for name in _VISUALIZE_SAFE_BUILTINS if name in allowed
            ]
        # 2026-12-05：动画解题同样受“推理模型把预算耗在思考上”的影响。
        # usage 里出现过 169s、18k 输出、14.7k reasoning 的单次调用。
        # 2026-12-06 真机复测：volcengine 的 DeepSeek 在 "low" 下仍把
        # 24576 个 token 全花在 reasoning 上，finish_reason=length、
        # output_chars 为空，前端 5 分钟只看到“仍在推理”。对支持 thinking
        # 开关的 provider 直接用 "none"（映射成 thinking.type=disabled），
        # 不再用 "low" 去“减少”思考——它只会把开关打开。
        try:
            from deeptutor.services.llm.config import get_llm_config

            cfg = get_llm_config()
            configured = str(getattr(cfg, "reasoning_effort", "") or "").strip()
            binding = str(getattr(cfg, "binding", "") or "").strip().lower()
        except Exception:  # pragma: no cover - defensive config read
            configured = ""
            binding = ""
        if not configured:
            context.metadata.setdefault(
                "reasoning_effort",
                _visualize_reasoning_effort(binding, configured),
            )
        # Read the visualize budget instead of stating it here: a reasoning
        # model can spend most of one round on chain-of-thought, which truncated
        # the submit_visualization arguments mid-JSON and left a blank canvas
        # with no error (#1546). The defaults are the values this call used to
        # hardcode, so an untouched install behaves exactly as before.
        try:
            params = get_visualize_params()
        except Exception as exc:  # pragma: no cover - defensive config read
            logger.warning("Failed to load visualize params, using defaults: %s", exc)
            params = {}
        pipeline = AgenticChatPipeline(
            language=context.language,
            max_rounds=5,
            temperature=params.get("temperature", 0.15),
            max_tokens=params.get("max_tokens", 16000),
            event_source=self.name,
            event_stage="generating",
            emit_result=False,
        )
        if render_mode == "views3d":
            transcription_model = _views3d_transcription_model()
            if transcription_model and transcription_model != pipeline.model:
                logger.info(
                    "views3d transcription model: %s -> %s",
                    pipeline.model, transcription_model,
                )
                pipeline.model = transcription_model
        from dataclasses import replace
        from deeptutor.services.solve_handoff import checked_board, reference
        board = await checked_board(context, clean_question, band)
        # Keep the actual question at the end so extraction and history keys stay unchanged.
        run_context = (replace(context, user_message=reference(board) + "\n\n" + context.user_message)
                       if board and isinstance(context, UnifiedContext) else context)
        loop_result = await pipeline.run(run_context, stream)
        envelope = context.metadata.get(VISUALIZATION_RESULT_KEY)
        if not isinstance(envelope, dict):
            if tool_calling_disabled_for:
                raise RuntimeError(
                    i18n.t(
                        "no_payload_tool_calling_disabled",
                        _NO_PAYLOAD_TOOL_CALLING_DISABLED,
                        target=tool_calling_disabled_for,
                    )
                )
            raise RuntimeError(i18n.t("no_payload", _NO_PAYLOAD))

        payload = envelope.get("payload") if isinstance(envelope.get("payload"), dict) else {}
        data = payload.get("data")
        if envelope.get("render_type") == "fraction-bars":
            from deeptutor.services.fraction_bars import comparison
            from deeptutor.services.question_text import extract_question_text
            original = comparison(extract_question_text(str(context.user_message or "")))
            if original:
                # Preserve the intended partitions even if the model simplified both.
                data = {"kind": "fraction-bars", "values": original}
                payload["data"] = data
        plugin = registry.get(str(envelope.get("render_type") or ""))
        language_tag = plugin.manifest.language_tag if plugin is not None else "text"
        serialized = (
            data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2)
        )
        content_md = f"```{language_tag}\n{serialized}\n```"
        await stream.content(content_md, source=self.name, stage="reviewing")

        result = {
            **envelope,
            # Legacy compatibility for existing consumers while they migrate
            # to renderer/payload/presentation.
            "response": content_md,
            "code": {"language": language_tag, "content": serialized},
            "analysis": {
                "render_type": envelope.get("render_type"),
                "description": (envelope.get("presentation") or {}).get("description", ""),
                "engine": "chat_agent_loop",
                "requested_type": render_mode,
            },
            "review": {
                "changed": False,
                "review_notes": "Accepted by the installed visualizer validator.",
            },
            "engine": "chat_agent_loop",
            "loop": loop_result,
        }
        await emit_capability_result(
            stream,
            result,
            source=self.name,
            usage=pipeline.usage,
        )

    @staticmethod
    def _tool_calling_disabled_for() -> str:
        """``"binding/model"`` when this turn gets no tool schemas, else ``""``.

        Mirrors the resolution ``AgenticChatPipeline`` performs for the same
        LLM config, so the warning and the failure message describe the loop
        that actually ran. Probing must never be why a visualization fails, so
        an unreadable config reports "enabled" and leaves the generic
        diagnosis in place.
        """
        try:
            from deeptutor.runtime.agentic.client import can_use_native_tool_calling
            from deeptutor.services.llm.config import get_llm_config

            llm_config = get_llm_config()
            binding = str(getattr(llm_config, "binding", None) or "openai")
            model = str(getattr(llm_config, "model", None) or "")
            if can_use_native_tool_calling(binding=binding, model=model or None):
                return ""
            return f"{binding}/{model}" if model else binding
        except Exception:  # pragma: no cover - defensive: never block a turn
            logger.debug("Tool-calling probe unavailable for visualize", exc_info=True)
            return ""

    async def _run_manim_path(
        self,
        *,
        context: UnifiedContext,
        stream: StreamBus,
        render_type: str,
        visualize_config: VisualizeRequestConfig,
        history_context: str,
        usage: UsageTracker | None = None,
        i18n: StatusI18n | None = None,
    ) -> None:
        """
        Manim sub-pipeline. Mirrors ``MathAnimatorCapability.run`` but emits
        the final result with ``render_type`` as the discriminator so the
        unified frontend dispatcher can route to ``MathAnimatorViewer``.
        """
        import importlib.util
        import time

        from deeptutor.modules.catalog import require_module

        require_module("renderer-manim")
        if importlib.util.find_spec("manim") is None:
            raise RuntimeError(
                "Manim rendering requires optional dependencies. "
                "Install the math-animator dependencies with the full LinKey installer, "
                "or run `pip install -r requirements/math-animator.txt` in a source checkout."
            )

        from deeptutor.agents.math_animator.pipeline import MathAnimatorPipeline
        from deeptutor.agents.math_animator.request_config import MathAnimatorRequestConfig
        from deeptutor.core.trace import build_trace_metadata, new_call_id
        from deeptutor.services.llm.config import get_llm_config

        if i18n is None:
            i18n = StatusI18n(self.name, context.language, module="visualize")
        output_mode = "image" if render_type == "manim_image" else "video"
        request_config = MathAnimatorRequestConfig(
            output_mode=output_mode,  # type: ignore[arg-type]
            quality=visualize_config.quality,
            style_hint=visualize_config.style_hint,
            enable_visual_review=visualize_config.enable_visual_review,
        )

        llm_config = get_llm_config()
        workspace = context.runtime.workspace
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
        turn_id = str(
            context.metadata.get("turn_id", "") or context.session_id or "visualize-manim"
        )
        render_call_meta = build_trace_metadata(
            call_id=new_call_id("manim-render"),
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
            # 知识卡口径注入（2026-12-03 四链路同源）：与 math_animator 同一
            # 管线入口；未命中知识卡落入兜底教学边界块（Phase 6：没卡≠没边界）。
            from deeptutor.services.knowledge_cards.runtime_context import teaching_block
            from deeptutor.services.teaching_policy import (
                build_teaching_policy,
                policy_prompt_block,
            )

            question_text = str(context.user_message or "")
            overrides = getattr(context, "config_overrides", None)
            policy_block = policy_prompt_block(
                build_teaching_policy(
                    question_text,
                    overrides=overrides,
                    language=str(context.language or "zh"),
                ),
                mode="visual",
                language=str(context.language or "zh"),
            )
            card_block = teaching_block(
                question_text,
                mode="visual",
                overrides=overrides,
            )
            from deeptutor.services import teaching_context
            prepared = await teaching_context.for_turn(context, "visualize")
            await teaching_context.emit(stream, prepared, self.name, "concept_analysis")
            analysis = await pipeline.run_analysis(
                user_input=context.user_message,
                history_context=history_context,
                request_config=request_config,
                attachments=context.attachments,
                teaching_context="\n\n".join(
                    part for part in (policy_block, card_block, prepared.block) if part.strip()
                ),
            )
        timings["concept_analysis"] = round(time.perf_counter() - stage_start, 3)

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
                message=i18n.t("manim_code_prepared", "Manim code prepared."),
                source=self.name,
                stage="code_generation",
            )
        timings["code_generation"] = round(time.perf_counter() - stage_start, 3)

        async def _on_retry(retry_attempt) -> None:
            await stream.progress(
                message=i18n.t(
                    "manim_retry",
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
                    "manim_rendering",
                    (
                        f"Rendering {request_config.output_mode} "
                        f"with quality={request_config.quality}."
                    ),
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
            artifact_key = "manim_artifacts_one" if artifact_count == 1 else "manim_artifacts_many"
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
                "render_type": render_type,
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

    def _build_trace_bridge(self, stream: StreamBus, i18n: StatusI18n | None = None):
        async def _trace_bridge(update: dict[str, Any]) -> None:
            event = str(update.get("event", "") or "")
            stage = str(update.get("phase") or update.get("stage") or "analyzing")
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
