"""The agent that writes a Remotion lesson (Lesson.tsx) against the shipped kit."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any

from deeptutor.agents.base_agent import BaseAgent
from deeptutor.core.trace import build_trace_metadata, new_call_id
from deeptutor.services.prompt.language import append_language_directive

from .narration import NarrationLine
from .lesson_spec import normalize_lesson_spec
from .runtime import ASSETS_DIR

_JSON_BLOCK = re.compile(r"```json[ \t]*\n(.*?)\n```", re.S)
_TSX_BLOCK = re.compile(r"```(?:tsx|typescript|ts|jsx)[ \t]*\n(.*?)\n```", re.S)


@dataclass
class LessonDraft:
    title: str
    summary: str
    code: str
    raw: str
    narration: list[NarrationLine] = field(default_factory=list)
    #: 本题真实存在的理想化/近似（"忽略空气阻力"等）；没有就是空列表。
    model_limits: list[str] = field(default_factory=list)
    #: 可选插图（结构类）：{"prompt": "...", "alt": "..."}；宿主生成图片后注入。
    illustration: dict[str, str] = field(default_factory=dict)
    #: 场景 JSON 模式（2026-12-05）：模型只输出场景 spec，不写 TSX。
    spec: dict[str, Any] | None = None
    #: 规范化时的修复/丢弃记录（2026-12-08）；用于日志与修复轮反馈。
    spec_diagnostics: list[dict[str, Any]] = field(default_factory=list)


def parse_spec_draft(reply: str) -> LessonDraft:
    """Parse the JSON scene spec; no TSX, no kit source in the model prompt."""
    from deeptutor.agents.llm_json import extract_json

    try:
        spec = extract_json(reply)
    except (json.JSONDecodeError, ValueError):
        spec = None
    if not isinstance(spec, dict):
        return LessonDraft(title="", summary="", code="", raw=reply)
    normalized = normalize_lesson_spec(spec)
    diagnostics = [item.as_dict() for item in normalized.diagnostics]
    if normalized.spec is None:
        return LessonDraft(
            title="",
            summary="",
            code="",
            raw=reply,
            spec=None,
            spec_diagnostics=diagnostics,
        )
    clean = normalized.spec
    narration = [
        NarrationLine(str(item["id"]).strip(), str(item["text"]).strip())
        for item in clean.get("narration") or []
        if isinstance(item, dict)
        and str(item.get("id") or "").strip()
        and str(item.get("text") or "").strip()
    ]
    limits = [
        str(item).strip()[:60]
        for item in (clean.get("model_limits") or [])
        if isinstance(item, str) and str(item).strip()
    ][:3]
    return LessonDraft(
        title=str(clean.get("title") or "").strip()[:120],
        summary=str(clean.get("summary") or "").strip()[:600],
        code="",
        raw=reply,
        narration=narration,
        model_limits=limits,
        spec=clean,
        spec_diagnostics=diagnostics,
    )


def parse_draft(reply: str) -> LessonDraft:
    """Pull the meta block and the longest code block out of a reply; empty code means unusable."""
    blocks = _TSX_BLOCK.findall(reply)
    code = max(blocks, key=len).strip() if blocks else ""
    meta: dict[str, Any] = {}
    match = _JSON_BLOCK.search(reply)
    if match:
        try:
            loaded = json.loads(match.group(1))
            meta = loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            meta = {}
    limits = [
        str(item).strip()[:60]
        for item in (meta.get("model_limits") or [])
        if isinstance(item, str) and str(item).strip()
    ][:3]
    raw_ill = meta.get("illustration")
    illustration: dict[str, str] = {}
    if isinstance(raw_ill, dict):
        prompt = str(raw_ill.get("prompt") or "").strip()
        if prompt:
            labels = [
                str(item).strip()[:20]
                for item in (raw_ill.get("labels") or [])
                if isinstance(item, str) and str(item).strip()
            ][:8]
            illustration = {
                "prompt": prompt[:500],
                "alt": str(raw_ill.get("alt") or "").strip()[:120],
                "labels": labels,  # type: ignore[dict-item]
            }
    narration = [
        NarrationLine(str(item["id"]).strip(), str(item["text"]).strip())
        for item in meta.get("narration") or []
        if isinstance(item, dict)
        and str(item.get("id") or "").strip()
        and str(item.get("text") or "").strip()
    ]
    return LessonDraft(
        title=str(meta.get("title") or "").strip(),
        summary=str(meta.get("summary") or "").strip(),
        code=code,
        raw=reply,
        narration=narration,
        model_limits=limits,
        illustration=illustration,
    )


class LessonWriterAgent(BaseAgent):
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        api_version: str | None = None,
        language: str = "zh",
    ) -> None:
        super().__init__(
            module_name="video_lesson",
            agent_name="lesson_writer",
            api_key=api_key,
            base_url=base_url,
            api_version=api_version,
            language=language,
        )
        self._messages: list[dict[str, str]] = []

    def _subject_partial_prompt(self, subject: str) -> str:
        """Optional subject-specific addendum (prompts/<lang>/subjects/<subject>.md)."""
        key = str(subject or "").strip().lower()
        if not key:
            return ""
        lang = "zh" if self.language.startswith("zh") else "en"
        path = Path(__file__).parent / "prompts" / lang / "subjects" / f"{key}.md"
        try:
            return path.read_text(encoding="utf-8").strip() if path.exists() else ""
        except OSError:
            return ""

    def start(
        self,
        *,
        user_input: str,
        history: str,
        teaching_context: str = "",
        subject: str = "",
    ) -> None:
        system = self.get_prompt("system")
        template = self.get_prompt("user_template")
        if not system or not template:
            raise ValueError("LessonWriterAgent prompts are not configured.")
        # The kit source holds braces, so it is spliced in rather than str.format-ed.
        system = system.replace(
            "{kit_source}", (ASSETS_DIR / "kit.tsx").read_text(encoding="utf-8")
        )
        partial = self._subject_partial_prompt(subject)
        if partial:
            system = f"{system}\n\n{partial}"
        # 中文提问时，这里的 system 是英文模板 + kit 源码，模型容易顺着英文写讲解。
        system = append_language_directive(system, self.language)
        user = template.format(user_input=user_input.strip(), history=history.strip() or "-")
        # 知识卡口径块（2026-12-03 四链路同源）：与内置微课预生成同一套口径
        # （scripts/build_builtin_lessons.py 的 build_lesson_prompt），讲法同源。
        if teaching_context.strip():
            user = f"{user}\n\n{teaching_context.strip()}"
        self._messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def start_spec(
        self,
        *,
        user_input: str,
        history: str,
        teaching_context: str = "",
        subject: str = "",
        animation_mode: bool = False,
    ) -> None:
        """Scene-JSON mode: no kit source, only the compact schema prompt."""
        prompt_file = Path(__file__).parent / "prompts" / ("zh" if self.language.startswith("zh") else "en") / "scene_spec.md"
        system = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else ""
        if not system:
            raise ValueError("scene_spec prompt is not configured.")
        partial = self._subject_partial_prompt(subject)
        if partial:
            system = f"{system}\n\n{partial}"
        from .animation_library import animation_prompt
        # For equinox shadows use a compact director; let the model author
        # the data and focus sequence rather than generating SVG coordinates.
        if (not history and not teaching_context and re.search("春分|秋分", user_input)
                and re.search("影长|影子|杆影", user_input)):
            animation_mode = True
        if not history and not teaching_context and re.search("光滑斜面|平抛|碰撞|动量守恒", user_input):
            animation_mode = True
        if animation_mode and self.language.startswith("zh"):
            system = """你是初中微课教师。按知识点自主设计一节4幕动画课，每幕3句短旁白，首幕引入、中间解释、最后迁移练习。直接返回一个完整 JSON，避免长篇推理。不画几何图，不输出代码，不需要自行设计画面坐标。
