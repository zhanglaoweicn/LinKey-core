"""Tests for the LinkTutor child-scoped study layer (practice/plan/book/reading/writing)."""

from __future__ import annotations

import asyncio

import pytest

from deeptutor.services.mistakes import Mistake, MistakeStore
from deeptutor.services.tutor_study import (
    books,
    plan,
    practice,
    profile,
    reading,
    store,
    writing,
)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    return tmp_path


def test_bank_add_dedupe_list_and_answer_schedule(home) -> None:
    child = "kid-bank"
    entry = store.add_bank_entry(
        child,
        question="解方程 2x+3=7，求 x",
        correct_answer="2",
        explanation="移项得 2x=4",
        subject="math",
        kp_ids=["math-eq-001"],
        source="manual",
    )
    assert entry["due_at"] is not None
    duplicate = store.add_bank_entry(
        child,
        question="解方程 2x+3=7，求 x",
        correct_answer="2",
        explanation="",
        subject="math",
    )
    assert duplicate["id"] == entry["id"]
    assert store.bank_stats(child)["total"] == 1

    result = practice.submit_answer(child, entry["id"], "2")
    assert result["correct"] is True
    assert result["entry"]["attempt_count"] == 1
    assert result["entry"]["correct_count"] == 1
    assert result["entry"]["review"]["streak"] == 1
    assert result["evidence_recorded"] is True

    # Wrong answers reset the streak and schedule sooner.
    wrong = practice.submit_answer(child, entry["id"], "4")
    assert wrong["correct"] is False
    assert wrong["entry"]["review"]["streak"] == 0
    assert wrong["entry"]["review"]["lapses"] == 1

    # Three consecutive correct answers mark the entry mastered.
    for _ in range(3):
        practice.submit_answer(child, entry["id"], "2")
    final = store.get_bank_entry(child, entry["id"])
    assert final is not None and final["mastered"] is True
    assert practice.practice_queue(child)["queue"] == []

    # Child isolation: another profile cannot see or answer the entry.
    assert store.get_bank_entry("kid-other", entry["id"]) is None
    with pytest.raises(ValueError):
        practice.submit_answer("kid-other", entry["id"], "2")


def test_import_mistakes_and_generate_validation(home, monkeypatch) -> None:
    child = "kid-import"
    MistakeStore(home).add(
        Mistake(
            child_id=child,
            subject="math",
            question_text="计算 56+78",
            correct_answer="134",
            mistake_analysis="进位漏加",
            error_tags=["calculation"],
            knowledge_points=["数学·加法"],
            card_id="math-add-001",
            options={},
            variants=[{"text": "计算 45+67", "answer": "112", "difficulty": "same"}],
        )
    )
    imported = practice.import_from_mistakes(child, include_variants=True)
    assert imported["imported"] == 2
    repeated = practice.import_from_mistakes(child, include_variants=True)
    assert repeated["imported"] == 0
    assert repeated["skipped"] >= 2
    assert repeated["entries"] == []
    listed = store.list_bank_entries(child, source="mistake")
    assert listed["total"] == 1 and listed["items"][0]["source_ref"]

    async def good_generator(prompt: str) -> str:
        assert "分数加减" in prompt
        return (
            '{"questions":['
            '{"question":"计算 3/6 + 1/6","correct_answer":"2/3","question_type":"short","explanation":"同分母相加"},'
            '{"question":"选择题：1/2 等于？\\nA. 1/3\\nB. 2/4\\nC. 2/3\\nD. 1/4","correct_answer":"B","question_type":"choice","options":{"A":"1/3","B":"2/4","C":"2/3","D":"1/4"}},'
            '{"question":"坏题","correct_answer":""}'
            "]}"
        )

    generated = asyncio.run(
        practice.generate_questions(
            child,
            topic="分数加减",
            subject="math",
            count=3,
            generator=good_generator,
        )
    )
    assert generated["generated"] == 2
    assert generated["rejected"] == 1  # empty answer rejected


