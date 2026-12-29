"""Child-scoped writing assistant built on Co-Writer storage + LLM service.

Documents use LinKey's immutable ``CoWriterStorage`` JSON layout inside a
per-child workspace, so sibling profiles never share drafts.  Editing reuses
the unified LLM service; prompts cover rewrite / shorten / expand / 批改.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from deeptutor.co_writer.storage import CoWriterStorage
from deeptutor.services.path_service import PathService
from deeptutor.services.tutor_study.store import child_dir_name, resolve_child

_ACTION_PROMPTS: dict[str, str] = {
    "rewrite": "请在不改变原意的前提下重写下面的文字，使表达更通顺、条理更清楚。",
    "shorten": "请把下面的文字压缩到更精炼，保留关键信息与结论。",
    "expand": "请在保留原意的基础上补充必要的细节、例子或推理步骤。",
    "proofread": (
        "请批改下面的作文/文字：先逐条指出语法、用词、逻辑和结构问题（给出修改建议），"
        "再给出修改后的完整版本。"
    ),
    "polish": "请润色下面的文字，使语言更准确流畅，不改变事实与观点。",
}


def _child_ps(child_id: str, home: str | Any | None = None) -> PathService:
    from deeptutor.runtime.home import get_runtime_home

    base = Path(home or get_runtime_home())
    safe = child_dir_name(child_id)
    root = base / "data" / "user" / "tutor_children" / safe
    root.mkdir(parents=True, exist_ok=True)
    return PathService(workspace_root=root)


def _storage(child_id: str, home: str | Any | None = None) -> CoWriterStorage:
    return CoWriterStorage(path_service=_child_ps(child_id, home))


def list_documents(
    child_id: str,
    *,
    home: str | Any | None = None,
) -> list[dict[str, Any]]:
    child = resolve_child(child_id)
    return [doc.model_dump(mode="json") for doc in _storage(child, home).list_documents()]


def get_document(
    child_id: str,
    doc_id: str,
    *,
    home: str | Any | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    doc = _storage(child, home).load_document(doc_id)
    return doc.model_dump(mode="json") if doc else None


def create_document(
    child_id: str,
    *,
    title: str = "",
    content: str = "",
    home: str | Any | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    doc = _storage(child, home).create_document(title=title or None, content=content)
    return doc.model_dump(mode="json")


def save_document(
    child_id: str,
    doc_id: str,
    *,
    title: str | None = None,
    content: str | None = None,
    expected_revision: int | None = None,
    home: str | Any | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    storage = _storage(child, home)
    current = storage.load_document(doc_id)
    if current is None:
        return None
    if expected_revision is None:
        expected_revision = current.revision
    try:
        updated = storage.update_document(
            doc_id,
            title=title,
            content=content,
            expected_revision=expected_revision,
        )
    except Exception as exc:  # RevisionConflict
        raise ValueError(str(exc)) from exc
    return updated.model_dump(mode="json") if updated else None


def delete_document(
    child_id: str,
    doc_id: str,
    *,
    home: str | Any | None = None,
) -> bool:
    child = resolve_child(child_id)
    return bool(_storage(child, home).delete_document(doc_id))


async def edit_text(
    child_id: str,
    *,
    text: str,
    action: str = "rewrite",
    instruction: str = "",
    doc_id: str = "",
    subject: str = "",
    generator: Any = None,
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Revise/proofread text with the unified LLM service; optionally save."""
    child = resolve_child(child_id)
    clean_action = str(action or "rewrite").strip().lower()
    if clean_action not in _ACTION_PROMPTS:
        clean_action = "rewrite"
    body = str(text or "").strip()
    if not body:
        raise ValueError("text is required")
    prompt = (
        f"{_ACTION_PROMPTS[clean_action]}\n"
        + (f"学科：{subject}\n" if subject else "")
        + (f"额外要求：{instruction}\n" if str(instruction or "").strip() else "")
        + "\n原文：\n"
        + body[:12000]
    )
    if generator is not None:
        revised = await generator(prompt)
    else:
        from deeptutor.services.llm import complete

        revised = await complete(
            prompt,
            system_prompt="你是认真负责的中文/英文写作老师，直接给出修改结果与必要说明。",
            temperature=0.3,
            max_tokens=4096,
        )
    result_text = str(revised or "").strip()
    saved: dict[str, Any] | None = None
    if doc_id and result_text:
        doc = get_document(child, doc_id, home=home)
        if doc is not None:
            saved = save_document(
                child,
                doc_id,
                content=result_text,
                expected_revision=int(doc.get("revision") or 0),
                home=home,
            )
    return {
        "action": clean_action,
        "instruction": str(instruction or ""),
        "text": result_text,
        "document": saved,
    }




def extract_file_text(filename: str, data: bytes) -> str:
    """Extract readable text from an uploaded document (shared by writing/plan/import)."""
    name = str(filename or "").strip() or "document.txt"
    if not data:
        raise ValueError("文件为空")
    if len(data) > 20 * 1024 * 1024:
        raise ValueError("文件超过 20MB，请拆分后再导入")
    try:
        from deeptutor.utils.document_extractor import extract_text_from_bytes

        text = extract_text_from_bytes(
            name,
            data,
            max_bytes=20 * 1024 * 1024,
            max_chars=200_000,
        )
    except Exception as exc:  # noqa: BLE001 — surface a readable reason to the student
        raise ValueError(f"无法读取文件：{str(exc)[:160]}") from exc
    clean = str(text or "").strip()
    if not clean:
        raise ValueError("文件里没有可提取的文字")
    return clean


