"""Practice center: question bank, generation, grading and review scheduling.

The scheduling arithmetic is LinKey's existing ``practice.scheduler`` (a
deterministic SM-2-style policy).  Question generation reuses the same LLM
service, JSON extractor and deterministic verifiers as the mistake variant
pipeline, but is grounded in a knowledge point / weak spot rather than one
wrong question.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Awaitable, Callable

from deeptutor.learning.grading import grade_answer
from deeptutor.services.answer_verification import compare_answers
from deeptutor.services.tutor_study import store
from deeptutor.services.tutor_study.store import resolve_child

logger = logging.getLogger(__name__)

Generator = Callable[[str], Awaitable[str]]

_GENERATE_PROMPT = """你是 K12 学科命题老师。请围绕下面的学习目标/薄弱点出 {count} 道练习题。

学科：{subject}
学段：{grade_band}
知识点：{topic}
薄弱点/错因：{weakness}
难度：{difficulty}

要求：
1. 只考 {topic}，每题有明确答案；选择题给出 4 个选项（键 A/B/C/D）且答案只写一个字母。
2. 题型多样化：概念判断、基础计算、变式应用；不要出重复题、不要出超纲题。
3. 每道题必须给出：question（题干，优先使用普通数学符号，LaTeX 反斜杠须按 JSON 规则双写）、question_type（choice/short/open）、
   options（仅选择题，{{"A":"...","B":"...","C":"...","D":"..."}}）、correct_answer、
   explanation（简明解析）、difficulty（easy/medium/hard）、kp_ids（知识点标签数组）。
