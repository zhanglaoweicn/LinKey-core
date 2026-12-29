"""Student adjudication on a graded mistake: dispute + supplement (re-grade).

Ports the bounded interaction from a consumer study app (2026-12-20):
a wrong verdict is not final — the learner can dispute it ("I think I'm right")
or supply a clearer/complete answer, limited to a small number of attempts.
Re-grading is image-authoritative when a snapshot exists; an overturned verdict
archives the mistake (it leaves the review queue) while keeping full history.
"""

from __future__ import annotations

import base64
import time
from typing import Any, Awaitable, Callable

from deeptutor.services.mistakes.models import Mistake, MistakeStatus
from deeptutor.services.mistakes.store import MistakeStore

DISPUTE_LIMIT = 2
SUPPLEMENT_LIMIT = 2

GradeFn = Callable[..., Awaitable[dict[str, Any]]]


def _strip_data_url(image: str) -> str:
    text = str(image or "").strip()
    if text.startswith("data:") and "," in text:
        return text.split(",", 1)[1]
    return text


async def _default_grade(question_text: str, child_answer: str, **kwargs: Any) -> dict[str, Any]:
    from deeptutor.services.mistakes.grading import grade_answer

    return await grade_answer(question_text, child_answer, **kwargs)


def _snapshot_base64(store: MistakeStore, mistake: Mistake) -> str:
    rel = str(mistake.snapshot_path or "").strip()
    if not rel:
        return ""
    try:
        data = store.read_snapshot(rel)
    except Exception:  # noqa: BLE001 — missing snapshot falls back to text grading
        return ""
    if not data:
        return ""
    return base64.b64encode(data).decode("ascii")


def _verdict_summary(
    verdict: dict[str, Any], *, source: str, previous: str, note: str
) -> dict[str, Any]:
    correct = verdict.get("correct")
    return {
        "value": (
            "correct" if correct is True
            else "incorrect" if correct is False
            else "uncertain"
        ),
        "reason": str(verdict.get("explanation") or ""),
        "source": source,
        "error_types": [str(x) for x in (verdict.get("error_tags") or []) if str(x)],
        "knowledge": [str(x) for x in (verdict.get("knowledge") or []) if str(x)],
        "correct_answer": str(verdict.get("correct_answer") or ""),
        "previous": previous,
        "review_note": note[:300],
    }


def _check_owner(mistake: Mistake, child_id: str) -> dict[str, Any] | None:
    if child_id and mistake.child_id and mistake.child_id != child_id:
        return {"ok": False, "error": "这道错题属于另一个学习档案"}
    return None


def _apply_verdict(
    mistake: Mistake, verdict: dict[str, Any], *, overturned: bool, source: str
) -> None:
    explanation = str(verdict.get("explanation") or "").strip()
    correct_answer = str(verdict.get("correct_answer") or "").strip()
    if overturned:
        mistake.status = MistakeStatus.ARCHIVED
        mistake.correction_status = "overturned"
        mistake.needs_review = False
        if correct_answer:
            mistake.correct_answer = correct_answer[:300]
        if explanation:
            mistake.mistake_analysis = explanation[:1000]
        return
    if verdict.get("correct") is None:
        mistake.needs_review = True
    tags = [str(x) for x in (verdict.get("error_tags") or []) if str(x)]
    if tags:
        mistake.error_tags = tags
    if explanation:
        mistake.mistake_analysis = explanation[:1000]
    if correct_answer and not mistake.correct_answer:
        mistake.correct_answer = correct_answer[:300]


