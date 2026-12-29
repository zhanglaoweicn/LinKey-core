"""Agent-loop submission tool for validated visualization envelopes."""

from __future__ import annotations

import html
import re
from typing import Any

from deeptutor.core.context import UnifiedContext
from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolParameter, ToolResult
from deeptutor.services.teaching_scene import scene_from_visualization

from .protocol import (
    REQUESTED_VISUALIZER_KEY,
    VISUALIZATION_RESULT_KEY,
    RendererRef,
    VisualizationEnvelope,
    VisualizationInteraction,
    VisualizationPayload,
    VisualizationPresentation,
)
from .registry import VisualizerRegistry, get_visualizer_registry


def _svg_answer_summary(payload: str) -> str:
    """从 SVG 里抽出明确的“答案：…”一行。

    2026-12-07 真机：模型提交的图里写“答案：C 70°”，但 description 却是
    一段自我纠错的草稿（“∠CDF=20°… 实际正确路径…”），学生看到的结论
    和图上答案互相矛盾。图里的答案行是模型最后画上去的，冲突时以它为准。
    """
    text = html.unescape(re.sub(r"<[^>]+>", "\n", payload))
    matches = re.findall(r"答案\s*[：:]\s*([^\n\r<]{1,60})", text)
    if not matches:
        return ""
    answer = re.split(r"[。；;]", matches[-1].strip(), maxsplit=1)[0].strip()
    return f"答案：{answer}" if answer else ""


