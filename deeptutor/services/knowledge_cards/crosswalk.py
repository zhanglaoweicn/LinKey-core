"""新旧课程知识点对应（crosswalk）：旧版知识卡 ↔ 新课标细分知识点。

来源：
- 云端同步快照里的 ``knowledge-synced/knowledge/crosswalk.json``（优先）；
- 开发/内置态：扫描 ``knowledge/k12/*/index.json`` 中带 ``old_card`` 的条目
  （例如 ``math_g7/index.json`` 的 88 个新知识点映射回 15 张旧版数学卡）。

只做只读对应查询，不改动任何知识卡/图谱/进度数据；缺失时返回 None。
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from deeptutor.services.knowledge_cards.store import (
    _resolve_knowledge_subdir,
    cards_by_id,
)

logger = logging.getLogger(__name__)

_CACHE: dict[str, Any] = {"key": None, "groups": {}}


def _read_groups_from_snapshot(home: str | os.PathLike | None) -> tuple[Path | None, dict[str, list[str]]]:
    try:
        from deeptutor.services.knowledge_sync import synced_root

        path = synced_root(home) / "crosswalk.json"
    except Exception:  # noqa: BLE001
        path = None
    if path is not None and path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = None
        if isinstance(raw, dict):
            groups: dict[str, list[str]] = {}
            for group in raw.get("groups") or []:
                if not isinstance(group, dict):
                    continue
                old_id = str(group.get("old_id") or "").strip()
                new_ids = group.get("new_ids")
                if not old_id or not isinstance(new_ids, list):
                    continue
                clean = [str(x).strip() for x in new_ids if str(x or "").strip()]
                if clean:
                    groups[old_id] = clean
            return path, groups
    return path, {}


def _read_groups_from_k12(home: str | os.PathLike | None) -> dict[str, list[str]]:
    roots: list[Path] = []
    resolved = _resolve_knowledge_subdir("k12", home)
    if resolved is not None:
        roots.append(resolved)
    # Synced snapshot only carries the flattened k12/index.json; its sub-indexes
    # (which hold old_card mapping) still live in the repository checkout.
    here = Path(__file__).resolve()
    for _ in range(7):
        here = here.parent
        candidate = here / "knowledge" / "k12"
        if candidate.is_dir() and candidate not in roots:
            roots.append(candidate)
            break
    groups: dict[str, list[str]] = {}
    for root in roots:
        for idx in sorted(root.glob("*/index.json")):
            try:
                data = json.loads(idx.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for point in data.get("points") or []:
                if not isinstance(point, dict):
                    continue
                old_id = str(point.get("old_card") or "").strip()
                new_id = str(point.get("id") or "").strip()
                if not old_id or old_id in {"—", "-"} or not new_id:
                    continue
                bucket = groups.setdefault(old_id, [])
                if new_id not in bucket:
                    bucket.append(new_id)
        if groups:
            break
    return groups


def _load_groups(home: str | os.PathLike | None) -> dict[str, list[str]]:
    snapshot_path, groups = _read_groups_from_snapshot(home)
    if not groups:
        groups = _read_groups_from_k12(home)
        key = (str(snapshot_path or ""), "k12", len(groups))
    else:
        try:
            stamp = snapshot_path.stat().st_mtime if snapshot_path else 0.0
        except OSError:
            stamp = 0.0
        key = (str(snapshot_path or ""), stamp)
    if _CACHE["key"] == key:
        return _CACHE["groups"]
    _CACHE.update(key=key, groups=groups)
    return groups


def _card_summary(card_id: str, cards: dict[str, dict[str, Any]], *, fallback_title: str = "") -> dict[str, Any]:
    card = cards.get(card_id) or {}
    return {
        "id": card_id,
        "title": str(card.get("title") or fallback_title or card_id),
        "subject": str(card.get("subject") or ""),
        "grade": str(card.get("grade") or ""),
    }


def crosswalk_for(card_id: str, home: str | os.PathLike | None = None) -> dict[str, Any] | None:
    """Return the old/new curriculum mapping group for *card_id*, if any."""
    cid = str(card_id or "").strip()
    if not cid:
        return None
    groups = _load_groups(home)
    old_id = ""
    new_ids: list[str] = []
    if cid in groups:
        old_id, new_ids = cid, list(groups[cid])
    else:
        for candidate_old, candidates in groups.items():
            if cid in candidates:
                old_id, new_ids = candidate_old, list(candidates)
                break
    if not old_id or not new_ids:
        return None
    cards = cards_by_id(home)
    old_summary = _card_summary(old_id, cards)
    new_points = [_card_summary(nid, cards) for nid in new_ids]
    role = "old" if cid == old_id else "new"
    return {
        "group_id": old_id,
        "role": role,
        "old": old_summary,
        "new_points": new_points,
        "total_points": len(new_points),
    }


def resolve_card_ids(card_id: str, home: str | os.PathLike | None = None) -> list[str]:
    """All ids in the same crosswalk group, including *card_id* itself."""
    cid = str(card_id or "").strip()
    if not cid:
        return []
    groups = _load_groups(home)
    for old_id, new_ids in groups.items():
        members = [old_id, *new_ids]
        if cid in members:
            return members
    return [cid]


__all__ = ["crosswalk_for", "resolve_card_ids"]