async def dispute_mistake(
    store: MistakeStore,
    mistake_id: str,
    *,
    child_id: str = "",
    reason: str = "",
    image_base64: str = "",
    grade_fn: GradeFn | None = None,
) -> dict[str, Any]:
    """Student disputes an incorrect verdict; re-grade with image authority."""
    mistake = store.get(str(mistake_id or ""))
    if mistake is None:
        return {"ok": False, "error": "这道错题不存在，可能已被删除"}
    denied = _check_owner(mistake, str(child_id or ""))
    if denied:
        return denied
    if mistake.correction_status == "overturned":
        return {"ok": False, "code": "already_overturned", "error": "这道题已改判为正确"}
    if int(mistake.disputes_left) <= 0:
        return {
            "ok": False,
            "code": "dispute_limit",
            "error": "这道题的申诉次数用完了。",
            "disputes_left": 0,
        }
    image = _strip_data_url(image_base64) or _snapshot_base64(store, mistake)
    grader = grade_fn or _default_grade
    verdict = await grader(
        mistake.question_text,
        mistake.wrong_answer,
        question_latex=mistake.question_latex,
        grade_band=mistake.grade_band,
        subject=mistake.subject,
        image_base64=image,
    )
    if verdict.get("correct") is None and verdict.get("error"):
        return {"ok": False, "code": "grading_failed", "error": "未取得批改结果，未扣次数，请重试。"}
    overturned = verdict.get("correct") is True
    mistake.disputes_left = max(0, int(mistake.disputes_left) - 1)
    summary = _verdict_summary(
        verdict,
        source="dispute",
        previous="incorrect",
        note=str(reason or ""),
    )
    entry: dict[str, Any] = {
        "at": time.time(),
        "kind": "dispute",
        "reason": str(reason or "").strip()[:300],
        "answer": str(mistake.wrong_answer or "")[:300],
        "overturned": overturned,
        "verdict": summary,
    }
    mistake.verdict_history = [*(mistake.verdict_history or []), entry][-12:]
    _apply_verdict(mistake, verdict, overturned=overturned, source="dispute")
    store.update(mistake)
    return {
        "ok": True,
        "mistake_id": mistake.id,
        "overturned": overturned,
        "verdict": summary,
        "disputes_left": int(mistake.disputes_left),
        "supplements_left": int(mistake.supplements_left),
        "status": str(getattr(mistake.status, "value", mistake.status)),
        "correction_status": mistake.correction_status,
        "needs_review": mistake.needs_review,
    }


async def supplement_mistake(
    store: MistakeStore,
    mistake_id: str,
    *,
    child_id: str = "",
    answer: str = "",
    image_base64: str = "",
    grade_fn: GradeFn | None = None,
) -> dict[str, Any]:
    """Student submits a clearer/complete answer to be re-graded."""
    mistake = store.get(str(mistake_id or ""))
    if mistake is None:
        return {"ok": False, "error": "这道错题不存在，可能已被删除"}
    denied = _check_owner(mistake, str(child_id or ""))
    if denied:
        return denied
    if mistake.correction_status == "overturned":
        return {"ok": False, "code": "already_overturned", "error": "这道题已改判为正确"}
    new_answer = str(answer or "").strip()[:500]
    if not new_answer:
        return {"ok": False, "error": "请先输入补充的答案。"}
    if int(mistake.supplements_left) <= 0:
        return {
            "ok": False,
            "code": "supplement_limit",
            "error": "这道题的补充次数用完了，可以直接讲一讲。",
            "supplements_left": 0,
        }
    image = _strip_data_url(image_base64) or _snapshot_base64(store, mistake)
    grader = grade_fn or _default_grade
    verdict = await grader(
        mistake.question_text,
        new_answer,
        question_latex=mistake.question_latex,
        grade_band=mistake.grade_band,
        subject=mistake.subject,
        image_base64=image,
    )
    if verdict.get("correct") is None and verdict.get("error"):
        return {"ok": False, "code": "grading_failed", "error": "未取得批改结果，未扣次数，请重试。"}
    overturned = verdict.get("correct") is True
    previous_answer = str(mistake.wrong_answer or "")
    mistake.supplements_left = max(0, int(mistake.supplements_left) - 1)
    mistake.wrong_answer = new_answer
    summary = _verdict_summary(
        verdict,
        source="supplement",
        previous="incorrect",
        note="",
    )
    entry: dict[str, Any] = {
        "at": time.time(),
        "kind": "supplement",
        "previous_answer": previous_answer[:300],
        "answer": new_answer[:300],
        "overturned": overturned,
        "verdict": summary,
    }
    mistake.verdict_history = [*(mistake.verdict_history or []), entry][-12:]
    _apply_verdict(mistake, verdict, overturned=overturned, source="supplement")
    store.update(mistake)
    return {
        "ok": True,
        "mistake_id": mistake.id,
        "overturned": overturned,
        "verdict": summary,
        "disputes_left": int(mistake.disputes_left),
        "supplements_left": int(mistake.supplements_left),
        "status": str(getattr(mistake.status, "value", mistake.status)),
        "correction_status": mistake.correction_status,
        "needs_review": mistake.needs_review,
    }


__all__ = [
    "DISPUTE_LIMIT",
    "SUPPLEMENT_LIMIT",
    "dispute_mistake",
    "supplement_mistake",
]
