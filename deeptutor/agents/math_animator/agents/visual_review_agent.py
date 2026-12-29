"""Visual quality review stage for math animator outputs."""

from __future__ import annotations

import json

from deeptutor.agents.base_agent import BaseAgent
from deeptutor.core.context import Attachment
from deeptutor.core.trace import build_trace_metadata, new_call_id
from deeptutor.services.llm import supports_vision
from deeptutor.services.llm.structured_retry import json_with_reasoning_retry
from deeptutor.services.prompt.language import append_language_directive

from ..models import RenderResult, VisualReviewResult


class VisualReviewAgent(BaseAgent):
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        api_version: str | None = None,
        language: str = "zh",
    ) -> None:
        super().__init__(
            module_name="math_animator",
            agent_name="visual_review_agent",
            api_key=api_key,
            base_url=base_url,
            api_version=api_version,
            language=language,
        )

    async def process(
        self,
        *,
        user_input: str,
        output_mode: str,
        current_code: str,
        render_result: RenderResult,
        attachments: list[Attachment],
    ) -> VisualReviewResult:
        if not attachments:
            return VisualReviewResult(
                passed=True,
                summary="Visual review skipped because no review frames were available.",
                reviewed_frames=0,
            )

        model = self.get_model()
        if not supports_vision(self.binding, model):
            return VisualReviewResult(
                passed=True,
                summary="Visual review skipped because the current model does not support image inspection.",
                reviewed_frames=len(attachments),
            )

        system_prompt = self.get_prompt("system")
        user_template = self.get_prompt("user_template")
        if not system_prompt or not user_template:
            raise ValueError("VisualReviewAgent prompts are not configured.")

        user_prompt = user_template.format(
            user_input=user_input.strip(),
            output_mode=output_mode,
            reviewed_frames=len(attachments),
            render_json=json.dumps(
                render_result.model_dump(exclude={"visual_review"}), ensure_ascii=False, indent=2
            ),
            current_code=current_code,
        )
        messages = [
            {"role": "system", "content": append_language_directive(system_prompt, self.language)},
            {"role": "user", "content": user_prompt},
        ]
        async def _run(reasoning_effort: str | None) -> str:
            chunks: list[str] = []
            async for chunk in self.stream_llm(
                user_prompt=user_prompt,
                system_prompt=append_language_directive(system_prompt, self.language),
                messages=messages,
                attachments=attachments,
                response_format={"type": "json_object"},
                reasoning_effort=reasoning_effort,
                model=model,
                stage="render_output",
                trace_meta=build_trace_metadata(
                    call_id=new_call_id("math-visual-review"),
                    phase="render_output",
                    label="Visual quality review",
                    call_kind="math_visual_review",
                    trace_role="review",
                    trace_kind="llm_output",
                ),
            ):
                chunks.append(chunk)
            return "".join(chunks)

        payload = await json_with_reasoning_retry(_run, logger_instance=self.logger)
        if not payload:
            # 两轮都没给出结论。渲染本身已经成功，这里报 passed=False 会把一个
            # 不说话的模型拖进最多四轮修复+重渲染；但直接落到 model 默认值又等于
            # 宣称「检查过 reviewed_frames 帧、全部通过」——那几帧根本没被看过。
            # 明确写成「跳过评审」，两个谎言都不说。
            return VisualReviewResult(
                passed=True,
                summary="Visual review was skipped because the reviewer returned no verdict.",
                reviewed_frames=0,
            )
        payload.setdefault("reviewed_frames", len(attachments))
        return _normalize_review_result(payload, len(attachments))


def _normalize_review_result(payload: dict, frame_count: int) -> VisualReviewResult:
    """Validate model JSON while tolerating partial/legacy improvement rows."""
    data = dict(payload or {})
    raw_improvements = data.get("improvements")
    clean: list[dict[str, object]] = []
    if isinstance(raw_improvements, list):
        for item in raw_improvements:
            if not isinstance(item, dict):
                continue
            problem = str(item.get("problem") or "").strip()
            change = str(item.get("suggested_change") or "").strip()
            if not problem and not change:
                continue
            line_value = item.get("line_number")
            line_number: int | None = None
            try:
                if line_value is not None and str(line_value).strip().lstrip("-").isdigit():
                    candidate = int(line_value)
                    if candidate > 0:
                        line_number = candidate
            except (TypeError, ValueError):
                line_number = None
            clean.append(
                {
                    "problem": problem[:500],
                    "object_affected": str(item.get("object_affected") or "").strip()[:200],
                    "line_number": line_number,
                    "suggested_change": change[:500],
                    "severity": str(item.get("severity") or "").strip()[:20],
                }
            )
    data["improvements"] = clean
    data["reviewed_frames"] = data.get("reviewed_frames") or frame_count
    result = VisualReviewResult.model_validate(data)
    if not result.issues:
        result.issues = [item.problem for item in result.improvements if item.problem]
    return result


__all__ = ["VisualReviewAgent"]