class SubmitVisualizationTool(BaseTool):
    """The only commit point from the chat loop into the canvas protocol."""

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="submit_visualization",
            description=(
                "Validate and submit one complete visualization to LinKey's canvas. "
                "Call this after choosing an installed visualizer and generating its exact "
                "payload. If validation fails, repair the payload and call again."
            ),
            parameters=[
                ToolParameter(
                    name="visualizer",
                    type="string",
                    description=(
                        "Installed visualization type to render. Use one exact id "
                        "from the visualization protocol in the system prompt."
                    ),
                ),
                ToolParameter(
                    name="payload",
                    type="string",
                    description=(
                        "Complete raw payload in the selected type's declared format. "
                        "Do not wrap it in Markdown fences."
                    ),
                ),
                # 展示元数据不是渲染必需：模型常在写完 payload 后预算用尽，
                # 只差 title/description/alt_text 就被参数校验整条拒绝（2026-11-27）。
                # 允许缺省（envelope 里本来就是空串兜底），先让图出来。
                ToolParameter(
                    name="title", type="string", required=False, description="Short title."
                ),
                ToolParameter(
                    name="description",
                    type="string",
                    required=False,
                    description=(
                        "One sentence stating the conclusion the learner should take away "
                        "(the answer/result if the problem has one, otherwise the key "
                        "judgement). Fill it when you can."
                    ),
                ),
                ToolParameter(
                    name="alt_text",
                    type="string",
                    required=False,
                    description="Accessible description of the important visual content.",
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        context = kwargs.get("_visualize_context")
        if not isinstance(context, UnifiedContext):
            return ToolResult(content="Visualization context is unavailable.", success=False)
        registry = kwargs.get("_visualizer_registry")
        if not isinstance(registry, VisualizerRegistry):
            registry = get_visualizer_registry()

        visualizer_id = str(kwargs.get("visualizer") or "").strip().lower()
        requested = (
            str(
                kwargs.get("_requested_visualizer")
                or context.metadata.get(REQUESTED_VISUALIZER_KEY)
                or "auto"
            )
            .strip()
            .lower()
        )
        if requested != "auto" and visualizer_id != requested:
            return ToolResult(
                content=(
                    f"The user fixed the visualization type to '{requested}', but the "
                    f"submission used '{visualizer_id}'. Regenerate it as '{requested}'."
                ),
                success=False,
            )
        plugin = registry.get(visualizer_id)
        if plugin is None or not plugin.manifest.agentic:
            available = ", ".join(item.manifest.id for item in registry.agentic())
            return ToolResult(
                content=f"Visualizer '{visualizer_id}' is unavailable. Available: {available}",
                success=False,
            )

        raw = str(kwargs.get("payload") or "")
        ok, data, error = plugin.validate_payload(raw)
        repaired = False
        if visualizer_id == "geometry":
            from deeptutor.services.teaching_repair import _givens, repair_geometry, verify_geometry
            question = str(context.user_message or "")
            extra = "\n".join(str(kwargs.get(k) or "") for k in ("title","description","alt_text"))
            if ok:
                try:
                    verify_geometry(data,question,extra)
                except ValueError as exc:
                    ok, error = False, str(exc)
            if not ok:
                fixed = repair_geometry(raw,question,extra,plugin.validate_payload)
                if fixed is not None:
                    ok, data, repaired = True, fixed, True
        if not ok:
            return ToolResult(
                content=(
                    f"{plugin.manifest.display_name} payload validation failed: {error}. "
                    "Repair the concrete issue and submit the complete payload again."
                ),
                success=False,
                metadata={"visualizer": visualizer_id, "validation_error": error},
            )

        entry_url = ""
        if plugin.manifest.render_target == "iframe":
            entry_url = (
                f"/api/visualizers/{plugin.manifest.id}/assets/{plugin.manifest.renderer_entry}"
            )
        title = str(kwargs.get("title") or "").strip()[:160]
        description = str(kwargs.get("description") or "").strip()[:1000]
        if visualizer_id == "views3d":
            # 三视图的结论由程序算，卡片的 title/description 必须用同一份结果；
            # 否则模型会在卡片上写自己算的 9/14，而图里是 12/18，互相打架。
            from .views3d import summarize_views3d_payload

            summary = summarize_views3d_payload(str(kwargs.get("payload") or ""))
            if summary:
                title = "三视图（程序计算）"
                description = summary
        elif visualizer_id == "svg":
            # SVG 里已经画了“答案：…”，description 若与它冲突，以图为准。
            summary = _svg_answer_summary(str(data))
            if summary:
                description = summary
        envelope = VisualizationEnvelope(
            render_type=plugin.manifest.id,
            renderer=RendererRef(
                id=plugin.manifest.id,
                version=plugin.manifest.version,
                target=plugin.manifest.render_target,
                native_renderer=plugin.manifest.native_renderer,
                entry_url=entry_url,
            ),
            payload=VisualizationPayload(format=plugin.manifest.payload_format, data=data),
            presentation=VisualizationPresentation(
                title=title,
                description=description,
                alt_text=str(kwargs.get("alt_text") or "").strip()[:2000],
            ),
            interaction=VisualizationInteraction(
                events=["prompt", "resize"] if plugin.manifest.render_target == "iframe" else [],
            ),
            fallback={"renderer": "svg"} if visualizer_id != "svg" else {},
        )
        overrides = getattr(context, "config_overrides", None) or {}
        if not isinstance(overrides, dict):
            overrides = {}
        subject = str(
            overrides.get("subject")
            or context.metadata.get("subject")
            or (plugin.manifest.subjects[0] if plugin.manifest.subjects else "")
            or ""
        )
        grade_band = str(
            overrides.get("grade_band")
            or overrides.get("grade")
            or context.metadata.get("grade_band")
            or ""
        )
        try:
            scene = scene_from_visualization(
                envelope.model_dump(mode="json"),
                subject=subject,
                grade_band=grade_band,
                language=str(getattr(context, "language", "zh") or "zh"),
                question=str(getattr(context, "user_message", "") or ""),
            )
            envelope = envelope.model_copy(update={"teaching_scene": scene})
        except Exception:
            # The scene document is additive metadata; a malformed adapter
            # must never block an already-validated visualization submission.
            pass
        context.metadata[VISUALIZATION_RESULT_KEY] = envelope.model_dump(mode="json")
        return ToolResult(
            content=(
                f"Visualization accepted as {visualizer_id}. The canvas payload is committed. "
                "Finish without repeating the payload."
            ),
            metadata={
                "visualizer": visualizer_id,
                "schema_version": envelope.schema_version,
                "visualization_submitted": True,
                **({"geometry_repaired": True} if repaired else {}),
                **({"midpoint_repaired": True} if repaired and any(_givens(question)) else {}),
            },
        )


VISUALIZER_TOOL_TYPES: tuple[type[BaseTool], ...] = (SubmitVisualizationTool,)

__all__ = ["SubmitVisualizationTool", "VISUALIZER_TOOL_TYPES"]
