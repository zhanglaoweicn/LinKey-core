"""Variant Generator Agent —— 错题变式出题（WP4 T4.4）。

同知识点、同错因陷阱、难度微调（易/同/难三档）；建模失败类错题的变式
必须带图构建环节（needs_diagram=true + diagram_hint，改造方案 14.4）。
沙箱验算在服务层（variants.py）做，不合格的变式直接丢弃。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from deeptutor.agents.base_agent import BaseAgent
from deeptutor.agents.llm_json import extract_json


class VariantGeneratorAgent(BaseAgent):
    """Generate practice variants for one mistake."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        language: str = "zh",
        **kwargs: Any,
    ):
        super().__init__(
            module_name="variant_generator",
            agent_name="variant_generator_agent",
            api_key=api_key,
            base_url=base_url,
            model=model,
            language=language,
            **kwargs,
        )
        prompt_file = Path(__file__).parent / "prompts" / "variants.md"
        self._prompt = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else ""
        if not self._prompt:
            self.logger.warning("variants prompt missing: %s", prompt_file)

    async def process(
        self,
        mistake: dict[str, Any],
        count: int = 3,
    ) -> list[dict[str, Any]]:
        """为一个错题生成 count 道变式。返回变式列表（空列表 = 生成失败）。"""
        prompt = (
            self._prompt
            .replace("{{ question_text }}", str(mistake.get("question_text") or ""))
            .replace("{{ child_answer }}", str(mistake.get("wrong_answer") or ""))
            .replace("{{ correct_answer }}", str(mistake.get("correct_answer") or ""))
            .replace("{{ error_tags }}", ", ".join(mistake.get("error_tags") or []) or "未标注")
            .replace("{{ subject }}", str(mistake.get("subject") or "other"))
            .replace("{{ grade_band }}", str(mistake.get("grade_band") or "primary_high"))
            .replace("{{ count }}", str(count))
        )
        if mistake.get("_teaching_context"):
            prompt += "\n\n" + mistake["_teaching_context"] + "\n保持原 JSON 结构，不要输出资料名称或学生历史。"
        response = await self._call_llm(prompt)
        try:
            data = extract_json(response)
        except (json.JSONDecodeError, ValueError):
            self.logger.warning("variants - JSON parse failed: %s", response[:300])
            return []
        return self._normalize(data.get("variants"), count)

    async def _call_llm(self, prompt: str, temperature: float = 0.6) -> str:
        messages = [{"role": "user", "content": prompt}]

        async def stream(reasoning_effort: str | None = None) -> str:
            chunks: list[str] = []
            async for chunk in self.stream_llm(
                user_prompt="",
                system_prompt="",
                messages=messages,
                temperature=temperature,
                model=self.get_model(),
                # 出题 JSON 不长，但推理模型默认 4096 token 会先被 <think>
                # 吃完，JSON 根本没机会输出（真机 2026-11-26：46s 后
                # variants=[]，日志只有一段截断的 think）。
                max_tokens=max(8192, int(self.get_max_tokens() or 0)),
                reasoning_effort=reasoning_effort,
            ):
                chunks.append(chunk)
            return "".join(chunks)

        try:
            return await stream("medium")
        except Exception as exc:  # noqa: BLE001 — 个别兼容端点不认 reasoning_effort
            text = str(exc).lower()
            if "reasoning" in text or "thinking" in text:
                return await stream(None)
            raise

    def _normalize(self, raw: Any, count: int) -> list[dict[str, Any]]:
        import logging

        out: list[dict[str, Any]] = []
        if not isinstance(raw, list):
            return out
        for v in raw[:count]:
            if not isinstance(v, dict):
                continue
            text = str(v.get("text") or "").strip()
            answer = str(v.get("answer") or "").strip()
            if not text or not answer:
                continue
            difficulty = v.get("difficulty")
            out.append({
                "text": text,
                "answer": answer,
                "difficulty": difficulty if difficulty in ("easier", "same", "harder") else "same",
                "needs_diagram": bool(v.get("needs_diagram")),
                "diagram_hint": str(v.get("diagram_hint") or ""),
            })
        if not out:
            logging.getLogger(__name__).warning("variants normalized to empty")
        return out
