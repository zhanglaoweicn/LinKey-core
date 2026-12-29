"""Local read-only store for the compact curriculum taxonomy index.

The dataset is distilled to metadata only (no question prompts/answers), so
runtime prompt injection can never leak a bank answer. Path resolution mirrors
``knowledge_cards.store``: env override > repo ``knowledge/taxonomy`` >
``<cwd>/knowledge/taxonomy`` > ``DEEPTUTOR_HOME/knowledge/taxonomy``.
Failure is fail-open: missing/corrupt data returns an empty store and never
blocks lesson or animation generation.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir

logger = logging.getLogger(__name__)

_ENV_VAR = "LINKEY_TAXONOMY_PATH"
_CACHE: dict[str, Any] = {
    "root": None,
    "stamp": None,
    "data": None,
}


def taxonomy_root(home: str | os.PathLike | None = None) -> Path | None:
    """Resolve ``knowledge/taxonomy`` (env file/dir override supported)."""
    env = os.environ.get(_ENV_VAR, "").strip()
    if env:
        p = Path(env)
        if p.is_file():
            return p.parent
        if p.is_dir():
            return p
        return None
    return _resolve_knowledge_subdir("taxonomy", home)


def _taxonomy_file(home: str | os.PathLike | None = None) -> Path | None:
    root = taxonomy_root(home)
    if root is None:
        return None
    path = root / "topics.json"
    return path if path.is_file() else None


def _load(home: str | os.PathLike | None = None) -> dict[str, Any]:
    path = _taxonomy_file(home)
    if path is None:
        _CACHE.update(root=None, stamp=None, data=None)
        return {"topics": [], "by_id": {}, "followups": {}}
    stamp = int(path.stat().st_mtime)
    if _CACHE["data"] is not None and _CACHE["path"] == path and _CACHE["stamp"] == stamp:
        return _CACHE["data"]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — corrupt data must not block generation
        logger.warning("curriculum taxonomy 损坏，按空库处理: %s", path)
        data: dict[str, Any] = {"topics": [], "by_id": {}, "followups": {}}
    else:
        items = raw.get("topics") if isinstance(raw, dict) else []
        topics = [t for t in (items or []) if isinstance(t, dict) and t.get("id")]
        by_id = {str(t["id"]): t for t in topics}
        followups: dict[str, list[dict[str, str]]] = {}
        for topic in topics:
            tid = str(topic["id"])
            for pre in topic.get("prerequisites") or []:
                if not isinstance(pre, dict):
                    continue
                pid = str(pre.get("id") or "")
                if not pid or pid not in by_id:
                    continue
                followups.setdefault(pid, []).append(
                    {
                        "id": tid,
                        "name": str(topic.get("name") or ""),
                        "strength": str(pre.get("strength") or "hard"),
                        "reason": str(pre.get("reason") or ""),
                    }
                )
        data = {"topics": topics, "by_id": by_id, "followups": followups}
    _CACHE.update(root=path.parent, path=path, stamp=stamp, data=data)
    return data


def list_topics(home: str | os.PathLike | None = None) -> list[dict[str, Any]]:
    return list(_load(home).get("topics") or [])


def get_topic(topic_id: str, home: str | os.PathLike | None = None) -> dict[str, Any] | None:
    return _load(home).get("by_id", {}).get(str(topic_id or ""))


def followups_for(topic_id: str, home: str | os.PathLike | None = None) -> list[dict[str, str]]:
    return list(_load(home).get("followups", {}).get(str(topic_id or ""), []))


__all__ = ["taxonomy_root", "list_topics", "get_topic", "followups_for"]
