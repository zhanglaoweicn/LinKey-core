"""云端已验证解题卡查询与本地复核。

本地 solution_cards 仍按 child_id 隔离；当本地未命中时，可向 CloudBase
课件/解题服务查询**精确同题且 status=verified** 的云端解法卡。客户端不
盲信远端：返回前校验 canonical hash、状态、答案/过程一致性，以及可解析
数学题的代入验证；任何异常都失败开放回退本地正常解题。

对应云端接口（scripts/serve_cloud_lessons.py）：
  POST /v1/solutions/lookup
  POST /v1/solutions/contribute
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.question_text import (
    canonical_question_hash,
    extract_answer,
    extract_question_text,
)
from deeptutor.services.solution_cards import (
    lookup_solution_card,
    normalize_answer,
)

logger = logging.getLogger(__name__)


def cloud_service_base(base_url: str | None = None) -> str:
    """Resolve the opt-in cloud lessons API base (shared feature-gated helper)."""
    from deeptutor.services.cloud_access import cloud_lessons_base

    return cloud_lessons_base(base_url)


def _answer_from_solution_text(solution_text: str) -> str:
    try:
        return str(extract_answer(solution_text) or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def validate_remote_solution(
    question_text: str, card: dict[str, Any] | None
) -> tuple[bool, str]:
    """Local sanity/verification gate before presenting a remote solution."""
    if not isinstance(card, dict):
        return False, "invalid-card"
    if str(card.get("status") or "").strip().lower() != "verified":
        return False, "not-verified"
    question = extract_question_text(question_text)
    digest = canonical_question_hash(question)
    if not digest:
        return False, "empty-question"
    if str(card.get("canonical_hash") or "") != digest:
        return False, "hash-mismatch"
    card_question = extract_question_text(str(card.get("question_text") or ""))
    if card_question and canonical_question_hash(card_question) != digest:
        return False, "question-mismatch"
    answer = str(card.get("answer") or "").strip()
    solution_text = str(card.get("solution_text") or "").strip()
    if not answer or not solution_text:
        return False, "missing-content"
    if not str(card.get("verification_method") or "").strip():
        return False, "missing-verification-method"
    embedded_answer = _answer_from_solution_text(solution_text)
    if embedded_answer and normalize_answer(embedded_answer) != normalize_answer(answer):
        return False, "answer-solution-mismatch"
    # If video_lesson's deterministic math checker is available, use it for a
    # simple equation/answer pair. If it cannot parse the question, it fails open.
    try:
        from deeptutor.agents.video_lesson.content_check import check_card_examples

        issues = check_card_examples(
            {"example_problems": [{"question": question, "answer": answer}]}
        )
        if any(item.get("code") == "card-example-mismatch" for item in issues):
            return False, "math-check-failed"
    except Exception:  # noqa: BLE001 — optional module absent, keep other checks
        pass
    return True, "ok"


def _clean_cloud_card(card: dict[str, Any]) -> dict[str, Any]:
    result = dict(card)
    result.setdefault("steps", [])
    result.setdefault("kp_ids", [])
    result["match"] = "cloud_exact"
    result["similarity"] = 1.0
    result["source"] = "cloud"
    result["status"] = "verified"
    return result


async def lookup_remote_solution(
    question_text: str,
    *,
    base_url: str | None = None,
    timeout_s: float = 1.8,
    client: Any = None,
) -> dict[str, Any] | None:
    """Exact-match query against the cloud verified solution bank."""
    question = extract_question_text(question_text)
    digest = canonical_question_hash(question)
    base = cloud_service_base(base_url)
    if not digest or not base:
        return None
    payload = {"question_text": question, "canonical_hash": digest}
    own_client = False
    try:
        if client is None:
            import httpx

            client = httpx.AsyncClient(timeout=timeout_s)
            own_client = True
        try:
            response = await asyncio.wait_for(
                client.post(f"{base}/v1/solutions/lookup", json=payload),
                timeout=timeout_s + 0.2,
            )
        except Exception as exc:  # noqa: BLE001 — network failure falls back
            logger.info("cloud solution lookup unavailable: %s", str(exc)[:120])
            return None
        if getattr(response, "status_code", 0) != 200:
            return None
        try:
            data = response.json()
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(data, dict) or not data.get("hit"):
            return None
        raw_card = data.get("solution") or data.get("card")
        valid, reason = validate_remote_solution(question, raw_card)
        if not valid:
            logger.warning("cloud solution rejected locally: %s", reason)
            return None
        return _clean_cloud_card(raw_card)
    finally:
        if own_client and client is not None:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001
                pass


async def lookup_remote_template(
    question_text: str,
    *,
    base_url: str | None = None,
    timeout_s: float = 1.8,
    client: Any | None = None,
) -> dict[str, Any] | None:
    """Find a verified same-structure cloud template and recompute locally.

    The cloud answer/steps are never copied: the template supplies metadata
    (knowledge points, subject, verification provenance), while the answer and
    worked steps are recomputed for the new question by local deterministic
    sympy solving plus substitution verification.
    """
    question = extract_question_text(question_text)
    digest = canonical_question_hash(question)
    base = cloud_service_base(base_url)
    if not digest or not base:
        return None
    try:
        from deeptutor.services.solution_templates import (
            build_template_card,
            template_key_for_question,
        )

        key = template_key_for_question(question)
        if not key:
            return None
    except Exception:  # noqa: BLE001
        return None
    payload = {"question_text": question, "template_key": key}
    own_client = False
    try:
        if client is None:
            import httpx

            client = httpx.AsyncClient(timeout=timeout_s)
            own_client = True
        try:
            response = await asyncio.wait_for(
                client.post(f"{base}/v1/solutions/template-lookup", json=payload),
                timeout=timeout_s + 0.2,
            )
        except Exception as exc:  # noqa: BLE001 — fallback to normal solving
            logger.info("cloud template lookup unavailable: %s", str(exc)[:120])
            return None
        if getattr(response, "status_code", 0) != 200:
            return None
        try:
            data = response.json()
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(data, dict) or not data.get("hit"):
            return None
        templates = data.get("templates")
        if not isinstance(templates, list):
            templates = [data.get("template")] if isinstance(data.get("template"), dict) else []
        templates = [item for item in templates if isinstance(item, dict)]
        if not templates:
            return None
        fallback_kp: list[str] = []
        try:
            from deeptutor.services.knowledge_cards.runtime_context import align_card_id

            card_id = align_card_id(question)
            if card_id:
                fallback_kp = [card_id]
        except Exception:  # noqa: BLE001
            fallback_kp = []
        for template in templates:
            card = build_template_card(question, template, fallback_kp_ids=fallback_kp)
            if card is None:
                continue
            valid, reason = validate_remote_solution(question, card)
            if not valid:
                logger.warning("template solution rejected locally: %s", reason)
                continue
            return card
        return None
    finally:
        if own_client and client is not None:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001
                pass


async def lookup_solution_with_cloud(
    child_id: str,
    question_text: str,
    *,
    base_url: str | None = None,
    timeout_s: float = 1.8,
    client: Any | None = None,
    allow_template: bool = True,
) -> dict[str, Any] | None:
    """Local previous solution first, then cloud exact, then safe template."""
    local = await asyncio.to_thread(lookup_solution_card, child_id, question_text)
    card = local
    if card is None:
        card = await lookup_remote_solution(
            question_text,
            base_url=base_url,
            timeout_s=timeout_s,
            client=client,
        )
    if card is None and allow_template:
        template_ok = False
        try:
            from deeptutor.services.solution_templates import template_supports_question

            template_ok = template_supports_question(question_text)
        except Exception:  # noqa: BLE001 — optional template engine, skip
            template_ok = False
        if template_ok:
            card = await lookup_remote_template(
                question_text,
                base_url=base_url,
                timeout_s=timeout_s,
                client=client,
            )
    if card is not None:
        try:
            from deeptutor.services.knowledge_attribution import (
                apply_assigned_attribution,
            )

            card = apply_assigned_attribution(card)
        except Exception:  # noqa: BLE001 — attribution overlay must not block recall
            pass
    return card


def record_solution_view(child_id: str, card: dict[str, Any] | None) -> bool:
    """Log that a solved explanation was opened, as *activity* evidence only.

    Viewing a recalled explanation must never count as independent mastery; the
    K12 evidence layer treats ``activity`` as L1-touch only. Fail-open.
    """
    if not isinstance(card, dict):
        return False
    kp_ids = card.get("kp_ids")
    if isinstance(kp_ids, str):
        kp_ids = [kp_ids]
    if not isinstance(kp_ids, list):
        return False
    node_id = next((str(x).strip() for x in kp_ids if str(x).strip()), "")
    if not node_id:
        return False
    try:
        from deeptutor.services.k12_study import evidence

        evidence.record_evidence(
            {
                "child_id": str(child_id or "default").strip() or "default",
                "node_id": node_id,
                "subject": str(card.get("subject") or ""),
                "title": str(card.get("title") or ""),
                "evidence_type": "activity",
                "result": "completed",
                "hints_level": 0,
                "independence": "unknown",
                "source": "solution_recall",
                "source_id": str(
                    card.get("id") or card.get("cloud_id") or card.get("canonical_hash") or ""
                )[:120],
                "metadata": {
                    "question": str(card.get("question_text") or "")[:200],
                    "match": str(card.get("match") or ""),
                },
            }
        )
        return True
    except Exception as exc:  # noqa: BLE001 — logging is additive; never block recall
        logger.info("solution view activity not recorded: %s", str(exc)[:120])
        return False


__all__ = [
    "cloud_service_base",
    "lookup_remote_solution",
    "lookup_remote_template",
    "lookup_solution_with_cloud",
    "record_solution_view",
    "validate_remote_solution",
]