def import_document(
    child_id: str,
    *,
    filename: str,
    data: bytes,
    title: str = "",
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Import a local text/document file as a new writing draft.

    Reuses LinKey's multi-format document extractor (txt/md/docx/pdf/pptx/xlsx/
    epub) so students can bring in essays, notes or handouts without retyping.
    """
    child = resolve_child(child_id)
    name = str(filename or "").strip() or "document.txt"
    clean_text = extract_file_text(name, data)
    stem = Path(name).stem.strip()[:120] or "导入的文档"
    return create_document(
        child,
        title=str(title or "").strip() or stem,
        content=clean_text,
        home=home,
    )


async def transcribe_image(
    child_id: str,
    *,
    image_data_url: str,
    generator: Any = None,
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Transcribe an essay/note photo into editable text (no rewriting).

    Mirrors the existing homework vision transcription path: a dedicated vision
    model (or injected generator for tests) reads all visible text; the result
    is returned to the editor for the student to review before saving.
    """
    child = resolve_child(child_id)
    data = str(image_data_url or "")
    if not data.startswith("data:image/"):
        raise ValueError("缺少照片")
    if len(data) > 20 * 1024 * 1024:
        raise ValueError("照片太大，请压缩后重试")
    instruction = (
        "这是一张手写或印刷文字的照片（作文、读书笔记、草稿、讲义等）。"
        "只转写照片里所有可见文字，保留原有的段落和换行；公式用 LaTeX；"
        "不要改写、润色、补全、解答或评价。如果照片里没有可辨认的文字，text 返回空字符串。"
        '输出严格 JSON：{"text":"..."}'
    )
    prompt = instruction
    if generator is not None:
        raw = await generator(prompt, data)
    else:
        import asyncio
        import json as _json
        import re as _re

        from deeptutor.agents.homework_reader.homework_reader_agent import (
            select_vision_profile,
        )

        prof = select_vision_profile(min_output_tokens=512)
        if not prof or not prof.get("api_key"):
            raise ValueError("没有可用的读题视觉模型，请先在设置里配置视觉模型")
        from deeptutor.agents.homework_reader.homework_reader_agent import HomeworkReaderAgent

        agent = HomeworkReaderAgent(
            api_key=prof["api_key"],
            base_url=prof["base_url"] or None,
            model=prof["model"],
            binding=prof["binding"],
            vision_model=prof["model"],
        )
        agent.vision_max_tokens = prof.get("max_output_tokens")
        vision = str(agent.vision_model or prof["model"] or "")
        try:
            from deeptutor.agents.homework_reader.vision_pipeline import prepare_for_vision

            prepared = await prepare_for_vision(data, entry="read_single")
            data = prepared.image
        except Exception:  # noqa: BLE001 — preprocessing failure keeps the original photo
            pass
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": instruction},
                    {"type": "image_url", "image_url": {"url": data}},
                ],
            }
        ]
        chunks: list[str] = []

        async def _collect(reasoning_effort: str | None) -> str:
            chunks.clear()

            async def _run() -> None:
                async for chunk in agent.stream_llm(
                    "",
                    "",
                    messages=messages,
                    temperature=0.1,
                    model=vision,
                    max_tokens=2600,
                    reasoning_effort=reasoning_effort,
                    stage="transcribe_writing",
                ):
                    chunks.append(chunk)

            await asyncio.wait_for(_run(), timeout=60)
            return "".join(chunks).strip()

        try:
            raw = await _collect("none")
        except asyncio.TimeoutError as exc:
            raise ValueError("识别超时，请重拍一张更清晰的文字照片") from exc
        except Exception:
            try:
                raw = await _collect(None)
            except asyncio.TimeoutError as exc:
                raise ValueError("识别超时，请重拍一张更清晰的文字照片") from exc
            except Exception as exc:  # noqa: BLE001
                raise ValueError(f"识别失败：{str(exc)[:140]}") from exc
    if "</think>" in raw:
        raw = raw.rsplit("</think>", 1)[-1].strip()
    import json as _json
    import re as _re

    text = ""
    try:
        obj = _json.loads(raw)
        text = str(obj.get("text") or "") if isinstance(obj, dict) else ""
    except ValueError:
        field = _re.search(r'(?s)"text" *: *"(.*?)" *[}]? *$', raw.strip())
        if field:
            try:
                text = _json.loads(f'"{field.group(1)}"')
            except ValueError:
                text = field.group(1)
        else:
            text = raw
    clean = str(text or "").strip()
    return {
        "text": clean[:20000],
        "char_count": len(clean),
        "child_id": child,
    }


__all__ = [
    "create_document",
    "delete_document",
    "edit_text",
    "extract_file_text",
    "get_document",
    "import_document",
    "list_documents",
    "save_document",
    "transcribe_image",
]
