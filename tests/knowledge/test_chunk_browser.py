"""Read-only chunk projection for the local KB file browser."""

from __future__ import annotations

import json
from pathlib import Path

from deeptutor.knowledge.chunk_browser import normalize_source_path, read_docstore_chunks


def _write_docstore(storage: Path, nodes: dict) -> None:
    storage.mkdir(parents=True, exist_ok=True)
    (storage / "docstore.json").write_text(
        json.dumps({"docstore/data": nodes}, ensure_ascii=False),
        encoding="utf-8",
    )


def _node(text: str, metadata: dict, **extra) -> dict:
    return {
        "__data__": {
            "text": text,
            "metadata": metadata,
            "embedding": [1.0, 2.0, 3.0],
            "relationships": {"secret": "internal"},
            **extra,
        }
    }


def test_projects_filtered_metadata_without_vectors_or_absolute_paths(tmp_path: Path) -> None:
    storage = tmp_path / "kb" / "version-1"
    raw = tmp_path / "kb" / "raw"
    _write_docstore(
        storage,
        {
            "a": _node(
                "光合作用发生在叶绿体。",
                {
                    "file_name": "notes.md",
                    "file_path": str(raw / "notes.md"),
                    "page": "2",
                    "source_locator": "page:2",
                    "heading": "细胞",
                    "private": "do not expose",
                },
                start_char_idx=0,
                end_char_idx=12,
            ),
            "b": _node(
                "呼吸作用发生在线粒体。",
                {"document_key": "notes.md"},
            ),
            "c": _node(
                "另一份资料。",
                {"document_key": "other.md"},
            ),
        },
    )

    result = read_docstore_chunks(
        storage,
        source_path="notes.md",
        offset=0,
        limit=20,
        raw_dir=raw,
    )

    assert result["available"] is True
    assert result["total"] == 2
    assert result["index_version"] == "version-1"
    first = result["chunks"][0]
    assert first["content"] == "光合作用发生在叶绿体。"
    assert first["char_count"] == len("光合作用发生在叶绿体。")
    assert first["page"] == 2
    assert first["metadata"] == {
        "file_name": "notes.md",
        "page": "2",
        "source_locator": "page:2",
        "heading": "细胞",
        "start_char_idx": 0,
        "end_char_idx": 12,
    }
    assert "embedding" not in json.dumps(result)
    assert "relationships" not in json.dumps(result)
    assert "private" not in json.dumps(result)
    assert str(raw) not in json.dumps(result)


def test_search_and_pagination_apply_to_the_filtered_chunks(tmp_path: Path) -> None:
    storage = tmp_path / "kb" / "version-1"
    raw = tmp_path / "kb" / "raw"
    _write_docstore(
        storage,
        {
            "a": _node("First Algebra lesson", {"document_key": "nested/book.txt"}),
            "b": _node("Second algebra exercise", {"document_key": "nested/book.txt"}),
            "c": _node("Third geometry lesson", {"document_key": "nested/book.txt"}),
        },
    )

    page = read_docstore_chunks(
        storage,
        source_path="nested/book.txt",
        query="ALGEBRA",
        offset=1,
        limit=1,
        raw_dir=raw,
    )
    assert page["total"] == 2
    assert page["offset"] == 1
    assert page["limit"] == 1
    assert [chunk["content"] for chunk in page["chunks"]] == ["Second algebra exercise"]


def test_absent_or_malformed_docstore_is_reported_without_raising(tmp_path: Path) -> None:
    missing = read_docstore_chunks(tmp_path / "nope", source_path="a.pdf")
    assert missing["available"] is False
    assert missing["reason"] == "unreadable_index"
    assert missing["chunks"] == []

    storage = tmp_path / "bad"
    storage.mkdir()
    (storage / "docstore.json").write_text("not json", encoding="utf-8")
    malformed = read_docstore_chunks(storage, source_path="a.pdf")
    assert malformed["available"] is False
    assert malformed["reason"] == "unreadable_index"


def test_normalize_source_path_handles_windows_and_relative_forms() -> None:
    assert normalize_source_path(" .\\Papers\\2024\\paper.pdf ") == "Papers/2024/paper.pdf"
    assert normalize_source_path("/a/b/") == "a/b"
