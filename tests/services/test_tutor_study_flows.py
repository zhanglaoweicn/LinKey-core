"""End-to-end business-flow checks for writing, reading center and review books."""

from __future__ import annotations

import asyncio
import io

import pytest

from deeptutor.services.mistakes import Mistake, MistakeStore
from deeptutor.services.tutor_study import books, reading, store, writing


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    return tmp_path


def test_review_book_full_flow(home) -> None:
    child = "kid-flow-book"
    store = MistakeStore(home)
    first = store.add(
        Mistake(
            child_id=child,
            subject="math",
            question_text="计算 56+78",
            correct_answer="134",
            mistake_analysis="进位漏加",
            error_tags=["calculation"],
            knowledge_points=["数学·加法"],
            card_id="math-add-001",
            variants=[{"text": "计算 45+67", "answer": "112"}],
        )
    )
    store.add(
        Mistake(
            child_id=child,
            subject="physics",
            question_text="小车速度 2m/s，2s 走多远",
            correct_answer="4m",
            mistake_analysis="单位不一致",
            error_tags=["modeling_failure"],
            knowledge_points=["物理·运动"],
            card_id="physics-motion-001",
        )
    )
    built = books.build_book_from_mistakes(
        child, title="期末复习书", include_variants=True
    )
    book_id = built["book"]["id"]
    assert built["book"]["chapter_count"] == 2
    assert len(built["pages"]) == 2
    first_page = next(
        page
        for page in built["pages"]
        if "56+78" in str(page.get("blocks"))
    )
    assert any(block["type"] == "quiz" for block in first_page["blocks"])

    visited = books.mark_visited(child, book_id, first_page["id"])
    assert visited is not None and first_page["id"] in visited["visited_page_ids"]
    bookmarked = books.toggle_bookmark(child, book_id, first_page["id"])
    assert bookmarked is not None and first_page["id"] in bookmarked["bookmarked_page_ids"]

    quiz_block = next(block for block in first_page["blocks"] if block["type"] == "quiz")
    questions = quiz_block["payload"]["questions"]
    # Correct answer is recorded and scores; a wrong answer adds the chapter to weak_chapters.
    right = books.submit_quiz_answer(
        child,
        book_id,
        page_id=first_page["id"],
        block_id=quiz_block["id"],
        question_id=questions[0]["question_id"],
        answer="134",
    )
    assert right["correct"] is True
    wrong = books.submit_quiz_answer(
        child,
        book_id,
        page_id=first_page["id"],
        block_id=quiz_block["id"],
        question_id=questions[0]["question_id"],
        answer="999",
    )
    assert wrong["correct"] is False
    assert first_page["chapter_id"] in wrong["progress"]["weak_chapters"]
    assert wrong["progress"]["score"] == 1

    exported = books.export_markdown(child, book_id)
    assert exported is not None
    assert "期末复习书" in exported[1] and "进位漏加" in exported[1]
    # Child isolation
    assert books.get_book("kid-other", book_id) is None
    assert books.delete_book(child, book_id) is True
    assert books.list_books(child) == []
    # First mistake id still valid for traceability.
    assert first.id


def test_reading_center_full_flow_with_pdf_and_docx(home) -> None:
    child = "kid-flow-read"
    # Plain text
    text_material = reading.upload_material(
        child,
        filename="notes.txt",
        data="第一页：勾股定理\n第二页：例题".encode("utf-8"),
    )
    mid = text_material["material_id"]
    assert reading.read_unit(child, mid, 1)["text"].strip().startswith("第一页")
    reading.save_position(child, mid, locator=1, percentage=0.5)
    bm = reading.add_bookmark(child, mid, locator=1, label="公式")
    ann = reading.save_annotation(
        child, mid, locator=1, quote="勾股定理", note="a²+b²=c²"
    )
    detail = reading.get_material(child, mid)
    assert detail["position"]["locator"] == 1
    assert len(detail["bookmarks"]) == 1 and len(detail["annotations"]) == 1
    completed = reading.mark_complete(
        child, mid, locator=1, node_id="math-pythagoras-001", subject="math"
    )
    assert completed["evidence_recorded"] is True
    assert reading.delete_annotation(child, mid, ann["annotation_id"]) is True
    assert reading.delete_bookmark(child, mid, bm["bookmark_id"]) is True
    assert not reading.read_unit(child, mid, 1)["page_image"]
    assert reading.delete_material(child, mid) is True
    assert reading.list_materials(child) == []

    # PDF through the shared extractor
    fitz = pytest.importorskip("pymupdf")
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Pythagoras theorem page one")
    pdf_bytes = pdf.tobytes()
    pdf.close()
    pdf_material = reading.upload_material(child, filename="book.pdf", data=pdf_bytes)
    assert pdf_material["unit_count"] >= 1
    preview = reading.read_unit(child, pdf_material["material_id"], 1)["page_image"]
    assert preview.startswith("data:image/jpeg;base64,")
    assert "Pythagoras" in reading.read_unit(
        child, pdf_material["material_id"], 1
    )["text"]

    # DOCX through the shared extractor
    try:
        from docx import Document as DocxDocument
    except ImportError:  # pragma: no cover
        DocxDocument = None
    if DocxDocument is not None:
        buffer = io.BytesIO()
        document = DocxDocument()
        document.add_paragraph("阅读中心 DOCX 内容")
        document.save(buffer)
        docx_material = reading.upload_material(
            child, filename="lesson.docx", data=buffer.getvalue()
        )
        assert "阅读中心" in reading.read_unit(
            child, docx_material["material_id"], 1
        )["text"]

    # Child isolation
    assert reading.list_materials("kid-other") == []


def test_writing_full_flow_and_inputs(home) -> None:
    child = "kid-flow-write"
    doc = writing.create_document(child, title="我的作文", content="今天天气很好。")
    saved = writing.save_document(
        child, doc["id"], content="今天天气很好，我去公园了。", expected_revision=doc["revision"]
    )
    assert saved is not None and saved["revision"] == doc["revision"] + 1
    with pytest.raises(ValueError):
        writing.save_document(
            child,
            doc["id"],
            content="冲突写入",
            expected_revision=doc["revision"],  # stale revision
        )

    imported = writing.import_document(
        child,
        filename="作文.txt",
        data="导入的第一段\n\n导入的第二段".encode("utf-8"),
    )
    assert imported["title"] == "作文"
    assert "导入的第一段" in imported["content"]

    async def fake_vision(prompt: str, image: str) -> str:
        assert "转写" in prompt and image.startswith("data:image/")
        return '{"text":"语音/照片输入的段落"}'

    transcribed = asyncio.run(
        writing.transcribe_image(
            child,
            image_data_url="data:image/png;base64,ZmFrZQ==",
            generator=fake_vision,
        )
    )
    assert transcribed["text"] == "语音/照片输入的段落"

    async def fake_editor(prompt: str) -> str:
        assert "今天天气很好" in prompt
        return "今天阳光明媚，我在公园度过了愉快的一下午。"

    edited = asyncio.run(
        writing.edit_text(
            child,
            text=saved["content"],
            action="proofread",
            doc_id=doc["id"],
            generator=fake_editor,
        )
    )
    assert edited["document"] is not None
    assert "阳光明媚" in edited["document"]["content"]
    assert writing.get_document(child, doc["id"])["revision"] == saved["revision"] + 1

    # Child isolation
    assert writing.get_document("kid-other", doc["id"]) is None
    assert writing.list_documents("kid-other") == []
    assert writing.delete_document(child, doc["id"]) is True