def test_imported_mistake_without_answer_is_ungraded_not_wrong(home) -> None:
    child = "kid-ungraded"
    MistakeStore(home).add(
        Mistake(
            child_id=child,
            grade_band="junior",
            subject="chemistry",
            question_text="1.通过实验测定了空气的组成的科学家是",
            options={"A": "拉瓦锡", "B": "张青莲", "C": "道尔顿", "D": "门捷列夫"},
            error_tags=["concept_confusion"],
        )
    )
    imported = practice.import_from_mistakes(child)
    assert imported["imported"] == 1
    entry = imported["entries"][0]
    assert entry["grade_band"] == "junior"
    assert entry["correct_answer"] == ""

    result = practice.submit_answer(child, entry["id"], "A")
    assert result["ungraded"] is True
    assert result["entry"]["attempt_count"] == 0
    assert result["entry"]["correct_count"] == 0
    # 不能把“没有标准答案”记成答错或推进复习。
    assert result["entry"]["review"]["streak"] == 0


def test_plan_generation_and_skip_mastered(home) -> None:
    child = "kid-plan"
    MistakeStore(home).add(
        Mistake(
            child_id=child,
            subject="math",
            question_text="计算 56+78",
            correct_answer="134",
            error_tags=["calculation"],
            knowledge_points=["数学·加法"],
            card_id="math-add-001",
        )
    )
    created = plan.generate_plan(child, goal="补计算", subject="math")
    objectives = created["objectives"]
    assert objectives
    first = plan.next_objective(child)
    assert first["next"] is not None

    # Mark first objective skipped -> next objective changes or completes.
    plan.mark_objective(child, objectives[0]["id"], "skipped")
    after_skip = plan.next_objective(child)
    if len(objectives) > 1:
        assert after_skip["next"]["id"] != objectives[0]["id"]
    else:
        assert after_skip["next"] is None and after_skip["completed"] is True

    # Marking the remaining objective mastered yields a completed plan.
    for objective in objectives[1:]:
        plan.mark_objective(child, objective["id"], "mastered")
    done = plan.next_objective(child)
    assert done["next"] is None and done["completed"] is True


def test_profile_and_today_aggregate_sources(home) -> None:
    child = "kid-profile"
    store.add_bank_entry(
        child,
        question="1+1=?",
        correct_answer="2",
        subject="math",
        source="manual",
    )
    MistakeStore(home).add(
        Mistake(
            child_id=child,
            subject="math",
            question_text="计算 56+78",
            correct_answer="134",
            error_tags=["calculation"],
            knowledge_points=["数学·加法"],
            card_id="math-add-001",
        )
    )
    plan.generate_plan(child, goal="补计算", subject="math")
    data = profile.build_profile(child)
    assert data["bank"]["total"] == 1
    assert data["mistakes"]["active"] == 1
    assert data["plan"]["next"] is not None
    today = profile.today(child)
    assert today["due_mistakes"] >= 1
    assert today["actions"]
    prompt = profile.profile_prompt(child)
    assert "错题本" in prompt and "练习题库" in prompt