4. 只返回 JSON 对象：{{"questions": [{{...}}]}}，不要 Markdown 代码块之外的解释。
"""


def _verify_generated(item: dict[str, Any]) -> str:
    """Return an empty string when valid, else a rejection reason."""
    question = str(item.get("question") or item.get("text") or "").strip()
    answer = str(item.get("correct_answer") or item.get("answer") or "").strip()
    if not question:
        return "missing question"
    if not answer:
        return "missing answer"
    # Reuse the mistake variant verifiers for deterministic safety checks.
    try:
        from deeptutor.services.mistakes.variants import (
            verify_variant_answer,
            verify_variant_choice,
        )

        probe = {"text": question, "answer": answer}
        if verify_variant_answer(probe) is False:
            return "arithmetic answer mismatch"
        if verify_variant_choice(probe) is False:
            return "choice answer not in options"
    except Exception:  # noqa: BLE001 — verifier failure must not block valid questions
        pass
    return ""


def grade_entry(entry: dict[str, Any], user_answer: str) -> bool:
    """Grade one practice answer deterministically (no network)."""
    given = str(user_answer or "").strip()
    expected = str(entry.get("correct_answer") or "").strip()
    if not given or not expected:
        return False
    qtype = str(entry.get("question_type") or "short").strip().lower()
    # Legacy imports sometimes keep the options inline and label the item short.
    options = entry.get("options") or {}
    labels = set(re.findall(r"(?:^|\s)([A-H])[.．、)]", str(entry.get("question") or "")))
    if qtype == "choice" or (qtype == "short" and {"A", "B"} <= labels):
        key = re.fullmatch(r"([A-H])\s*(?:[（(](.+)[）)]|[：:.．]\s*(.+))", expected, re.S)
        if key and re.fullmatch(r"[A-Ha-h]", given) and key[1] in (options or labels):
            detail = (key[2] or key[3]).strip()
            if detail and not re.fullmatch(r"[A-H](?:[,，、 ]*[A-H])*", detail):
                return given.upper() == key[1]
    if qtype == "choice":
        # Accept "A", "a", or the option text itself.
        expected_norm = expected.strip().upper()
        given_norm = given.strip().upper()
        if given_norm == expected_norm:
            return True
        options = entry.get("options") or {}
        chosen_text = str(options.get(given_norm, "") or "").strip()
        expected_text = str(options.get(expected_norm, "") or "").strip()
        if chosen_text and expected_text and chosen_text == expected_text:
            return True
        if len(given_norm) == 1 and len(expected_norm) == 1:
            return False
    verdict = compare_answers(expected, given)
    if verdict is not None:
        return bool(verdict)
    try:
        return bool(grade_answer(given, expected, qtype if qtype in {"choice", "short", "open"} else "short"))
    except Exception:  # noqa: BLE001
        return False


def import_from_mistakes(
    child_id: str,
    *,
    subject: str = "",
    status: str = "",
    limit: int = 100,
    include_variants: bool = False,
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Copy the child's mistake-notebook questions into the personal bank."""
    from deeptutor.services.mistakes.models import MistakeStatus
    from deeptutor.services.mistakes.store import MistakeStore

    child = resolve_child(child_id)
    # Default to active mistakes (待订正); resolved/archived mistakes stay out
    # unless an explicit status is requested.
    from deeptutor.services.mistakes.models import MistakeStatus

    items = MistakeStore().list(
        child_id=child, status=status or MistakeStatus.ACTIVE.value
    )
    if subject:
        items = [m for m in items if str(m.subject or "") == subject]
    added: list[dict[str, Any]] = []
    skipped = 0
    for mistake in items[: max(1, min(int(limit or 100), 500))]:
        # A title matched by common English words is weaker than a graded topic.
        topics = [str(k).strip() for k in mistake.knowledge_points if str(k).strip()]
        card = str(mistake.card_id or "")
        if topics and card.startswith("pilot61-english-"):
            card = ""
        kp_ids = list(dict.fromkeys(([card] if card else []) + topics))
        tags = [str(tag) for tag in mistake.error_tags if str(tag).strip()]
        grade_band = str(mistake.grade_band or "").strip()
        if not grade_band:
            try:
                from deeptutor.services import profiles

                grade_band = str(profiles.grade_band_for(child) or "")
            except Exception:  # noqa: BLE001 — 档案缺失不挡导入
                grade_band = ""
        try:
            entry = store.add_bank_entry(
                child,
                question=mistake.question_text,
                question_latex=mistake.question_latex,
                correct_answer=mistake.correct_answer,
                explanation=mistake.mistake_analysis or "",
                options=mistake.options or {},
                question_type="choice" if mistake.options else "short",
                subject=str(mistake.subject or ""),
                grade_band=grade_band,
                kp_ids=kp_ids,
                error_tags=tags,
                source="mistake",
                report_merge=True,
                source_ref=mistake.id,
                home=home,
            )
            added.append(entry)
        except ValueError:
            skipped += 1
            continue
        if include_variants:
            for index, variant in enumerate(mistake.variants or []):
                text = str(variant.get("text") or "").strip()
                answer = str(variant.get("answer") or "").strip()
                if not text or not answer:
                    skipped += 1
                    continue
                try:
                    added.append(
                        store.add_bank_entry(
                            child,
                            question=text,
                            correct_answer=answer,
                            explanation=str(variant.get("explanation") or ""),
                            question_type="choice" if ("A." in text or "A、" in text) else "short",
                            subject=str(mistake.subject or ""),
                            grade_band=grade_band,
                            kp_ids=kp_ids,
                            error_tags=tags,
                            difficulty=str(variant.get("difficulty") or "medium"),
                            source="mistake_variant",
                            report_merge=True,
                            source_ref=f"{mistake.id}#v{index}",
                            home=home,
                        )
                    )
                except ValueError:
                    skipped += 1
    # Keep status import used for callers that filter resolved mistakes.
    _ = MistakeStatus
    created = [entry for entry in added if not entry.get("_merged")]
    skipped += len(added) - len(created)
    return {"imported": len(created), "skipped": skipped, "entries": created}


# Match escape pairs first, so already encoded LaTeX and JSON escapes survive.
# Commands starting with f/t/b/r/n can silently become control characters.
_MATH_ESCAPE = re.compile(
    r'\\\\|\\(?=(?:frac|times|text|theta|beta|begin|boxed|right|neq|notin|nu|to|tan|bar|vec|sqrt|left|cdot|div|leq|geq|end)\b|[()\[\]{}%$^_,;! ]|(?![bfnrtu])[a-zA-Z])'
)


def _practice_json(raw: str) -> dict:
    from deeptutor.agents.llm_json import extract_json

    # Restrict the repair to practice responses, and still reject malformed JSON.
    return extract_json(_MATH_ESCAPE.sub(lambda m: "\\\\", raw))


