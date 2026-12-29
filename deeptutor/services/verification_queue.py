"""Parent/teacher confirmation queue for unverified answer checks (2026-11-25).

Automatic cross-checking is probabilistic. When every independent model says
"cannot confirm", the child must not be asked to judge the answer. This queue
keeps those cases for an adult:

- child submits a verification request from the verification card;
- parent view lists pending requests;
- parent resolves with correct / incorrect / unsure plus an optional comment.

Storage: ``<runtime home>/data/user/verification_requests.json``.
This is local-only, like profiles and parent PIN; it never leaves the machine.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_MAX_ITEMS = 200
_MAX_QUESTION = 4000
_MAX_SOLUTION = 8000
_VERDICTS = {"correct", "incorrect", "unsure"}


def _path() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    p = get_runtime_home() / "data" / "user" / "verification_requests.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "items": []}


def _save(data: dict[str, Any]) -> None:
    path = _path()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _decorate(item: dict[str, Any]) -> dict[str, Any]:
    """Stable public shape; never expose more than the queue needs."""
    return {
        "id": str(item.get("id") or ""),
        "child_id": str(item.get("child_id") or "default"),
        "question_text": str(item.get("question_text") or ""),
        "solution_text": str(item.get("solution_text") or ""),
        "reference_answer": str(item.get("reference_answer") or ""),
        "confidence": str(item.get("confidence") or "low"),
        "reason": str(item.get("reason") or ""),
        "models": [str(m) for m in (item.get("models") or []) if str(m).strip()],
        "status": str(item.get("status") or "pending"),
        "created_at": float(item.get("created_at") or 0),
        "resolved_at": float(item.get("resolved_at") or 0),
        "parent_comment": str(item.get("parent_comment") or ""),
    }


def _dedupe_key(child_id: str, question: str, solution: str) -> str:
    raw = f"{child_id}|{question.strip()}|{solution.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def submit(
    *,
    child_id: str,
    question_text: str,
    solution_text: str,
    reference_answer: str = "",
    confidence: str = "low",
    reason: str = "",
    models: list[str] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    question = str(question_text or "").strip()[:_MAX_QUESTION]
    solution = str(solution_text or "").strip()[:_MAX_SOLUTION]
    if not question or not solution:
        return None, "题干和解法不能为空"
    child = str(child_id or "default").strip() or "default"
    key = _dedupe_key(child, question, solution)
    with _LOCK:
        data = _load()
        items = data.get("items") or []
        for item in items:
            if (
                isinstance(item, dict)
                and item.get("dedupe_key") == key
                and item.get("status") == "pending"
            ):
                return _decorate(item), ""
        item = {
            "id": uuid.uuid4().hex[:12],
            "dedupe_key": key,
            "child_id": child,
            "question_text": question,
            "solution_text": solution,
            "reference_answer": str(reference_answer or "")[:200],
            "confidence": str(confidence or "low")[:20],
            "reason": str(reason or "")[:500],
            "models": [str(m)[:80] for m in (models or []) if str(m).strip()][:6],
            "status": "pending",
            "created_at": time.time(),
            "resolved_at": 0,
            "parent_comment": "",
        }
        items.append(item)
        # 保留待确认 + 最近已处理；旧数据最多 200 条。
        if len(items) > _MAX_ITEMS:
            pending = [i for i in items if isinstance(i, dict) and i.get("status") == "pending"]
            resolved = [i for i in items if isinstance(i, dict) and i.get("status") != "pending"]
            resolved.sort(key=lambda i: float(i.get("created_at") or 0), reverse=True)
            items = (pending + resolved)[: _MAX_ITEMS]
        data["items"] = items
        _save(data)
        return _decorate(item), ""


def list_requests(
    *,
    child_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    with _LOCK:
        items = [i for i in (_load().get("items") or []) if isinstance(i, dict)]
    if child_id:
        items = [i for i in items if str(i.get("child_id") or "default") == str(child_id)]
    if status:
        items = [i for i in items if str(i.get("status") or "pending") == status]
    items.sort(key=lambda i: float(i.get("created_at") or 0), reverse=True)
    return [_decorate(i) for i in items]


def pending_count(*, child_id: str | None = None) -> int:
    return len(list_requests(child_id=child_id, status="pending"))


def get(request_id: str, *, child_id: str | None = None) -> dict[str, Any] | None:
    with _LOCK:
        items = [i for i in (_load().get("items") or []) if isinstance(i, dict)]
    for item in items:
        if str(item.get("id")) != str(request_id):
            continue
        if child_id and str(item.get("child_id") or "default") != str(child_id):
            return None
        return _decorate(item)
    return None


def resolve(
    request_id: str,
    *,
    verdict: str,
    comment: str = "",
    child_id: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    clean = str(verdict or "").strip().lower()
    if clean not in _VERDICTS:
        return None, "verdict 只接受 correct / incorrect / unsure"
    with _LOCK:
        data = _load()
        items = data.get("items") or []
        for item in items:
            if not isinstance(item, dict) or str(item.get("id")) != str(request_id):
                continue
            if child_id and str(item.get("child_id") or "default") != str(child_id):
                return None, "这条确认不属于当前学习档案"
            item["status"] = clean
            item["resolved_at"] = time.time()
            item["parent_comment"] = str(comment or "")[:300]
            data["items"] = items
            _save(data)
            return _decorate(item), ""
    return None, "确认请求不存在"


__all__ = ["get", "list_requests", "pending_count", "resolve", "submit"]