def test_books_build_quiz_export_and_isolation(home) -> None:
    child = "kid-book"
    MistakeStore(home).add(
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
    built = books.build_book_from_mistakes(child, title="错题复习书")
    book_id = built["book"]["id"]
    assert built["book"]["title"] == "错题复习书"
    assert built["pages"]
    block_types = [block["type"] for block in built["pages"][0]["blocks"]]
    assert "text" in block_types and "quiz" in block_types

    quiz_block = next(block for block in built["pages"][0]["blocks"] if block["type"] == "quiz")
    question = quiz_block["payload"]["questions"][0]
    result = books.submit_quiz_answer(
        child,
        book_id,
        page_id=built["pages"][0]["id"],
        block_id=quiz_block["id"],
        question_id=question["question_id"],
        answer="134",
    )
    assert result["correct"] is True

    exported = books.export_markdown(child, book_id)
    assert exported is not None and "错题复习书" in exported[1]
    assert books.get_book("kid-other", book_id) is None
    assert books.list_books("kid-other") == []
    assert books.delete_book("kid-other", book_id) is False
    assert books.delete_book(child, book_id) is True


def test_reading_flow_and_isolation(home) -> None:
    child = "kid-read"
    material = reading.upload_material(
        child,
        filename="lesson.txt",
        data="第一页内容\n".encode("utf-8"),
    )
    material_id = material["material_id"]
    assert material["unit_count"] >= 1
    unit = reading.read_unit(child, material_id, 1)
    assert "第一页内容" in unit["text"]

    position = reading.save_position(child, material_id, locator=1, percentage=1.0)
    assert position["percentage"] == 1.0
    bookmark = reading.add_bookmark(child, material_id, locator=1, label="重点")
    assert bookmark["locator"] == 1
    annotation = reading.save_annotation(child, material_id, locator=1, note="要记住")
    assert annotation["note"] == "要记住"
    detail = reading.get_material(child, material_id)
    assert len(detail["bookmarks"]) == 1 and len(detail["annotations"]) == 1
    assert reading.delete_annotation(child, material_id, annotation["annotation_id"]) is True
    assert reading.delete_bookmark(child, material_id, bookmark["bookmark_id"]) is True

    completed = reading.mark_complete(child, material_id, locator=1, node_id="math-add-001", subject="math")
    assert completed["finished"] is True
    assert reading.list_materials("kid-other") == []
    assert reading.delete_material(child, material_id) is True
    assert reading.list_materials(child) == []


def test_writing_documents_and_edit_generator(home) -> None:
    child = "kid-write"
    doc = writing.create_document(child, title="我的作文", content="今天天气很好。")
    assert doc["title"] == "我的作文"
    updated = writing.save_document(child, doc["id"], content="今天天气很好，我去公园了。")
    assert updated is not None and "公园" in updated["content"]

    async def fake_generator(prompt: str) -> str:
        assert "今天天气很好" in prompt
        return "今天阳光明媚，我去公园愉快地玩了一下午。"

    edited = asyncio.run(
        writing.edit_text(
            child,
            text="今天天气很好，我去公园了。",
            action="expand",
            generator=fake_generator,
        )
    )
    assert "公园" in edited["text"]
    assert writing.get_document("kid-other", doc["id"]) is None
    assert writing.delete_document(child, doc["id"]) is True
    assert writing.list_documents(child) == []


def test_writing_import_and_transcribe_image(home) -> None:
    child = "kid-write-input"
    imported = writing.import_document(
        child,
        filename="my-essay.txt",
        data="第一段：春天来了。\n\n第二段：我们去公园。".encode("utf-8"),
    )
    assert imported["title"] == "my-essay"
    assert "春天来了" in imported["content"]

    # DOCX import through the shared multi-format extractor.
    try:
        import io as _io

        from docx import Document as _DocxDocument

        buffer = _io.BytesIO()
        document = _DocxDocument()
        document.add_paragraph("导入的作文内容")
        document.save(buffer)
        docx_import = writing.import_document(
            child, filename="导入作文.docx", data=buffer.getvalue()
        )
        assert "导入的作文内容" in docx_import["content"]
    except ImportError:  # pragma: no cover — python-docx is bundled in the runtime
        pass

    with pytest.raises(ValueError):
        writing.import_document(child, filename="empty.txt", data=b"   ")

    async def fake_vision(prompt: str, image: str) -> str:
        assert "转写" in prompt
        assert image.startswith("data:image/")
        return '{"text":"识别出的第一段\n第二段"}'

    result = asyncio.run(
        writing.transcribe_image(
            child,
            image_data_url="data:image/jpeg;base64,ZmFrZQ==",
            generator=fake_vision,
        )
    )
    assert result["text"] == "识别出的第一段\n第二段"
    assert result["char_count"] == len(result["text"])

    with pytest.raises(ValueError):
        asyncio.run(writing.transcribe_image(child, image_data_url="not-an-image"))


def test_practice_business_rules_import_active_and_mastery_reset(home) -> None:
    child = "kid-practice-rules"
    store_obj = MistakeStore(home)
    store_obj.add(
        Mistake(
            child_id=child,
            subject="math",
            question_text="待订正错题",
            correct_answer="1",
            status="active",
        )
    )
    store_obj.add(
        Mistake(
            child_id=child,
            subject="math",
            question_text="已毕业错题",
            correct_answer="2",
            status="resolved",
        )
    )
    imported = practice.import_from_mistakes(child)
    assert imported["imported"] == 1
    assert "待订正错题" in imported["entries"][0]["question"]

    entry = store.add_bank_entry(
        child,
        question="连续答对测试题",
        correct_answer="42",
        subject="math",
        source="manual",
    )
    for _ in range(3):
        practice.submit_answer(child, entry["id"], "42")
    assert store.get_bank_entry(child, entry["id"])["mastered"] is True
    # A wrong answer on a mastered item re-opens it for practice.
    wrong = practice.submit_answer(child, entry["id"], "0")
    assert wrong["correct"] is False
    assert store.get_bank_entry(child, entry["id"])["mastered"] is False
    assert any(item["id"] == entry["id"] for item in practice.practice_queue(child)["queue"])


def test_legacy_bank_subject_and_cross_subject_card_self_heal(home) -> None:
    child = "kid-legacy"
    wrong = store.add_bank_entry(
        child,
        question="2.空气的成分中,体积分数约占78%的是",
        correct_answer="B",
        subject="chemistry",
        kp_ids=["sxp-math-f450a7eb7e21", "实数的概念与分类：先看能否化成分数"],
        source="mistake",
    )
    gen = store.add_bank_entry(
        child,
        question="下列关于空气组成的说法中，正确的是（ ）",
        correct_answer="A",
        subject="math",
        kp_ids=["空气的组成", "体积分数"],
        source="generated",
        source_ref="空气的组成与体积分数",
    )
    listed = store.list_bank_entries(child)
    by_id = {item["id"]: item for item in listed["items"]}
    assert by_id[gen["id"]]["subject"] == "chemistry"
    repaired_kp = by_id[wrong["id"]]["kp_ids"]
    assert "sxp-math-f450a7eb7e21" not in repaired_kp
    assert "实数的概念与分类：先看能否化成分数" not in repaired_kp


def test_bank_import_http_flow(home):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from deeptutor.api.routers.tutor_study import router

    app = FastAPI()
    app.include_router(router, prefix="/api")
    bank = "/api/tutor/practice/bank"
    child = "kid-flow"
    payload = {"child_id": child, "include_variants": True, "subject": "math"}
    with TestClient(app) as client:
        def copy_questions(**overrides):
            response = client.post(bank + "/import-mistakes", json={**payload, **overrides})
            assert response.status_code == 200
            return response.json()

        assert copy_questions()["imported"] == 0
        MistakeStore(home).add(Mistake(child_id=child, subject="math",
            question_text="12+15=?", correct_answer="27"))
        assert copy_questions(subject="physics")["imported"] == 0
        assert copy_questions(child_id="kid-other")["imported"] == 0
        result = copy_questions()
        assert result["imported"] == 1
        entry = result["entries"][0]
        assert copy_questions()["imported"] == 0
        assert client.get(bank, params={"child_id": child}).json()["total"] == 1
        answer = client.post(f"{bank}/{entry['id']}/answer", json={"child_id": child, "answer": "27"})
        assert answer.status_code == 200
        assert answer.json()["correct"]