async def generate_questions(
    child_id: str,
    *,
    topic: str = "",
    subject: str = "",
    grade_band: str = "",
    count: int = 3,
    difficulty: str = "medium",
    error_tags: list[str] | None = None,
    kp_ids: list[str] | None = None,
    teaching_source: str = "",
    generator: Generator | None = None,
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Generate practice questions for a weak spot and save them to the bank."""
    child = resolve_child(child_id)
    clean_topic = str(topic or "").strip()
    clean_subject = str(subject or "").strip()
    if not clean_topic and not clean_subject:
        raise ValueError("topic or subject is required")
    if not clean_subject and clean_topic:
        try:
            from deeptutor.services.knowledge_cards.match import detect_subject

            clean_subject = str(detect_subject(clean_topic) or "")
        except Exception:  # noqa: BLE001 — 学科推断失败不挡出题
            clean_subject = ""
    if not str(grade_band or "").strip():
        try:
            from deeptutor.services import profiles

            grade_band = str(profiles.grade_band_for(child) or "")
        except Exception:  # noqa: BLE001
            grade_band = ""
    n = max(1, min(int(count or 3), 10))
    prompt = _GENERATE_PROMPT.format(
        count=n,
        subject=clean_subject or "综合",
        grade_band=grade_band or "未指定",
        topic=clean_topic or clean_subject,
        weakness="、".join(error_tags or []) or "未指定",
        difficulty=difficulty or "medium",
    )
    from deeptutor.services.teaching_context import exercise_context

    prepared = await exercise_context(child, clean_topic, clean_subject, (kp_ids or [""])[0], teaching_source)
    if teaching_source and not prepared.sources:
        raise ValueError("指定资料无法核验，请回到资料与学情刷新后再出题。")
    if prepared.block:
        prompt += "\n\n" + prepared.block + "\n严格按原格式返回 JSON，不在题目中包含出处、学生记录或答案提示。"
    if generator is not None:
        raw = await generator(prompt)
    else:
        from deeptutor.services.llm import complete

        raw = await complete(
            prompt,
            system_prompt="你是严谨的 K12 命题老师，只输出要求的 JSON。",
            temperature=0.4,
            max_tokens=4096,
        )
    try:
        data = _practice_json(raw)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"question generation returned invalid JSON: {exc}") from exc
    raw_items = data.get("questions") if isinstance(data, dict) else None
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("question generation returned no questions")
    saved: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    for raw_item in raw_items[:n]:
        if not isinstance(raw_item, dict):
            continue
        item = dict(raw_item)
        if not item.get("question") and item.get("text"):
            item["question"] = item["text"]
        if not item.get("correct_answer") and item.get("answer"):
            item["correct_answer"] = item["answer"]
        reason = _verify_generated(item)
        if reason:
            rejected.append({"question": str(item.get("question") or "")[:80], "reason": reason})
            continue
        options = item.get("options") if isinstance(item.get("options"), dict) else {}
        qtype = str(item.get("question_type") or ("choice" if options else "short")).lower()
        if qtype not in {"choice", "short", "open"}:
            qtype = "choice" if options else "short"
        entry = store.add_bank_entry(
            child,
            question=str(item["question"]),
            question_latex=str(item.get("question_latex") or ""),
            correct_answer=str(item["correct_answer"]),
            explanation=str(item.get("explanation") or ""),
            options=options,
            question_type=qtype,
            subject=clean_subject or str(item.get("subject") or ""),
            grade_band=grade_band,
            kp_ids=list(kp_ids or []) or [str(x) for x in item.get("kp_ids") or [] if str(x).strip()],
            error_tags=list(error_tags or []),
            difficulty=str(item.get("difficulty") or difficulty or "medium"),
            source="generated",
            source_ref=clean_topic or clean_subject,
            home=home,
        )
        saved.append(entry)
    return {"generated": len(saved), "rejected": len(rejected), "entries": saved, "rejected_items": rejected,
            "teaching_sources": [{"title": r["title"], "locator": r["locator"]} for r in prepared.sources]}


def practice_queue(
    child_id: str,
    *,
    limit: int = 20,
    subject: str = "",
    kp: str = "",
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Due review items first, then the next unseen/non-mastered items."""
    child = resolve_child(child_id)
    now = time.time()
    items = store.list_bank_entries(
        child,
        subject=subject,
        kp=kp,
        include_mastered=False,
        limit=500,
        home=home,
    )["items"]
    due = [item for item in items if item.get("is_due")]
    upcoming = [item for item in items if not item.get("is_due")]
    due.sort(key=lambda item: float(item.get("due_at") or 0))
    upcoming.sort(key=lambda item: (float(item.get("due_at") or 0), -float(item.get("updated_at") or 0)))
    queue = (due + upcoming)[: max(1, min(int(limit or 20), 100))]
    return {
        "queue": queue,
        "due_count": len(due),
        "total_available": len(items),
        "generated_at": now,
    }


def submit_answer(
    child_id: str,
    entry_id: str,
    answer: str,
    *,
    rating: str = "",
    hints_level: int = 0,
    home: str | Any | None = None,
) -> dict[str, Any]:
    """Grade, advance the schedule, and write unified K12 evidence."""
    child = resolve_child(child_id)
    entry = store.get_bank_entry(child, entry_id, home=home)
    if entry is None:
        raise ValueError("entry not found")
    # 从错题本导入的题可能没有标准答案（读题只拿到题干/选项，没有答案键）。
    # 缺答案时不判错、不扣掌握度、不推进复习计划，由前端展示中性提示。
    if not str(entry.get("correct_answer") or "").strip():
        return {
            "entry": entry,
            "correct": False,
            "ungraded": True,
            "message": "这道题暂未录入标准答案，本次不判分。",
            "evidence_recorded": False,
        }
    independent = int(hints_level or 0) == 0
    correct = grade_entry(entry, answer)
    updated = store.record_bank_review(
        child,
        entry_id,
        correct=correct,
        user_answer=answer,
        rating=rating if independent else ("again" if not correct else "hard"),
        home=home,
    )
    if updated is None:
        raise ValueError("entry not found")
    evidence_recorded = False
    kp_ids = [str(k) for k in updated.get("kp_ids") or [] if str(k).strip()][:3]
    # Missing tags still allow retrieval evidence for this exact exercise.
    evidence_nodes = kp_ids or [f"practice:{entry_id}"]
    if evidence_nodes:
        try:
            from deeptutor.services.k12_study.evidence import record_evidence

            for node_id in evidence_nodes:
                record_evidence(
                    {
                        "child_id": child,
                        "node_id": node_id,
                        "subject": str(updated.get("subject") or ""),
                        "title": node_id if kp_ids else "单题复习（知识点待确认）",
                        "evidence_type": "retrieval",
                        "result": "correct" if correct else "incorrect",
                        "hints_level": int(hints_level or 0),
                        "independence": "independent" if independent else "light_support",
                        "source": "tutor_practice",
                        "source_id": str(updated.get("id") or ""),
                        "metadata": {
                            "entry_id": updated.get("id"),
                            "question_type": updated.get("question_type"),
                            "difficulty": updated.get("difficulty"),
                        },
                    },
                    home=str(home) if home else None,
                )
            evidence_recorded = True
        except Exception:  # noqa: BLE001 — evidence failure must not lose the review
            logger.warning("tutor practice evidence write failed", exc_info=True)
        try:
            from deeptutor.services.tutor_study import plan as plan_service

            for node_id in kp_ids:
                plan_service.sync_objective_after_practice(
                    child, node_id, correct=correct, home=home
                )
        except Exception:  # noqa: BLE001
            logger.debug("plan objective sync skipped", exc_info=True)
    return {
        "entry": updated,
        "correct": correct,
        "evidence_recorded": evidence_recorded,
    }


def practice_overview(
    child_id: str,
    *,
    home: str | Any | None = None,
) -> dict[str, Any]:
    child = resolve_child(child_id)
    stats = store.bank_stats(child, home=home)
    queue = practice_queue(child, limit=30, home=home)
    subjects: dict[str, dict[str, int]] = {}
    for item in store.list_bank_entries(child, limit=500, home=home)["items"]:
        key = str(item.get("subject") or "other")
        bucket = subjects.setdefault(key, {"total": 0, "mastered": 0, "due": 0})
        bucket["total"] += 1
        bucket["mastered"] += int(bool(item.get("mastered")))
        bucket["due"] += int(bool(item.get("is_due")))
    return {
        "stats": stats,
        "due_count": queue["due_count"],
        "queue_preview": queue["queue"][:10],
        "subjects": subjects,
    }
