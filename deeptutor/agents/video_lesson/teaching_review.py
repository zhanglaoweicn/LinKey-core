"""Independent teaching review for scene-spec video lessons.

The deterministic gates (``content_check`` / ``leak_check`` / ``layout_check``)
catch mechanical mistakes. This module adds a second, independent model pass
that compares the lesson draft with the teaching reference (knowledge card
context / question) and returns structured issues for one repair round.

Design constraints:
* Use the configured task model via ``task_model_agent`` when available. If no
  task model is configured or the call fails, return no issues (fail-open):
  review must never block a lesson or add an unexpected main-model bill.
* Only clear factual / math / scope contradictions are errors; clarity and
  pacing suggestions are warnings and are recorded without forcing a rewrite.
* Review runs at most once per lesson (caller tracks that); the writer/model is
  independent from the reviewer prompt.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from deeptutor.agents.base_agent import BaseAgent
from deeptutor.services.model_selection.task_agent import task_model_agent

_MAX_ISSUES = 8
_MAX_MESSAGE = 400
_MAX_FIX = 400
_MAX_SPEC_CHARS = 16000
_MAX_REFERENCE_CHARS = 6000


class TeachingReviewAgent(BaseAgent):
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        api_version: str | None = None,
        language: str = "zh",
    ) -> None:
        super().__init__(
            module_name="video_lesson",
            agent_name="teaching_review",
            api_key=api_key,
            base_url=base_url,
            api_version=api_version,
            language=language,
        )

    async def process(
        self, *, reference: str = "", spec_json: str = "", **_kwargs: Any
    ) -> str:
        """BaseAgent entry point."""
        return await self.review(reference=reference, spec_json=spec_json)

    async def review(self, *, reference: str, spec_json: str) -> str:
        system = self.get_prompt("system")
        template = self.get_prompt("user_template")
        if not system or not template:
            raise ValueError("TeachingReviewAgent prompts are not configured.")
        user = template.format(
            reference=str(reference or "")[:_MAX_REFERENCE_CHARS],
            spec_json=str(spec_json or "")[:_MAX_SPEC_CHARS],
        )
        chunks: list[str] = []
        async for chunk in self.stream_llm(
            user_prompt=user,
            system_prompt=system,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_tokens=1800,
            stage="teaching_review",
        ):
            chunks.append(chunk)
        return "".join(chunks)


def _clean_text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def normalize_review_payload(payload: Any) -> list[dict[str, str]]:
    """Validate reviewer JSON into a bounded, deterministic issue list."""
    if not isinstance(payload, dict):
        return []
    raw_issues = payload.get("issues")
    if not isinstance(raw_issues, list):
        return []
    issues: list[dict[str, str]] = []
    for item in raw_issues[:_MAX_ISSUES]:
        if not isinstance(item, dict):
            continue
        message = _clean_text(item.get("message"), _MAX_MESSAGE)
        if not message:
            continue
        severity = _clean_text(item.get("severity"), 16).lower()
        if severity not in {"error", "warn", "info"}:
            severity = "warn"
        issue = {
            "severity": severity,
            "category": _clean_text(item.get("category"), 32) or "teaching",
            "path": _clean_text(item.get("path"), 120),
            "message": message,
            "fix": _clean_text(item.get("fix"), _MAX_FIX),
        }
        issues.append(issue)
    return issues


def _strip_images(node: Any) -> Any:
    if isinstance(node, str):
        if node.startswith("data:"):
            return "[image]"
        return node
    if isinstance(node, dict):
        return {key: _strip_images(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_strip_images(item) for item in node]
    return node


def compact_spec_for_review(spec: dict[str, Any]) -> str:
    """Serialize the scene spec without inline image bytes or huge fields."""
    clean = _strip_images(spec)
    text = json.dumps(clean, ensure_ascii=False)
    return text[:_MAX_SPEC_CHARS]


def build_reference_text(question: str, teaching_context: str) -> str:
    parts = []
    if str(question or "").strip():
        parts.append("【题目/任务】\n" + str(question).strip()[:3000])
    if str(teaching_context or "").strip():
        parts.append("【教学口径/参考资料】\n" + str(teaching_context).strip()[:4000])
    return "\n\n".join(parts)[:_MAX_REFERENCE_CHARS]


async def review_lesson_spec(
    spec: dict[str, Any],
    *,
    reference: str,
    language: str = "zh",
    timeout_s: float = 60.0,
) -> tuple[list[dict[str, str]], str]:
    """Review a scenario spec independently; returns ``(issues, skip_reason)``."""
    if not isinstance(spec, dict) or not str(reference or "").strip():
        return [], "no-input"
    agent = task_model_agent(
        lambda **kwargs: TeachingReviewAgent(language=language, **kwargs)
    )
    if agent is None:
        return [], "no-task-model"
    try:
        raw = await asyncio.wait_for(
            agent.review(
                reference=reference,
                spec_json=compact_spec_for_review(spec),
            ),
            timeout=timeout_s,
        )
    except asyncio.TimeoutError:
        return [], "timeout"
    except Exception as exc:  # noqa: BLE001 — advisory check must never block
        return [], f"error:{type(exc).__name__}"
    try:
        from deeptutor.agents.llm_json import extract_json

        payload = extract_json(raw)
    except Exception:  # noqa: BLE001
        return [], "bad-json"
    return normalize_review_payload(payload), ""


__all__ = [
    "TeachingReviewAgent",
    "build_reference_text",
    "compact_spec_for_review",
    "normalize_review_payload",
    "review_lesson_spec",
]