结构为 {"title":"课名","summary":"简述","narration":[{"id":"s1","text":"第一句。第二句。第三句。"}],"scenes":[{"voice":"s1","heading":"标题","kicker":"短标签","frames":360,"blocks":[{"type":"text","text":"一句要点"}],"beats":[{"say":"第一句。","reveal":[0],"focus":0},{"say":"第二句。","reveal":[],"focus":0},{"say":"第三句。","reveal":[],"focus":0}],"animation":{}}]}。四幕用不同voice，旁白每句12至22字，纯口语中文。每幕自行选择恰当组件，明确输出 intent、component、params 和 actions，不要省略字段。重点讲清知识，按内容选择不同表现形式，每拍对准实际讲解对象，先提问再给答案。"""
        if subject == "physics" and animation_mode:
            system = system.replace("初中微课教师", "物理微课教师")
        system += "\n\n" + animation_prompt()
        # 默认链路（DEEPTUTOR_VIDEO_SCENE_SPEC=1）走这里，不是上面的 start()。
        system = append_language_directive(system, self.language)
        user = user_input.strip()
        if history.strip():
            user += f"\n\n【对话上下文】\n{history.strip()[:2000]}"
        if teaching_context.strip():
            user = f"{user}\n\n{teaching_context.strip()}"
        self._messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def share_conversation(self, other: "LessonWriterAgent") -> None:
        """Use ``other``'s conversation (same list), so either agent can write the next draft."""
        self._messages = other._messages

    def add_feedback(self, *, previous: str, stage: str, errors: list[str]) -> None:
        """Keep the failed reply in the conversation and ask for a fix."""
        template = self.get_prompt("retry_template") or "{stage}\n{errors}"
        listed = "\n".join(f"- {e}" for e in errors[:20]) or "- (no detail)"
        self._messages += [
            {"role": "assistant", "content": previous},
            {"role": "user", "content": template.format(stage=stage, errors=listed)},
        ]

    async def write(self, *, attempt: int) -> LessonDraft:
        chunks: list[str] = []
        async for chunk in self.stream_llm(
            user_prompt="",
            system_prompt="",
            messages=self._messages,
            stage="code_generation",
            # 写课件是长代码任务，模型默认会花大量 token 先推演旁白；
            # 低推理档把预算留给真正的 TSX 输出，避免 4 分钟还没出代码。
            reasoning_effort="low",
            trace_meta=build_trace_metadata(
                call_id=new_call_id("video-lesson"),
                phase="code_generation",
                label="Write lesson" if attempt == 1 else f"Fix lesson (attempt {attempt})",
                call_kind="video_lesson_code",
                trace_role="generate" if attempt == 1 else "repair",
                trace_kind="llm_output",
                attempt=attempt,
            ),
        ):
            chunks.append(chunk)
        return parse_draft("".join(chunks))

    async def write_spec(self, *, attempt: int) -> LessonDraft:
        """Generate only a JSON scene spec (compact prompt, no 96KB kit source)."""
        chunks: list[str] = []
        async for chunk in self.stream_llm(
            user_prompt="",
            system_prompt="",
            messages=self._messages,
            stage="code_generation",
            # 课件主模型是 deepseek：它不支持 thinking.type=disabled
            # （设 "none" 直接 400），只能降到 "low" 并给足输出预算。
            reasoning_effort="low",
            # 3 问长题在 6000 token 内常常只够推演、没余量输出 JSON；
            # 16000 给 scene spec 留出实际输出空间。
            max_tokens=16000,
            trace_meta=build_trace_metadata(
                call_id=new_call_id("video-spec"),
                phase="code_generation",
                label="Write scene spec" if attempt == 1 else f"Fix scene spec (attempt {attempt})",
                call_kind="video_lesson_spec",
                trace_role="generate" if attempt == 1 else "repair",
                trace_kind="llm_output",
                attempt=attempt,
            ),
        ):
            chunks.append(chunk)
        # Some streaming providers include a reasoning prefix, sometimes
        # truncated before the answer. Never feed that prefix to the JSON
        # extractor or the repair conversation.
        answer = re.sub(r"^\s*<think>.*?(?:</think>|\Z)", "", "".join(chunks), flags=re.S).strip()
        return parse_spec_draft(answer)

    async def process(self, *, attempt: int = 1) -> LessonDraft:
        return await self.write(attempt=attempt)


__all__ = ["LessonDraft", "LessonWriterAgent", "parse_draft", "parse_spec_draft"]
