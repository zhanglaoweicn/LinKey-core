"""Read-only inspection of chunks stored in a local KB index.

This is intentionally a projection only: it never mutates the index, invokes
embeddings, or exposes stored vectors. The file browser uses it so a learner
or teacher can see how a document was split and what context retrieval will
actually receive.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Only descriptive metadata needed by the viewer is projected. Internal paths
# and index implementation fields (embeddings, relationships, ...) stay private.
_PUBLIC_METADATA_KEYS = (
    "document_key",
    "file_name",
    "page",
    "page_label",
    "page_number",
    "source_locator",
    "bbox",
    "source_hash",
    "source_document_id",
    "content_type",
    "visual_asset_id",
    "caption",
    "section",
    "title",
    "heading",
    "chunk_index",
    "chunk_type",
    "material_type",
    "material_subject",
)


def normalize_source_path(value: str | None) -> str:
    """Normalize a KB-relative path to the POSIX form used by listing APIs."""
    text = str(value or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.strip("/")


def _node_source_key(metadata: dict[str, Any], raw_dir: Path | None) -> str:
    """Best-effort KB-relative source path for one LlamaIndex node."""
    for field in ("document_key", "source_path"):
        value = metadata.get(field)
        if isinstance(value, str) and value.strip():
            return normalize_source_path(value)
    file_path = metadata.get("file_path")
    if isinstance(file_path, str) and file_path.strip():
        candidate = Path(file_path)
        if raw_dir is not None:
            try:
                raw_root = raw_dir.resolve()
                resolved = candidate.resolve() if candidate.is_absolute() else (raw_root / candidate).resolve()
                return normalize_source_path(resolved.relative_to(raw_root).as_posix())
            except (OSError, ValueError):
                pass
        return normalize_source_path(candidate.name)
    file_name = metadata.get("file_name")
    return normalize_source_path(file_name) if isinstance(file_name, str) else ""


def _node_text(payload: dict[str, Any]) -> str:
    for key in ("text", "text_resource", "content"):
        value = payload.get(key)
        if isinstance(value, str):
            return value
    return ""


def _public_metadata(metadata: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    public: dict[str, Any] = {}
    for key in _PUBLIC_METADATA_KEYS:
        if key in metadata and metadata[key] is not None:
            public[key] = metadata[key]
    for key in ("start_char_idx", "end_char_idx"):
        if isinstance(payload.get(key), int):
            public[key] = payload[key]
    return public


def read_docstore_chunks(
    storage_dir: Path,
    *,
    source_path: str = "",
    query: str = "",
    offset: int = 0,
    limit: int = 20,
    raw_dir: Path | None = None,
) -> dict[str, Any]:
    """Project chunks from one persisted LlamaIndex ``docstore.json``.

    ``source_path`` filters to one document relative to the KB's ``raw/`` tree.
    ``query`` is a case-insensitive substring filter over chunk content. The
    result is JSON-serializable and includes pagination counts.
    """
    docstore_path = Path(storage_dir) / "docstore.json"
    try:
        data = json.loads(docstore_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "available": False,
            "reason": "unreadable_index",
            "detail": f"Could not read the active index ({type(exc).__name__}).",
            "chunks": [],
            "total": 0,
            "offset": max(0, int(offset)),
            "limit": max(1, int(limit)),
        }
    if not isinstance(data, dict):
        data = {}
    raw_nodes = data.get("docstore/data")
    if not isinstance(raw_nodes, dict):
        raw_nodes = data.get("data") if isinstance(data.get("data"), dict) else {}

    source_root = raw_dir if raw_dir is not None else Path(storage_dir).parent / "raw"
    wanted = normalize_source_path(source_path)
    needle = str(query or "").strip().casefold()

    rows: list[dict[str, Any]] = []
    for node_id, node in raw_nodes.items():
        if not isinstance(node, dict):
            continue
        payload = node.get("__data__")
        if not isinstance(payload, dict):
            payload = node
        metadata = payload.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        text = _node_text(payload)
        if not text.strip():
            continue
        key = _node_source_key(metadata, source_root)
        if wanted and key != wanted:
            continue
        if needle and needle not in text.casefold():
            continue
        page = metadata.get("page")
        if page in (None, ""):
            page = metadata.get("page_number", metadata.get("page_label"))
        if isinstance(page, str) and page.isdigit():
            page = int(page)
        rows.append(
            {
                "id": str(node_id),
                "sequence": len(rows) + 1,
                "content": text,
                "char_count": len(text),
                "source_path": key,
                "page": page if isinstance(page, (int, str)) and page != "" else None,
                "metadata": _public_metadata(metadata, payload),
            }
        )

    total = len(rows)
    start = max(0, int(offset))
    page_size = max(1, min(100, int(limit)))
    return {
        "available": True,
        "index_version": Path(storage_dir).name,
        "source_path": wanted,
        "total": total,
        "offset": start,
        "limit": page_size,
        "chunks": rows[start : start + page_size],
    }


__all__ = ["normalize_source_path", "read_docstore_chunks"]
