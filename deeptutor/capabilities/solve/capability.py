"""Deep Solve capability — problem solving driven by the chat agent loop.

There is no bespoke pipeline anymore. The chat agent loop IS the solver: this
capability marks the turn as solve mode and resolves a session id, then runs
the standard agentic chat pipeline. The solve loop capability
(:class:`deeptutor.capabilities.solve.loop.SolveLoopCapability`) mounts the
solve tools (``solve_plan`` / ``solve_finish_step`` / ``solve_replan``) plus a
curated built-in toolset
(``rag`` / unified ``exec`` / ``geogebra_analysis`` / …) and injects the
solver playbook; the in-memory :class:`SolveSession` holds the plan, the
per-step gate, and the replan budget.

Design axiom (shared with chat / mastery): the intelligence lives at the
loop's exit — the model plans and solves — while the deterministic spine
(commit to a plan, don't skip steps, bounded replan) is engine state read and
written through tools.
"""

from __future__ import annotations

import logging
import re
from typing import cast

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.capabilities.solve.session import DEFAULT_MAX_REPLANS
from deeptutor.core.capability_protocol import (
    StreamBusProtocol,
    TurnCapability,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.bootstrap.builtin_capabilities import builtin_capability_manifest
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.config.capabilities_settings import get_solve_params

logger = logging.getLogger(__name__)

_UNSAFE_ID_CHARS = re.compile(r"[^A-Za-z0-9_-]")

#: 没有显式配置时的解题推理强度。见 DeepSolveCapability.run 的实测记录。
SOLVE_DEFAULT_REASONING_EFFORT = "low"


def _sanitize(raw: str) -> str:
    cleaned = _UNSAFE_ID_CHARS.sub("_", raw).strip("_")
    return cleaned or "default"


def resolve_solve_session_id(context: UnifiedContext) -> str:
    """Resolve the in-memory session key for this solve turn.

    A solve turn is one-shot, so the turn id (falling back to the session /
    message id) is enough to scope the plan + replan budget; concurrent turns
    get distinct keys and never race.
    """
    raw = str(
        context.metadata.get("turn_id")
        or context.session_id
        or context.metadata.get("message_id")
        or "default"
    )
    return _sanitize(raw)


class DeepSolveCapability(TurnCapability):
    manifest = builtin_capability_manifest("deep_solve")

    async def run(self, context: UnifiedContext, stream: StreamBusProtocol) -> None:
        context.metadata["solve_mode"] = True
        context.metadata["solve_session_id"] = resolve_solve_session_id(context)
        # 一个工具都没开 → 这一轮是"直接讲解"：工具面清空（连自动挂载的
        # exec/workspace 也不给），配合轻量提示词一轮收尾。
        context.metadata["tools_disabled"] = not context.enabled_tools
        # Exact, single text-only problem. Do not ignore an image or a tool request.
        if not context.attachments and not context.enabled_tools:
            from deeptutor.services.teaching_repair import median_answer
            answer = median_answer(context.user_message or "")
            if answer:
                from deeptutor.core.stream import StreamEvent, StreamEventType
                for part in answer.splitlines(keepends=True):
                    if part:
                        await stream.emit(StreamEvent(type=StreamEventType.CONTENT,
                            source="deep_solve",stage="answer",content=part))
                return
        # Read the solve settings and forward them so the page actually drives
        # the loop: max_rounds → the loop's round budget, max_replans → the
        # SolveSession gate (via metadata, read in SolveLoopCapability),
        # temperature / max_tokens → the LLM calls.
        try:
            params = get_solve_params()
        except Exception as exc:  # pragma: no cover - defensive config read
            logger.warning("Failed to load solve params, using defaults: %s", exc)
            params = {}
        context.metadata["solve_max_replans"] = int(params.get("max_replans", DEFAULT_MAX_REPLANS))
        # 2026-11-27：解题轮次没显式配推理强度时用 "low"。模型自带的默认档位
        # 会把整轮输出预算耗在内部推理上——实测一道地理题 8 分钟未答完，
        # "low" 3.2 秒给出正确答案。用户/模型配置里写了 effort 就尊重它。
        try:
            from deeptutor.services.llm.config import get_llm_config

            configured = str(getattr(get_llm_config(), "reasoning_effort", "") or "").strip()
        except Exception:  # pragma: no cover - defensive config read
            configured = ""
        if not configured:
            context.metadata.setdefault("reasoning_effort", SOLVE_DEFAULT_REASONING_EFFORT)
        pipeline = AgenticChatPipeline(
            language=context.language,
            max_rounds=params.get("max_rounds"),
            temperature=params.get("temperature"),
            max_tokens=params.get("max_tokens"),
        )
        await pipeline.run(context, cast(StreamBus, stream))
        # 2026-11-25：移除旧的 k12 交叉核对脚注。它与前端 verify-solution
        # 自动卡片是两套独立引擎：曾出现“脚注说两个模型无法确认，下面卡片
        # 又说独立重解一致”的自相矛盾。现在统一以 verify-solution 卡片为准，
        # 避免同一道题重复调用模型、也避免两个结论打架。


__all__ = ["DeepSolveCapability", "resolve_solve_session_id"]
