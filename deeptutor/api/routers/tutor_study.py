"""LinkTutor student-shell API: practice bank, plans, review books, reading, writing.

All state is scoped by ``child_id`` (the active local learning profile).  The
router only exposes LinkTutor-shaped endpoints under ``/api/tutor``; upstream
frontend pages are intentionally not reused.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse


_READING_UPLOAD_LIMIT = 50 * 1024 * 1024
_WRITING_UPLOAD_LIMIT = 20 * 1024 * 1024


async def _read_upload_limited(file: UploadFile, limit: int, label: str) -> bytes:
    """Read an upload in chunks and stop as soon as it exceeds *limit*."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(status_code=413, detail=f"{label}超过 {limit // (1024 * 1024)}MB")
        chunks.append(chunk)
    return b"".join(chunks)

from deeptutor.services.llm.exceptions import LLMConfigError
from deeptutor.services.tutor_study import books, plan, practice, profile, reading, store, writing

logger = logging.getLogger(__name__)

router = APIRouter()


def _child(payload: dict[str, Any] | None = None, fallback: str = "") -> str:
    return store.resolve_child(
        str((payload or {}).get("child_id") or fallback or "").strip() or None
    )


# ── Unified profile / Today ───────────────────────────────────────────────


@router.get("/tutor/profile")
async def tutor_profile(child_id: str = "") -> dict[str, Any]:
    data = await asyncio.to_thread(profile.build_profile, child_id)
    return {"ok": True, **data}


@router.get("/tutor/today")
async def tutor_today(child_id: str = "") -> dict[str, Any]:
    return await asyncio.to_thread(profile.today, child_id)


# ── Practice bank ─────────────────────────────────────────────────────────


@router.get("/tutor/practice/bank")
async def list_practice_bank(
    child_id: str = "",
    source: str = "",
    subject: str = "",
    kp: str = "",
    bookmarked: bool | None = None,
    due_only: bool = False,
    include_mastered: bool = True,
    q: str = "",
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    data = await asyncio.to_thread(
        store.list_bank_entries,
        child_id,
        source=source,
        subject=subject,
        kp=kp,
        bookmarked=bookmarked,
        due_only=due_only,
        include_mastered=include_mastered,
        query=q,
        limit=limit,
        offset=offset,
    )
    return {"ok": True, **data}


@router.post("/tutor/practice/bank")
async def add_practice_bank_entry(payload: dict = Body(...)) -> dict[str, Any]:
    try:
        entry = await asyncio.to_thread(
            store.add_bank_entry,
            _child(payload),
            question=str(payload.get("question") or ""),
            correct_answer=str(payload.get("correct_answer") or ""),
            explanation=str(payload.get("explanation") or ""),
            question_latex=str(payload.get("question_latex") or ""),
            options=payload.get("options") if isinstance(payload.get("options"), dict) else {},
            question_type=str(payload.get("question_type") or "short"),
            subject=str(payload.get("subject") or ""),
            grade_band=str(payload.get("grade_band") or ""),
            kp_ids=[str(x) for x in payload.get("kp_ids") or []],
            error_tags=[str(x) for x in payload.get("error_tags") or []],
            difficulty=str(payload.get("difficulty") or "medium"),
            source=str(payload.get("source") or "manual"),
            source_ref=str(payload.get("source_ref") or ""),
            bookmarked=bool(payload.get("bookmarked")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "entry": entry}


@router.post("/tutor/practice/bank/import-mistakes")
async def import_mistakes_to_bank(payload: dict = Body(default={})) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    child = _child(body)
    result = await asyncio.to_thread(
        practice.import_from_mistakes,
        child,
        subject=str(body.get("subject") or ""),
        status=str(body.get("status") or ""),
        limit=int(body.get("limit") or 100),
        include_variants=bool(body.get("include_variants")),
    )
    return {"ok": True, **result}


@router.post("/tutor/practice/generate")
async def generate_practice_questions(payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        result = await practice.generate_questions(
            _child(body),
            topic=str(body.get("topic") or ""),
            subject=str(body.get("subject") or ""),
            grade_band=str(body.get("grade_band") or ""),
            count=int(body.get("count") or 3),
            difficulty=str(body.get("difficulty") or "medium"),
            error_tags=[str(x) for x in body.get("error_tags") or []],
            teaching_source=str(body.get("teaching_source") or ""),
            kp_ids=[str(x) for x in body.get("kp_ids") or []],
        )
    except LLMConfigError as exc:
        raise HTTPException(status_code=503, detail="智能出题需要在线模型。请家长到设置里完成快速配置，也可以先从错题本导入练习。") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — LLM configuration/network failures
        logger.warning("tutor question generation failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"出题失败：{str(exc)[:160]}") from exc
    return {"ok": True, **result}


@router.patch("/tutor/practice/bank/{entry_id}")
async def update_practice_bank_entry(entry_id: str, payload: dict = Body(default={})) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    entry = await asyncio.to_thread(
        store.update_bank_entry,
        _child(body),
        entry_id,
        bookmarked=body.get("bookmarked") if "bookmarked" in body else None,
        mastered=body.get("mastered") if "mastered" in body else None,
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="entry not found")
    return {"ok": True, "entry": entry}


@router.delete("/tutor/practice/bank/{entry_id}")
async def delete_practice_bank_entry(entry_id: str, child_id: str = "") -> dict[str, Any]:
    ok = await asyncio.to_thread(store.delete_bank_entry, child_id, entry_id)
    if not ok:
        raise HTTPException(status_code=404, detail="entry not found")
    return {"ok": True}


@router.get("/tutor/practice/queue")
async def practice_queue_endpoint(
    child_id: str = "",
    limit: int = 20,
    subject: str = "",
    kp: str = "",
) -> dict[str, Any]:
    data = await asyncio.to_thread(
        practice.practice_queue, child_id, limit=limit, subject=subject, kp=kp
    )
    return {"ok": True, **data}


@router.post("/tutor/practice/bank/{entry_id}/answer")
async def answer_practice_question(entry_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        result = await asyncio.to_thread(
            practice.submit_answer,
            _child(body),
            entry_id,
            str(body.get("answer") or ""),
            rating=str(body.get("rating") or ""),
            hints_level=int(body.get("hints_level") or 0),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, **result}


@router.get("/tutor/practice/overview")
async def practice_overview(child_id: str = "") -> dict[str, Any]:
    return {"ok": True, **(await asyncio.to_thread(practice.practice_overview, child_id))}


# ── Study plans ───────────────────────────────────────────────────────────


@router.get("/tutor/plans")
async def list_plans(child_id: str = "", status: str = "") -> dict[str, Any]:
    rows = await asyncio.to_thread(store.list_plans, child_id, status=status)
    return {"ok": True, "plans": rows}


@router.post("/tutor/review-cache")
async def review_cache(body: dict = Body(...)) -> dict[str, Any]:
    data, version = body.get("data"), body.get("version")
    if not body.get("child_id"):
        raise HTTPException(422, "缺少学习档案")
    if data is not None and (not isinstance(data, dict) or not isinstance(version, int)
                             or not isinstance(data.get("notes"), list)
                             or not isinstance(data.get("prefs"), dict)):
        raise HTTPException(422, "学习记录格式错误")
    try:
        return await asyncio.to_thread(store.review_snapshot, _child(body), version, data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/tutor/plans/textbook/preview")
async def preview_textbook(body: dict = Body(...)) -> dict[str, Any]:
    if not body.get("preview_material"):
        raise HTTPException(422, "请选择教材")
    from deeptutor.api.routers.homework import _material_path
    from deeptutor.services.tutor_study.textbook import preview
    try:
        objectives = await preview(_material_path(str(body["preview_material"])))
    except Exception as exc:
        raise HTTPException(422, "请检查教材是否包含可读文字，以及模型是否可用") from exc
    if not objectives:
        raise HTTPException(422, "未提取到有效目标，请重试")
    return {"ok": True, "objectives": objectives}


@router.post("/tutor/plans/generate")
async def generate_plan(payload: dict = Body(default={})) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    result = await asyncio.to_thread(
        plan.generate_plan,
        _child(body),
        goal=str(body.get("goal") or ""),
        subject=str(body.get("subject") or ""),
        title=str(body.get("title") or ""),
        max_objectives=int(body.get("max_objectives") or 8),
    )
    return {"ok": True, "plan": result}


@router.post("/tutor/plans")
async def create_plan(payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    child = _child(body)
    created = await asyncio.to_thread(
        store.create_plan,
        child,
        title=str(body.get("title") or ""),
        goal=str(body.get("goal") or ""),
        subject=str(body.get("subject") or ""),
        grade_band=str(body.get("grade_band") or ""),
    )
    objectives = body.get("objectives") if isinstance(body.get("objectives"), list) else []
    for item in objectives:
        if isinstance(item, str) and item.strip():
            await asyncio.to_thread(
                store.add_objective,
                created["id"],
                child,
                title=item.strip(),
                subject=str(body.get("subject") or ""),
            )
        elif isinstance(item, dict) and str(item.get("title") or "").strip():
            await asyncio.to_thread(
                store.add_objective,
                created["id"],
                child,
                title=str(item["title"]),
                subject=str(item.get("subject") or body.get("subject") or ""),
                knowledge_type=str(item.get("knowledge_type") or "concept"),
                node_id=str(item.get("node_id") or ""),
                module_title=str(item.get("module_title") or ""),
            )
    full = await asyncio.to_thread(plan.get_plan, child, created["id"])
    return {"ok": True, "plan": full}


@router.get("/tutor/plans/next")
async def next_plan_objective(child_id: str = "", plan_id: str = "") -> dict[str, Any]:
    try:
        result = await asyncio.to_thread(plan.next_objective, child_id, plan_id=plan_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, **result}


@router.get("/tutor/plans/{plan_id}")
async def get_plan(plan_id: str, child_id: str = "") -> dict[str, Any]:
    result = await asyncio.to_thread(plan.get_plan, child_id, plan_id)
    if result is None:
        raise HTTPException(status_code=404, detail="plan not found")
    return {"ok": True, "plan": result}


@router.delete("/tutor/plans/{plan_id}")
async def delete_plan(plan_id: str, child_id: str = "") -> dict[str, Any]:
    ok = await asyncio.to_thread(store.delete_plan, child_id, plan_id)
    if not ok:
        raise HTTPException(status_code=404, detail="plan not found")
    return {"ok": True}


@router.post("/tutor/plans/{plan_id}/objectives")
async def add_plan_objective(plan_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    child = _child(body)
    existing = await asyncio.to_thread(store.get_plan, child, plan_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="plan not found")
    try:
        objective = await asyncio.to_thread(
            store.add_objective,
            plan_id,
            child,
            title=str(body.get("title") or ""),
            subject=str(body.get("subject") or existing.get("subject") or ""),
            knowledge_type=str(body.get("knowledge_type") or "concept"),
            node_id=str(body.get("node_id") or ""),
            module_title=str(body.get("module_title") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "objective": objective}


@router.patch("/tutor/plans/objectives/{objective_id}")
async def update_plan_objective(objective_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        updated = await asyncio.to_thread(
            plan.mark_objective,
            _child(body),
            objective_id,
            str(body.get("status") or "pending"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "objective": updated}


# ── Review books (Book Engine) ────────────────────────────────────────────


@router.get("/tutor/books")
async def list_books(child_id: str = "") -> dict[str, Any]:
    rows = await asyncio.to_thread(books.list_books, child_id)
    return {"ok": True, "books": rows}


@router.post("/tutor/books/from-mistakes")
async def create_book_from_mistakes(payload: dict = Body(default={})) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        created = await asyncio.to_thread(
            books.build_book_from_mistakes,
            _child(body),
            title=str(body.get("title") or ""),
            subject=str(body.get("subject") or ""),
            limit=int(body.get("limit") or 30),
            include_variants=bool(body.get("include_variants", True)),
            description=str(body.get("description") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **created}


@router.get("/tutor/books/{book_id}")
async def get_book(book_id: str, child_id: str = "", include_blocks: bool = True) -> dict[str, Any]:
    data = await asyncio.to_thread(
        books.get_book, child_id, book_id, include_blocks=include_blocks
    )
    if data is None:
        raise HTTPException(status_code=404, detail="book not found")
    return {"ok": True, **data}


@router.delete("/tutor/books/{book_id}")
async def delete_book(book_id: str, child_id: str = "") -> dict[str, Any]:
    ok = await asyncio.to_thread(books.delete_book, child_id, book_id)
    if not ok:
        raise HTTPException(status_code=404, detail="book not found")
    return {"ok": True}


@router.get("/tutor/books/{book_id}/export")
async def export_book(book_id: str, child_id: str = "") -> PlainTextResponse:
    result = await asyncio.to_thread(books.export_markdown, child_id, book_id)
    if result is None:
        raise HTTPException(status_code=404, detail="book not found")
    filename, markdown = result
    import urllib.parse

    ascii_name = filename.encode("ascii", "ignore").decode("ascii").strip(' .') or "book.md"
    if not ascii_name.lower().endswith(".md"):
        ascii_name += ".md"
    quoted = urllib.parse.quote(filename, safe="")
    return PlainTextResponse(
        markdown,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quoted}"
        },
    )


@router.post("/tutor/books/{book_id}/progress/visit")
async def visit_book_page(book_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    result = await asyncio.to_thread(
        books.mark_visited, _child(body), book_id, str(body.get("page_id") or "")
    )
    if result is None:
        raise HTTPException(status_code=404, detail="book not found")
    return {"ok": True, "progress": result}


@router.post("/tutor/books/{book_id}/progress/bookmark")
async def bookmark_book_page(book_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    result = await asyncio.to_thread(
        books.toggle_bookmark, _child(body), book_id, str(body.get("page_id") or "")
    )
    if result is None:
        raise HTTPException(status_code=404, detail="book not found")
    return {"ok": True, "progress": result}


@router.post("/tutor/books/{book_id}/quiz")
async def answer_book_quiz(book_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        result = await asyncio.to_thread(
            books.submit_quiz_answer,
            _child(body),
            book_id,
            page_id=str(body.get("page_id") or ""),
            block_id=str(body.get("block_id") or ""),
            question_id=str(body.get("question_id") or ""),
            answer=str(body.get("answer") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, **result}


# ── Immersive reading ─────────────────────────────────────────────────────


@router.get("/tutor/reading/family-inbox")
async def reading_family_inbox(child_id: str) -> dict[str, Any]:
    return await asyncio.to_thread(reading.family_inbox, child_id)


@router.get("/tutor/reading/materials")
async def list_reading_materials(child_id: str = "") -> dict[str, Any]:
    rows = await asyncio.to_thread(reading.list_materials, child_id)
    return {"ok": True, "materials": rows}


@router.post("/tutor/reading/materials")
async def upload_reading_material(
    file: UploadFile = File(...),
    child_id: str = Form(default=""),
) -> dict[str, Any]:
    name = file.filename or "material.txt"
    data = await _read_upload_limited(file, _READING_UPLOAD_LIMIT, "文件")
    try:
        material = await asyncio.to_thread(
            reading.upload_material, child_id, filename=name, data=data
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"导入失败：{str(exc)[:160]}") from exc
    return {"ok": True, "material": material}


@router.get("/tutor/reading/materials/{material_id}")
async def get_reading_material(material_id: str, child_id: str = "") -> dict[str, Any]:
    try:
        material = await asyncio.to_thread(reading.get_material, child_id, material_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "material": material}


@router.delete("/tutor/reading/materials/{material_id}")
async def delete_reading_material(material_id: str, child_id: str = "") -> dict[str, Any]:
    ok = await asyncio.to_thread(reading.delete_material, child_id, material_id)
    if not ok:
        raise HTTPException(status_code=404, detail="material not found")
    return {"ok": True}


@router.get("/tutor/reading/materials/{material_id}/units/{locator}")
async def read_reading_unit(material_id: str, locator: int, child_id: str = "") -> dict[str, Any]:
    try:
        unit = await asyncio.to_thread(reading.read_unit, child_id, material_id, locator)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, **unit}


@router.put("/tutor/reading/materials/{material_id}/position")
async def save_reading_position(material_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        position = await asyncio.to_thread(
            reading.save_position,
            _child(body),
            material_id,
            locator=int(body.get("locator") or 1),
            percentage=body.get("percentage"),
            source_anchor=str(body.get("source_anchor") or ""),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "position": position}


@router.post("/tutor/reading/materials/{material_id}/bookmarks")
async def add_reading_bookmark(material_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        bookmark = await asyncio.to_thread(
            reading.add_bookmark,
            _child(body),
            material_id,
            locator=int(body.get("locator") or 1),
            label=str(body.get("label") or ""),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "bookmark": bookmark}


@router.delete("/tutor/reading/materials/{material_id}/bookmarks/{bookmark_id}")
async def delete_reading_bookmark(
    material_id: str, bookmark_id: str, child_id: str = ""
) -> dict[str, Any]:
    ok = await asyncio.to_thread(reading.delete_bookmark, child_id, material_id, bookmark_id)
    if not ok:
        raise HTTPException(status_code=404, detail="bookmark not found")
    return {"ok": True}


@router.post("/tutor/reading/materials/{material_id}/annotations")
async def add_reading_annotation(material_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        annotation = await asyncio.to_thread(
            reading.save_annotation,
            _child(body),
            material_id,
            source_anchor=str(body.get("source_anchor") or ""),
            locator=int(body.get("locator") or 1),
            quote=str(body.get("quote") or ""),
            note=str(body.get("note") or ""),
            kind=str(body.get("kind") or "note"),
            color=str(body.get("color") or "yellow"),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "annotation": annotation}


@router.delete("/tutor/reading/materials/{material_id}/annotations/{annotation_id}")
async def delete_reading_annotation(
    material_id: str, annotation_id: str, child_id: str = ""
) -> dict[str, Any]:
    ok = await asyncio.to_thread(reading.delete_annotation, child_id, material_id, annotation_id)
    if not ok:
        raise HTTPException(status_code=404, detail="annotation not found")
    return {"ok": True}


@router.post("/tutor/reading/materials/{material_id}/complete")
async def complete_reading_section(material_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        result = await asyncio.to_thread(
            reading.mark_complete,
            _child(body),
            material_id,
            locator=int(body.get("locator") or 1),
            node_id=str(body.get("node_id") or ""),
            subject=str(body.get("subject") or ""),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **result}


# ── Writing assistant (Co-Writer storage) ─────────────────────────────────


@router.get("/tutor/writing/documents")
async def list_writing_documents(child_id: str = "") -> dict[str, Any]:
    rows = await asyncio.to_thread(writing.list_documents, child_id)
    return {"ok": True, "documents": rows}


@router.post("/tutor/writing/documents")
async def create_writing_document(payload: dict = Body(default={})) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    doc = await asyncio.to_thread(
        writing.create_document,
        _child(body),
        title=str(body.get("title") or ""),
        content=str(body.get("content") or ""),
    )
    return {"ok": True, "document": doc}


@router.get("/tutor/writing/documents/{doc_id}")
async def get_writing_document(doc_id: str, child_id: str = "") -> dict[str, Any]:
    doc = await asyncio.to_thread(writing.get_document, child_id, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="document not found")
    return {"ok": True, "document": doc}


@router.put("/tutor/writing/documents/{doc_id}")
async def update_writing_document(doc_id: str, payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        doc = await asyncio.to_thread(
            writing.save_document,
            _child(body),
            doc_id,
            title=body.get("title") if "title" in body else None,
            content=body.get("content") if "content" in body else None,
            expected_revision=body.get("expected_revision"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if doc is None:
        raise HTTPException(status_code=404, detail="document not found")
    return {"ok": True, "document": doc}


@router.delete("/tutor/writing/documents/{doc_id}")
async def delete_writing_document(doc_id: str, child_id: str = "") -> dict[str, Any]:
    ok = await asyncio.to_thread(writing.delete_document, child_id, doc_id)
    if not ok:
        raise HTTPException(status_code=404, detail="document not found")
    return {"ok": True}



@router.post("/tutor/writing/import")
async def import_writing_document(
    file: UploadFile = File(...),
    child_id: str = Form(default=""),
    title: str = Form(default=""),
) -> dict[str, Any]:
    name = file.filename or "document.txt"
    data = await _read_upload_limited(file, _WRITING_UPLOAD_LIMIT, "文件")
    try:
        doc = await asyncio.to_thread(
            writing.import_document,
            child_id,
            filename=name,
            data=data,
            title=title,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "document": doc}


@router.post("/tutor/writing/transcribe-image")
async def transcribe_writing_image(payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        result = await writing.transcribe_image(
            _child(body),
            image_data_url=str(body.get("image_data_url") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.warning("tutor writing image transcription failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"文字识别暂时不可用：{str(exc)[:160]}") from exc
    return {"ok": True, **result}


@router.post("/tutor/input/extract-text")
async def extract_input_text(file: UploadFile = File(...)) -> dict[str, Any]:
    """Extract plain text from an uploaded file for any student content field."""
    name = file.filename or "document.txt"
    data = await _read_upload_limited(file, _WRITING_UPLOAD_LIMIT, "文件")
    try:
        text = await asyncio.to_thread(writing.extract_file_text, name, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "filename": name,
        "title": name.rsplit(".", 1)[0][:120],
        "text": text,
        "char_count": len(text),
    }


@router.post("/tutor/writing/edit")
async def edit_writing_text(payload: dict = Body(...)) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        result = await writing.edit_text(
            _child(body),
            text=str(body.get("text") or ""),
            action=str(body.get("action") or "rewrite"),
            instruction=str(body.get("instruction") or ""),
            doc_id=str(body.get("doc_id") or ""),
            subject=str(body.get("subject") or ""),
        )
    except LLMConfigError as exc:
        raise HTTPException(status_code=503, detail="在线批改与润色需要家长先配置模型。你仍可以继续写作并保存到本机。") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.warning("tutor writing edit failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"写作助手暂时不可用：{str(exc)[:160]}") from exc
    return {"ok": True, **result}


# ── Settings / audio summary ──────────────────────────────────────────────


@router.post("/tutor/video-bank/match")
async def match_problem_video_bank(payload: dict = Body(default={})) -> dict[str, Any]:
    """Match an exact question against the cloud problem-video bank (local-first)."""
    body = payload if isinstance(payload, dict) else {}
    question = str(body.get("question") or body.get("q") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question is required")
    try:
        from deeptutor.services.problem_lesson_bank import lookup_problem_lesson

        hit = await lookup_problem_lesson(
            question,
            figure_hash=str(body.get("figure_hash") or ""),
            timeout_s=1.5,
        )
    except Exception:  # noqa: BLE001 — cloud miss must never block local flow
        hit = None
    return {"ok": True, "hit": bool(hit), "lesson": hit}


@router.get("/tutor/settings/status")
async def tutor_settings_status() -> dict[str, Any]:
    from deeptutor.services.cloud_access import cloud_lessons_base
    from deeptutor.services.feature_flags import feature_enabled, feature_flags

    flags = feature_flags()
    cloud_enabled = bool(feature_enabled("cloud_courseware_share"))
    cloud_base = cloud_lessons_base("") if cloud_enabled else ""
    return {
        "ok": True,
        "features": flags,
        "cloud_video_bank": {
            "enabled": cloud_enabled,
            "configured": bool(cloud_base),
            "mode": "cloud-enabled" if cloud_enabled and cloud_base else "local-only",
        },
    }


@router.get("/tutor/audio/review-script")
async def audio_review_script(child_id: str = "") -> dict[str, Any]:
    """Deterministic short script for TTS playback of today's review."""
    data = await asyncio.to_thread(profile.build_profile, child_id)
    lines: list[str] = [f"{data.get('name') or '同学'}，这是今天的学习回顾。"]
    mistakes = data.get("mistakes") or {}
    if mistakes.get("due"):
        lines.append(f"你有 {mistakes['due']} 道错题到期需要复习。")
        for row in (mistakes.get("due_items") or [])[:3]:
            lines.append(f"例如：{row.get('question', '')[:60]}")
    bank = data.get("bank") or {}
    if bank.get("due"):
        lines.append(f"题库里还有 {bank['due']} 道练习到期。")
    if mistakes.get("tags"):
        lines.append(
            "最近主要错因是"
            + "、".join(f"{row['label']}{row['count']}次" for row in mistakes["tags"][:3])
            + "。"
        )
    objective = (data.get("plan") or {}).get("next")
    if objective:
        lines.append(f"接下来计划学习：{objective.get('title')}。")
    if len(lines) == 1:
        lines.append("现在没有到期任务，可以做几道新题，或者去资料架读一会儿书。")
    lines.append("加油，我们开始吧。")
    return {"ok": True, "text": "\n".join(lines), "child_id": data.get("child_id")}


__all__ = ["router"]
