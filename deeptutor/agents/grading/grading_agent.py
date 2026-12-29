"""Grading Agent —— 批改判定（WP3 T3.4 生成-验证分离的"生成"侧）。

输入题干 + 孩子手写作答 → 判定对错、给出正确答案与错因标签（5 类枚举）。
独立验证（算术沙箱）在 services/mistakes/grading.py 的服务层做。
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from deeptutor.agents.base_agent import BaseAgent
from deeptutor.agents.llm_json import extract_json

ERROR_TAG_VALUES = (
    "concept_confusion",
    "calculation",
    "misread",
    "modeling_failure",
    "reasoning_break",
)

#: 学段 / 学科 → prompt 里的说法（与 homework_reader 同一套词）。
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

#: 模型可能用来表达"是/否"的字面量。只认这几个，其余一律当"没给判定"。
_TRUE_WORDS = frozenset({"true", "yes", "对", "正确", "是"})
_FALSE_WORDS = frozenset({"false", "no", "错", "错误", "不对", "否"})


class GradingAgent(BaseAgent):
    """Grade a child's answer: verdict + correct answer + error tags."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        language: str = "zh",
        **kwargs: Any,
    ):
        super().__init__(
            module_name="grading",
            agent_name="grading_agent",
            api_key=api_key,
            base_url=base_url,
            model=model,
            language=language,
            **kwargs,
        )
        prompt_file = Path(__file__).parent / "prompts" / "grading.md"
        self._prompt = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else ""
        if not self._prompt:
            self.logger.warning("grading prompt missing: %s", prompt_file)

    async def process(
        self,
        question_text: str,
        child_answer: str,
        *,
        question_latex: str = "",
        grade_band: str = "",
        subject: str = "",
        image_base64: str = "",
        reasoning_effort: str | None = None,
        max_tokens: int | None = None,
        anchor_answer: str = "",
        anchor_source: str = "",
        step_rubric: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """判一道题。返回 ``{correct, correct_answer, error_tags, explanation,
        confidence}``；error_tags 取值限定在 5 类枚举内。

        ``correct`` 是**三态**：True / False / None。None = 模型没给出判定，
        不等于判错 —— 见 ``_normalize`` 的说明。

        ``grade_band`` / ``subject`` 空串时走"按题目难度自行判断"，
        不默认成小学/数学：默认值比空值更糟，它会让一份高中物理卷被按
        "小学算术"的宽容度批改（"单位没写不扣""过程对结果错算对"）。

        ``image_base64``：错题台账里这道题的原卷裁切图（裸 base64，无 data
        前缀）。读题转写的文字题面可能有误（负号/数字/条件丢失，2026-11-20
        实测：文字版丢负号导致学生按真题作答被判错），因此带图批改时**图是
        唯一可信题面**，与文字冲突一律按图；判错结论必须能在图上指出依据。
        """
        prompt = (
            self._prompt
            .replace("{{ question_text }}", question_text or "")
            .replace("{{ question_latex }}", question_latex or question_text or "")
            .replace("{{ child_answer }}", child_answer or "（空白/未作答）")
            .replace("{{ grade_band }}", _BAND_LABEL.get(grade_band, "未提供（按题目难度自行判断）"))
            .replace("{{ subject_label }}", _SUBJECT_LABEL.get(subject, "未提供（按题目内容自行判断）"))
        )
        if str(anchor_answer or "").strip():
            source_label = str(anchor_source or "教辅/标准答案").strip()
            prompt += (
                "\n\n【已知标准答案锚点】\n"
                f"来源：{source_label}\n"
                f"标准答案：{str(anchor_answer).strip()}\n"
                "请将待验证解法与这个已知锚点对照；若解法结论与锚点冲突，"
                "请在 correct 中判为 false 并在 explanation 说明冲突，除非题目/解法明显表明锚点有误。"
            )
        if isinstance(step_rubric, dict) and step_rubric.get("items"):
            from deeptutor.services.step_grading import format_rubric_prompt

            prompt += format_rubric_prompt(step_rubric)
        image_b64 = (image_base64 or "").strip()
        ocr_text = ""
        if image_b64:
            # data URL 里可能带着前缀，统一剥掉再拼
            if image_b64.startswith("data:"):
                image_b64 = image_b64.partition(",")[2]
            # 统一视觉网关（2026-12-04）：PRIMARY 通道先做文档矫正，再取 OCR 文本
            # 作参考；LEGACY 通道原样直传，行为与改造前完全一致。
            # 这里 MUST 是"叠加"而非"替代" —— 下面的图批改纪律仍然成立：图是唯一
            # 可信题面，OCR 文本只帮模型对准符号/负号/指数（手写答案的转写尤其有用）。
            try:
                from deeptutor.agents.homework_reader.vision_pipeline import (
                    ocr_reference_text,
                    prepare_for_vision,
                )

                _image_url = f"data:image/jpeg;base64,{image_b64}"
                prepared = await prepare_for_vision(_image_url, entry="grading")
                if prepared.straightened:
                    image_b64 = prepared.image.partition(",")[2]
                reference = await ocr_reference_text(prepared.image, entry="grading")
                if reference.ok:
                    ocr_text = reference.text.strip()
            except Exception:  # noqa: BLE001 — 预处理/OCR 绝不挡批改
                self.logger.debug("grading vision pipeline failed", exc_info=True)
            prompt += (
                "\n\n【原卷图批改纪律】本题附有原卷裁切图。原卷图是唯一可信的题面："
                "若图与上方文字题面有任何不一致（符号、正负号、数字、条件、图形），"
                "一律**以图为准**重新审题后再判定；并在 explanation 开头注明"
                "「题面文字与原卷图不一致，已按图批改」。判'错'时必须能在图中指出"
                "对应依据；若依据只存在于（可能有误的）文字题面里，请改判 None 并说明。"
            )
            if ocr_text:
                prompt += (
                    "\n\n【OCR 转写参考（机器识别，可能有误）】\n"
                    f"{ocr_text[:1500]}\n"
                    "以上是机器对同一张图做的文字识别，用于帮你定位题面符号、负号、"
                    "指数、数字与学生笔迹。**与图像冲突时一律以图像为准**，不得据这段"
                    "文字新增图中不存在的条件，也不得把它当作学生的作答内容之外的信息源。"
                )
        response = await self._call_llm(
            prompt,
            image_base64=image_b64,
            reasoning_effort=reasoning_effort,
            max_tokens=max_tokens,
        )
        try:
            data = extract_json(response)
        except (json.JSONDecodeError, ValueError):
            # Some reasoning models exhaust the budget before emitting a verdict.
            # Retry only this failure once, retaining the image and the rubric.
            if "<think>" not in response or reasoning_effort is not None:
                self.logger.warning("grading - invalid output")
                return {}
            retry = await self._call_llm(
                prompt + "\n仅输出最终批改JSON。先核对选项和推导是否相符。条件不全时 correct 为 null。",
                image_base64=image_b64, reasoning_effort="none", max_tokens=max_tokens or 4096,
            )
            try:
                data = extract_json(retry)
            except (ValueError, json.JSONDecodeError):
                return {}
        return _normalize(data)

    async def _call_llm(
        self,
        prompt: str,
        temperature: float = 0.1,
        image_base64: str = "",
        *,
        reasoning_effort: str | None = None,
        max_tokens: int | None = None,
    ) -> str:
        if image_base64:
            # 与 homework_reader 同一模式：content 数组带 image_url 部件。
            # 批改判分是关键路径，读图失败不该静默降级成文字批改——
            # 交给上层按 agent 异常处理（走"没判准"安全路径）。
            messages = [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": "data:image/jpeg;base64," + image_base64},
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ]
        else:
            messages = [{"role": "user", "content": prompt}]
        chunks: list[str] = []
        async for chunk in self.stream_llm(
            user_prompt="",
            system_prompt="",
            messages=messages,
            temperature=temperature,
            model=self.get_model(),
            **({"reasoning_effort": reasoning_effort} if reasoning_effort else {}),
            **({"max_tokens": max_tokens} if max_tokens else {}),
        ):
            chunks.append(chunk)
        return "".join(chunks)


def _coerce_correct(raw: Any) -> bool | None:
    """模型给的 ``correct`` → 三态。

    **这是本模块最容易出事的一行。** 原实现是 ``bool(data.get("correct"))``，
    于是"模型没给这个字段"与"模型明确判错"在类型上无法区分 —— 两者都变成 False。
    下游链条把它放大成真伤害：

        bool(None) → False → 路由 `correct is False` 命中 → 入库错题本
        → 进复习调度（SpacedRepetitionScheduler）→ 进家长报告

    也就是说，一次**没判定**会被记成一次**答错**，并让孩子三天后重做一道他答对的题。
    这里只认真正的布尔与明确的"对/错"字面量，其余（缺字段、null、模型写"不确定"）
    一律 None —— 让上层走"没判准"而不是"判错"。
    """
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        token = raw.strip().lower()
        if token in _TRUE_WORDS:
            return True
        if token in _FALSE_WORDS:
            return False
    return None


def _normalize(data: dict[str, Any]) -> dict[str, Any]:
    tags_raw = data.get("error_tags") or []
    if isinstance(tags_raw, str):
        tags_raw = [tags_raw]
    tags = [t for t in (str(x).strip() for x in tags_raw) if t in ERROR_TAG_VALUES]
    correct = _coerce_correct(data.get("correct"))
    if correct is False and not tags:
        # 判错但没给标签 → 兜底归入计算失误（最常见），避免空标签。
        # 只有 **明确判错** 才兜底：correct 为 None 时给"计算失误"等于替模型编了个结论。
        tags = ["calculation"]
    if correct is True:
        # 判对时错因标签没有意义，留着会让判定条显示"对 + 计算失误"这种自相矛盾的组合
        tags = []
    try:
        raw_confidence = data.get("confidence")
        confidence = 0.0 if isinstance(raw_confidence, bool) else float(raw_confidence)
        if not 0 <= confidence <= 1:
            confidence = 0.0
    except (TypeError, ValueError, OverflowError):
        confidence = 0.0
    # 逐项拆陷阱（2026-11-06 WorkBuddy 格式采纳 P2）：选择题判错时的
    # 选项级错法诊断。泄答闸门：诊断文本里出现正确答案（或其片段）的整条丢弃——
    # 该字段会出现在孩子还没对答案的场景里。
    correct_answer = str(data.get("correct_answer") or "")
    raw_diags = data.get("option_diagnoses")
    diagnoses: list[dict[str, str]] = []
    if correct is False and isinstance(raw_diags, list):
        for item in raw_diags[:4]:
            if not isinstance(item, dict):
                continue
            option = str(item.get("option") or "").strip()[:2]
            diagnosis = str(item.get("diagnosis") or "").strip()[:120]
            if not option or not diagnosis:
                continue
            if correct_answer and correct_answer[:6] and correct_answer[:6] in diagnosis:
                continue
            diagnoses.append({"option": option, "diagnosis": diagnosis})
    raw_knowledge = data.get("knowledge") or []
    if isinstance(raw_knowledge, str):
        raw_knowledge = [raw_knowledge]
    knowledge: list[str] = []
    if isinstance(raw_knowledge, list):
        for item in raw_knowledge[:3]:
            label = str(item or "").strip()[:40]
            if label and label not in knowledge:
                knowledge.append(label)
    raw_step_scores = data.get("step_scores")
    step_scores = [
        dict(item) for item in raw_step_scores[:12]
        if isinstance(item, dict)
    ] if isinstance(raw_step_scores, list) else []
    partial_score = data.get("partial_score") if isinstance(data.get("partial_score"), dict) else None
    return {
        "correct": correct,
        "correct_answer": correct_answer,
        "error_tags": tags,
        "explanation": str(data.get("explanation") or ""),
        "option_diagnoses": diagnoses,
        "knowledge": knowledge,
        "confidence": max(0.0, min(1.0, confidence)),
        "step_scores": step_scores,
        "partial_score": partial_score,
    }
