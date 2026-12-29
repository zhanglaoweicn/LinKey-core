# -*- coding: utf-8 -*-
"""独立解题器：不参考已有解法，输出「最终答案 + 关键步骤」JSON。

用途：`verify-solution` 的多模型交叉验证。现有 GradingAgent 的职责是批改，
输入里带着待验证的解法，容易顺着原解法走；这里单独起一个只解题、不看原解
的 agent，两个模型各自解一遍，再比对最终答案和关键步骤。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from deeptutor.agents.base_agent import BaseAgent
from deeptutor.agents.llm_json import extract_json

_BAND_LABEL = {
    "primary_low": "小学 1–2 年级",
    "primary_high": "小学 3–6 年级",
    "junior": "初中 7–9 年级",
    "senior_high": "高中 10–12 年级",
}

_SUBJECT_LABEL = {
    "math": "数学",
    "chinese": "语文",
    "english": "英语",
    "physics": "物理",
    "chemistry": "化学",
    "biology": "生物",
    "other": "其他",
}


class IndependentSolutionAgent(BaseAgent):
    """Solve a question independently and return structured steps."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        api_version: str | None = None,
        binding: str | None = None,
        language: str = "zh",
        **kwargs: Any,
    ):
        super().__init__(
            module_name="grading",
            agent_name="independent_solution",
            api_key=api_key,
            base_url=base_url,
            model=model,
            api_version=api_version,
            binding=binding,
            language=language,
            **kwargs,
        )
        prompt_file = Path(__file__).parent / "prompts" / "independent_solution.md"
        self._prompt = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else ""

    async def process(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """BaseAgent 抽象方法：兼容通用调用，实际走 solve。"""
        question = str(args[0] if args else kwargs.get("question_text") or "")
        return await self.solve(
            question,
            grade_band=str(kwargs.get("grade_band") or ""),
            subject=str(kwargs.get("subject") or ""),
            anchor_answer=str(kwargs.get("anchor_answer") or ""),
            anchor_source=str(kwargs.get("anchor_source") or ""),
        )

    async def solve(
        self,
        question_text: str,
        *,
        grade_band: str = "",
        subject: str = "",
        anchor_answer: str = "",
        anchor_source: str = "",
    ) -> dict[str, Any]:
        if not self._prompt:
            return {}
        prompt = (
            self._prompt
            .replace("{{ question_text }}", question_text or "")
            .replace("{{ grade_band }}", _BAND_LABEL.get(grade_band, "未提供（按题目难度自行判断）"))
            .replace("{{ subject_label }}", _SUBJECT_LABEL.get(subject, "未提供（按题目内容自行判断）"))
        )
        if str(anchor_answer or "").strip():
            source_label = str(anchor_source or "教辅/标准答案").strip()
            prompt += (
                "\n\n【已知标准答案锚点】\n"
                f"来源：{source_label}\n"
                f"标准答案：{str(anchor_answer).strip()}\n"
                "这是外部提供的已知答案锚点，可用于核对你的推导。"
                "请仍然独立写完步骤；若你的推导与锚点冲突，不要为了迎合锚点改写步骤，"
                "请保留你的独立结论，并在 confidence 中降低置信度、在最后一步说明冲突。"
            )
        chunks: list[str] = []
        async for chunk in self.stream_llm(
            user_prompt="",
            system_prompt="",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            model=self.get_model(),
            # kimi-k3.1-pro / doubao-seed-2.1-pro 支持 thinking.type=disabled；
            # JSON 阶段必须真正关掉 thinking，否则预算会被推理吃光。
            reasoning_effort="none",
            max_tokens=12000,
        ):
            chunks.append(chunk)
        raw = "".join(chunks)
        if "</think>" in raw:
            raw = raw.rsplit("</think>", 1)[-1].strip()
        try:
            data = extract_json(raw)
        except (json.JSONDecodeError, ValueError):
            self.logger.warning("independent solution - JSON parse failed: %s", raw[:300])
            return {}
        if not isinstance(data, dict):
            return {}
        steps_raw = data.get("steps")
        steps: list[dict[str, str]] = []
        if isinstance(steps_raw, list):
            for i, row in enumerate(steps_raw[:12], start=1):
                if not isinstance(row, dict):
                    continue
                claim = str(row.get("claim") or "").strip()
                expression = str(row.get("expression") or "").strip()
                result = str(row.get("result") or "").strip()
                if not (claim or expression or result):
                    continue
                steps.append({
                    "index": str(row.get("index") or i),
                    "claim": claim[:240],
                    "expression": expression[:240],
                    "result": result[:160],
                })
        final = str(data.get("final_answer") or "").strip()
        if not final and steps:
            final = steps[-1].get("result") or ""
        return {
            "final_answer": final[:200],
            "steps": steps,
            "confidence": data.get("confidence"),
        }
