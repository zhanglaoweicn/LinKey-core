"""Child-scoped interactive review books built on LinKey's Book Engine.

The Book Engine's data models, block taxonomy, storage layout, progress model,
quiz attempts and Markdown export are reused unchanged.  The only LinkTutor
specific piece is the deterministic builder: it turns the child's mistake
notebook (and bank entries) into a ready-to-read review book without requiring
an LLM call.  Each book lives in its own child workspace so siblings never see
each other's books.
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from deeptutor.book.export import render_book_markdown
from deeptutor.book.models import (
    Block,
    BlockStatus,
    BlockType,
    Book,
    BookDepth,
    BookInputs,
    BookStatus,
    Chapter,
    ContentType,
    Page,
    PageStatus,
    Progress,
    QuizAttempt,
    Spine,
)
from deeptutor.book.storage import BookStorage
from deeptutor.services.path_service import PathService
from deeptutor.services.tutor_study.store import child_dir_name, resolve_child


def _child_root(child_id: str, home: str | Any | None = None) -> Path:
    from deeptutor.runtime.home import get_runtime_home

    base = Path(home or get_runtime_home())
    safe = child_dir_name(child_id)
    root = base / "data" / "user" / "tutor_children" / safe
    root.mkdir(parents=True, exist_ok=True)
    return root


def _child_path_service(child_id: str, home: str | Any | None = None) -> PathService:
    return PathService(workspace_root=_child_root(child_id, home))


def _storage(child_id: str, home: str | Any | None = None) -> BookStorage:
    return BookStorage(path_service=_child_path_service(child_id, home))


def _child_id_from_book(manifest: Book | None) -> str:
    if manifest is None:
        return ""
    metadata = manifest.metadata if isinstance(manifest.metadata, dict) else {}
    return str(metadata.get("child_id") or "")


def list_books(
    child_id: str,
    *,
    home: str | Any | None = None,
) -> list[dict[str, Any]]:
    child = resolve_child(child_id)
    storage = _storage(child, home)
    rows: list[dict[str, Any]] = []
    for book_id in storage.list_book_ids():
        book = storage.load_book(book_id)
        if book is None:
            continue
        # Legacy/global books or another child's book are never listed.
        if _child_id_from_book(book) != child:
            continue
        progress = storage.load_progress(book_id)
        rows.append(
            {
                "id": book.id,
                "title": book.title,
                "description": book.description,
                "status": book.status.value,
                "language": book.language,
                "page_count": book.page_count,
                "chapter_count": book.chapter_count,
                "created_at": book.created_at,
                "updated_at": book.updated_at,
                "visited_pages": len(progress.visited_page_ids) if progress else 0,
                "bookmarked_pages": len(progress.bookmarked_page_ids) if progress else 0,
                "metadata": book.metadata,
            }
        )
    rows.sort(key=lambda row: float(row.get("updated_at") or 0), reverse=True)
    return rows


def _review_title(point: str) -> str:
    """Keep card keys for progress tracking, never as the child's chapter name."""
    if not re.fullmatch(r"(?:sxp-)?[a-z]+-[a-z0-9_-]*[0-9][a-z0-9_-]*", point):
        return point
    try:
        from deeptutor.services.knowledge_cards.store import get_card
        card = get_card(point) or {}
        title = str(card.get("title") or card.get("name") or "").strip()
        if title and title != point:
            return title
    except (OSError, ValueError, KeyError):
        pass
    return "错题回顾"


def _display_chapters(spine: Spine | None, pages: list[Page]) -> None:
    # Apply to in-memory copies so existing books retain their IDs and bookmarks.
    from deeptutor.services.knowledge_cards.match import generic_prompt_overlap

    for item in [*pages, *(spine.chapters if spine else [])]:
        old = item.title
        if old and (title := _review_title(old)) != old:
            if isinstance(item, Page):
                questions = [q.get("question", "") for block in item.blocks
                             if block.type == BlockType.QUIZ
                             for q in block.payload.get("questions", []) if isinstance(q, dict)]
                if questions and all(generic_prompt_overlap(str(q), title) for q in questions):
                    title = "错题回顾"
            else:
                title = next((page.title for page in pages if page.chapter_id == item.id), title)
            item.title = title
            item.learning_objectives = [text.replace(old, title) for text in item.learning_objectives]


