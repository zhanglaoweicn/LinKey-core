"""Opt-in short-chunk neighbor expansion for LlamaIndex retrieval.

When a hit is very short, adjacent chunks from the same source (and same page
when page metadata exists) are merged around it up to a bounded character
budget. The hit's own text stays complete in the middle; the copied node keeps
its original metadata so existing citation/page links remain valid.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

SHORT_CHUNK_CHARS = 350
EXPANDED_CHUNK_CHARS = 850


def _inner(node: Any) -> Any:
    return getattr(node, "node", node)


def _node_id(node: Any) -> str:
    return str(getattr(_inner(node), "node_id", "") or "")


def _content(node: Any) -> str:
    inner = _inner(node)
    get_content = getattr(inner, "get_content", None)
    if callable(get_content):
        try:
            return str(get_content())
        except Exception:
            pass
    return str(getattr(inner, "text", "") or "")


def _metadata(node: Any) -> dict[str, Any]:
    meta = getattr(_inner(node), "metadata", None)
    return meta if isinstance(meta, dict) else {}


def _source_key(meta: dict[str, Any]) -> str:
    for field in ("document_key", "source_path", "file_path", "file_name"):
        value = meta.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip().replace("\\", "/")
    return ""


def _page_key(meta: dict[str, Any]) -> tuple[str, Any] | None:
    for field in ("page_index", "page_label", "page", "page_number"):
        value = meta.get(field)
        if value not in (None, ""):
            return field, value
    return None


def _start_offset(node: Any) -> int | None:
    inner = _inner(node)
    for owner in (inner, getattr(node, "node", None)):
        value = getattr(owner, "start_char_idx", None)
        if isinstance(value, int):
            return value
    meta = _metadata(node)
    value = meta.get("start_char_idx")
    return value if isinstance(value, int) else None


def _with_text(node: Any, text: str) -> Any:
    from llama_index.core.schema import NodeWithScore

    inner = _inner(node)
    clone = inner.model_copy(deep=True)
    set_content = getattr(clone, "set_content", None)
    if callable(set_content):
        set_content(text)
    else:  # pragma: no cover - old llama-index fallback
        clone.text = text
    if isinstance(node, NodeWithScore):
        return NodeWithScore(node=clone, score=node.score)
    return clone


def _ordered_group(
    docs: dict[str, Any], *, scope_node_ids: frozenset[str] | None
) -> dict[tuple[str, tuple[str, Any] | None], list[Any]]:
    groups: dict[tuple[str, tuple[str, Any] | None], list[tuple[int, int, Any]]] = defaultdict(list)
    for order, (node_id, node) in enumerate(docs.items()):
        if scope_node_ids is not None and str(node_id) not in scope_node_ids:
            continue
        meta = _metadata(node)
        source = _source_key(meta)
        if not source:
            continue
        start = _start_offset(node)
        groups[(source, _page_key(meta))].append(
            (start if start is not None else order, order, node)
        )
    ordered: dict[tuple[str, tuple[str, Any] | None], list[Any]] = {}
    for key, rows in groups.items():
        rows.sort(key=lambda item: (item[0], item[1]))
        ordered[key] = [row[2] for row in rows]
    return ordered


def expand_short_nodes(
    nodes: list[Any],
    index: Any,
    *,
    scope_node_ids: frozenset[str] | None = None,
    short_chars: int = SHORT_CHUNK_CHARS,
    max_chars: int = EXPANDED_CHUNK_CHARS,
) -> list[Any]:
    """Expand short hits with same-document, same-page neighbor context."""
    if not nodes:
        return nodes
    docs = getattr(getattr(index, "docstore", None), "docs", None)
    if not isinstance(docs, dict) or not docs:
        return nodes
    groups = _ordered_group(docs, scope_node_ids=scope_node_ids)
    if not groups:
        return nodes

    expanded: list[Any] = []
    for hit in nodes:
        content = _content(hit)
        if not content.strip() or len(content) >= short_chars:
            expanded.append(hit)
            continue
        meta = _metadata(hit)
        source = _source_key(meta)
        page = _page_key(meta)
        group = groups.get((source, page)) if source else None
        if not group:
            expanded.append(hit)
            continue
        hit_id = _node_id(hit)
        position = next(
            (pos for pos, node in enumerate(group) if _node_id(node) == hit_id),
            None,
        )
        if position is None:
            expanded.append(hit)
            continue

        remaining = max_chars - len(content)
        if remaining <= 0:
            expanded.append(hit)
            continue
        prefix: list[str] = []
        suffix: list[str] = []
        left = position - 1
        right = position + 1
        # Alternate sides so a short hit gets context from both directions.
        take_left = True
        while remaining > 0 and (left >= 0 or right < len(group)):
            use_left = take_left and left >= 0
            if not use_left and right >= len(group) and left >= 0:
                use_left = True
            if use_left and left >= 0:
                neighbor = _content(group[left])
                left -= 1
            elif right < len(group):
                neighbor = _content(group[right])
                right += 1
            else:
                break
            if not neighbor:
                take_left = not take_left
                continue
            separator = 2
            budget = remaining - separator
            if budget <= 0:
                break
            if use_left:
                piece = neighbor[-budget:] if len(neighbor) > budget else neighbor
                prefix.insert(0, piece)
            else:
                piece = neighbor[:budget] if len(neighbor) > budget else neighbor
                suffix.append(piece)
            remaining -= len(piece) + separator
            take_left = not take_left

        parts = [*prefix, content, *suffix]
        merged = "\n\n".join(parts)
        expanded.append(hit if merged == content else _with_text(hit, merged))
    return expanded


__all__ = ["EXPANDED_CHUNK_CHARS", "SHORT_CHUNK_CHARS", "expand_short_nodes"]