def get_book(
    child_id: str,
    book_id: str,
    *,
    include_blocks: bool = True,
    home: str | Any | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    storage = _storage(child, home)
    book = storage.load_book(book_id)
    if book is None or _child_id_from_book(book) != child:
        return None
    spine = storage.load_spine(book_id)
    progress = storage.load_progress(book_id)
    pages: list[dict[str, Any]] = []
    stored_pages = storage.list_pages(book_id)
    _display_chapters(spine, stored_pages)
    for page in sorted(stored_pages, key=lambda p: (p.order, p.created_at)):
        item = page.model_dump(mode="json")
        if not include_blocks:
            item.pop("blocks", None)
        pages.append(item)
    return {
        "book": book.model_dump(mode="json"),
        "spine": spine.model_dump(mode="json") if spine else None,
        "pages": pages,
        "progress": progress.model_dump(mode="json") if progress else None,
    }


def delete_book(
    child_id: str,
    book_id: str,
    *,
    home: str | Any | None = None,
) -> bool:
    child = resolve_child(child_id)
    storage = _storage(child, home)
    book = storage.load_book(book_id)
    if book is None or _child_id_from_book(book) != child:
        return False
    return bool(storage.delete_book(book_id))


def export_markdown(
    child_id: str,
    book_id: str,
    *,
    home: str | Any | None = None,
) -> tuple[str, str] | None:
    child = resolve_child(child_id)
    storage = _storage(child, home)
    book = storage.load_book(book_id)
    if book is None or _child_id_from_book(book) != child:
        return None
    spine = storage.load_spine(book_id)
    pages = storage.list_pages(book_id)
    _display_chapters(spine, pages)
    markdown = render_book_markdown(book, spine, pages)
    from deeptutor.book.export import export_filename

    return export_filename(book), markdown


def _subject_label(subject: str) -> str:
    return {
        "math": "数学",
        "physics": "物理",
        "chemistry": "化学",
        "biology": "生物",
        "geography": "地理",
        "chinese": "语文",
        "english": "英语",
        "other": "综合",
    }.get(str(subject or "").strip(), str(subject or "").strip() or "综合")


def _mistake_to_question(mistake: Any) -> dict[str, Any]:
    return {
        "question_id": f"m_{mistake.id}",
        "question": mistake.question_text or "",
        "question_type": "choice" if mistake.options else "written",
        "options": dict(mistake.options or {}),
        "correct_answer": mistake.correct_answer or "",
        "explanation": mistake.mistake_analysis or "",
        "difficulty": "medium",
        "error_tags": list(mistake.error_tags or []),
    }


def build_book_from_mistakes(
    child_id: str,
    *,
    title: str = "",
    subject: str = "",
    limit: int = 30,
    include_variants: bool = True,
    description: str = "",
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Create a ready interactive review book from the child's active mistakes."""
    from deeptutor.services.mistakes.models import MistakeStatus
    from deeptutor.services.mistakes.store import MistakeStore

    child = resolve_child(child_id)
    mistakes = [
        m
        for m in MistakeStore().list(child_id=child, status=MistakeStatus.ACTIVE.value)
        if str(m.question_text or "").strip() and (not subject or str(m.subject or "") == subject)
    ]
    if not mistakes:
        raise ValueError("错题本里还没有可用来编书的错题")

    groups: "OrderedDict[str, list[Any]]" = OrderedDict()
    for mistake in mistakes[: max(1, min(int(limit or 30), 100))]:
        point = (
            str(mistake.card_id or "").strip()
            or (str(mistake.knowledge_points[0]).strip() if mistake.knowledge_points else "")
            or _subject_label(str(mistake.subject or ""))
        )
        groups.setdefault(point, []).append(mistake)

    storage = _storage(child, home)
    now = time.time()
    book_id = f"bk_{int(now * 1000):x}"
    book_title = str(title or "").strip() or (
        f"{_subject_label(subject) if subject else '错题'}复习书"
    )
    chapters: list[Chapter] = []
    pages: list[Page] = []
    for order, (point, items) in enumerate(groups.items()):
        chapter_id = f"ch_{order + 1}_{abs(hash(point)) % 100000:05d}"
        point = _review_title(point)
        page = Page(
            id=f"pg_{order + 1}_{abs(hash(point)) % 100000:05d}",
            book_id=book_id,
            chapter_id=chapter_id,
            title=point,
            learning_objectives=[f"能独立做对「{point}」相关题目"],
            content_type=ContentType.PRACTICE,
            status=PageStatus.READY,
            order=order,
            blocks=[],
        )
        for index, mistake in enumerate(items, start=1):
            analysis = str(mistake.mistake_analysis or "").strip()
            question_text = str(mistake.question_text or "").strip()
            answer = str(mistake.correct_answer or "").strip()
            body_parts = [f"**第 {index} 题**\n\n{question_text}"]
            if mistake.options:
                body_parts.append(
                    "\n".join(f"- **{key.upper()}.** {value}" for key, value in mistake.options.items())
                )
            if answer:
                body_parts.append(f"\n**正确答案：** {answer}")
            if analysis:
                body_parts.append(f"\n**错因分析：** {analysis}")
            from deeptutor.services.tutor_study.profile import _ERROR_TAG_CN
            tags = [_ERROR_TAG_CN.get(str(tag), str(tag)) for tag in mistake.error_tags if str(tag).strip()]
            if tags:
                body_parts.append(f"\n**错因标签：** {'、'.join(tags)}")
            page.blocks.append(
                Block(
                    id=f"blk_{order}_{index}_text",
                    type=BlockType.TEXT,
                    status=BlockStatus.READY,
                    payload={"body": "\n".join(body_parts)},
                )
            )
            if analysis:
                page.blocks.append(
                    Block(
                        id=f"blk_{order}_{index}_callout",
                        type=BlockType.CALLOUT,
                        status=BlockStatus.READY,
                        payload={"label": "易错点", "body": analysis},
                    )
                )
            questions = [_mistake_to_question(mistake)]
            if include_variants:
                for variant in mistake.variants or []:
                    text = str(variant.get("text") or "").strip()
                    v_answer = str(variant.get("answer") or "").strip()
                    if text and v_answer:
                        questions.append(
                            {
                                "question_id": f"v_{mistake.id}_{len(questions)}",
                                "question": text,
                                "question_type": "written",
                                "options": {},
                                "correct_answer": v_answer,
                                "explanation": "",
                                "difficulty": str(variant.get("difficulty") or "medium"),
                            }
                        )
            page.blocks.append(
                Block(
                    id=f"blk_{order}_{index}_quiz",
                    type=BlockType.QUIZ,
                    status=BlockStatus.READY,
                    payload={"questions": questions, "topic": point},
                    metadata={
                        "kp_ids": [
                            item
                            for item in [mistake.card_id, *mistake.knowledge_points]
                            if str(item).strip()
                        ],
                        "source_mistake_id": mistake.id,
                    },
                )
            )
        pages.append(page)
        chapter = Chapter(
            id=chapter_id,
            title=point,
            learning_objectives=list(page.learning_objectives),
            content_type=ContentType.PRACTICE,
            page_ids=[page.id],
            order=order,
            summary=f"{len(items)} 道错题",
        )
        chapters.append(chapter)

    book = Book(
        id=book_id,
        revision=1,
        title=book_title,
        description=str(description or "").strip()
        or f"根据 {sum(len(v) for v in groups.values())} 道错题自动编成的复习书",
        status=BookStatus.READY,
        language="zh",
        depth=BookDepth.STANDARD,
        page_count=len(pages),
        chapter_count=len(chapters),
        created_at=now,
        updated_at=now,
        metadata={
            "child_id": child,
            "source": "mistakes",
            "subject": subject,
            "generator": "tutor_study.books",
        },
    )
    spine = Spine(book_id=book_id, chapters=chapters)
    storage.save_book(book)
    storage.save_inputs(
        book_id,
        BookInputs(
            user_intent=book_title,
            language="zh",
            source_refs=[{"kind": "mistakes", "subject": subject, "count": sum(len(v) for v in groups.values())}],
        ),
    )
    storage.save_spine(spine)
    for page in pages:
        storage.save_page(page)
    storage.save_progress(Progress(book_id=book_id, current_page_id=pages[0].id))
    return get_book(child, book_id, home=home) or {}


def mark_visited(
    child_id: str,
    book_id: str,
    page_id: str,
    *,
    home: str | Any | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    storage = _storage(child, home)
    book = storage.load_book(book_id)
    if book is None or _child_id_from_book(book) != child:
        return None
    page = storage.load_page(book_id, page_id)
    if page is None:
        raise ValueError("page not found")
    progress = storage.load_progress(book_id) or Progress(book_id=book_id)
    progress.current_page_id = page_id
    if page_id not in progress.visited_page_ids:
        progress.visited_page_ids.append(page_id)
    progress.updated_at = time.time()
    storage.save_progress(progress)
    return progress.model_dump(mode="json")


def toggle_bookmark(
    child_id: str,
    book_id: str,
    page_id: str,
    *,
    home: str | Any | None = None,
) -> dict[str, Any] | None:
    child = resolve_child(child_id)
    storage = _storage(child, home)
    book = storage.load_book(book_id)
    if book is None or _child_id_from_book(book) != child:
        return None
    if storage.load_page(book_id, page_id) is None:
        raise ValueError("page not found")
    progress = storage.load_progress(book_id) or Progress(book_id=book_id)
    if page_id in progress.bookmarked_page_ids:
        progress.bookmarked_page_ids.remove(page_id)
    else:
        progress.bookmarked_page_ids.append(page_id)
    progress.updated_at = time.time()
    storage.save_progress(progress)
    return progress.model_dump(mode="json")


def submit_quiz_answer(
    child_id: str,
    book_id: str,
    *,
    page_id: str,
    block_id: str,
    question_id: str,
    answer: str,
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Grade one book quiz answer, update progress, and write K12 evidence."""
    from deeptutor.services.tutor_study.practice import grade_entry

    child = resolve_child(child_id)
    storage = _storage(child, home)
    book = storage.load_book(book_id)
    if book is None or _child_id_from_book(book) != child:
        raise ValueError("book not found")
    page = storage.load_page(book_id, page_id)
    if page is None:
        raise ValueError("page not found")
    block = next((b for b in page.blocks if b.id == block_id), None)
    if block is None or block.type != BlockType.QUIZ:
        raise ValueError("quiz block not found")
    questions = block.payload.get("questions") if isinstance(block.payload, dict) else None
    if not isinstance(questions, list):
        raise ValueError("quiz has no questions")
    question = next(
        (
            q
            for q in questions
            if isinstance(q, dict)
            and (
                str(q.get("question_id") or q.get("id") or "") == str(question_id)
                or str(q.get("question") or "") == str(question_id)
            )
        ),
        None,
    )
    if question is None and questions and str(question_id) in {"0", ""}:
        question = questions[0]
    if question is None:
        raise ValueError("question not found")
    if not str(question.get("correct_answer") or "").strip():
        raise ValueError("没有参考答案，请和家长或老师核对。这道题不计分。")
    correct = grade_entry(
        {
            "question": question.get("question", ""),
            "correct_answer": question.get("correct_answer", ""),
            "question_type": question.get("question_type", "written"),
            "options": question.get("options") or {},
        },
        answer,
    )
    progress = storage.load_progress(book_id) or Progress(book_id=book_id)
    progress.quiz_attempts.append(
        QuizAttempt(
            block_id=block_id,
            page_id=page_id,
            question_id=str(question.get("question_id") or question_id),
            user_answer=str(answer or ""),
            is_correct=correct,
        )
    )
    if correct:
        progress.score = int(progress.score or 0) + 1
    elif page.chapter_id and page.chapter_id not in progress.weak_chapters:
        progress.weak_chapters.append(page.chapter_id)
    progress.updated_at = time.time()
    storage.save_progress(progress)

    evidence_recorded = False
    kp_ids = list((block.metadata or {}).get("kp_ids") or [])
    if kp_ids:
        try:
            from deeptutor.services.k12_study.evidence import record_evidence

            record_evidence(
                {
                    "child_id": child,
                    "node_id": str(kp_ids[0]),
                    "subject": _subject_from_title(page.title),
                    "title": str(kp_ids[0]),
                    "evidence_type": "application",
                    "result": "correct" if correct else "incorrect",
                    "independence": "independent",
                    "source": "tutor_book_quiz",
                    "source_id": f"{book_id}:{page_id}:{block_id}:{question_id}",
                    "metadata": {"book_id": book_id, "page_id": page_id},
                },
                home=str(home) if home else None,
            )
            evidence_recorded = True
        except Exception:  # noqa: BLE001 — book results must still be saved
            pass
    return {
        "correct": correct,
        "correct_answer": str(question.get("correct_answer") or ""),
        "explanation": str(question.get("explanation") or ""),
        "progress": progress.model_dump(mode="json"),
        "evidence_recorded": evidence_recorded,
    }


def _subject_from_title(title: str) -> str:
    for label, key in (
        ("数学", "math"),
        ("物理", "physics"),
        ("化学", "chemistry"),
        ("生物", "biology"),
        ("地理", "geography"),
        ("语文", "chinese"),
        ("英语", "english"),
    ):
        if label in str(title or ""):
            return key
    return ""


__all__ = [
    "build_book_from_mistakes",
    "delete_book",
    "export_markdown",
    "get_book",
    "list_books",
    "mark_visited",
    "submit_quiz_answer",
    "toggle_bookmark",
]
