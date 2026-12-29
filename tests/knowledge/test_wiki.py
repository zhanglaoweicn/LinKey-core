"""Auto-wiki summary pages: knowledge-point linking and failure fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from deeptutor.knowledge import wiki


def _point(point_id: str, name: str, stage: str = "junior", **extra: Any) -> dict[str, Any]:
    return {"id": point_id, "name": name, "stage": stage, **extra}


def test_normalize_points_accepts_index_title_field() -> None:
    points = wiki._normalize_points(
        [
            {"id": "biology-016", "title": "光合作用", "subject": "biology"},
            {"id": "biology-017", "name": " 呼吸作用 ", "subject": "biology"},
            {"id": "", "title": "没有 id"},
            {"id": "x", "title": "   "},
        ]
    )
    assert [(p["id"], p["name"]) for p in points] == [
        ("biology-016", "光合作用"),
        ("biology-017", "呼吸作用"),
    ]


def test_related_candidates_matches_names_and_bigrams() -> None:
    points = [
        _point("biology-016", "光合作用"),
        _point("biology-017", "呼吸作用"),
        _point("math-001", "正数和负数"),
    ]
    picked = wiki._related_candidates("绿色植物通过光合作用制造有机物。", points)
    names = [p["name"] for p in picked]
    assert "光合作用" in names
    assert "呼吸作用" not in names


def test_fallback_page_keeps_sentences_and_citations() -> None:
    chunks = ["第一句。第二句。第三句。第四句。第五句。"]
    page = wiki._fallback_page(
        "资料.docx", chunks, [_point("biology-016", "光合作用")]
    )
    assert page["title"] == "资料.docx"
    assert page["chunks"][0]["index"] == 1
    assert all(section["citations"] == [1] for section in page["sections"])
    assert page["related_knowledge"][0]["id"] == "biology-016"


@pytest.mark.asyncio
async def test_generate_page_falls_back_on_invalid_json(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("光合作用在叶绿体中进行。呼吸作用在线粒体中进行。", encoding="utf-8")

    async def fake_complete(*args: Any, **kwargs: Any) -> str:
        return "这不是 JSON"

    monkeypatch.setattr(wiki, "llm_complete", fake_complete)
    monkeypatch.setattr(
        wiki, "_load_points", lambda: [_point("biology-016", "光合作用")]
    )
    page = await wiki.generate_page(source, title=source.name, stage="junior")

    assert page["stage"] == "junior"
    assert page["sections"], "fallback should still produce a readable page"
    assert page["related_knowledge"]


@pytest.mark.asyncio
async def test_generate_page_filters_related_points_by_stage(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("光合作用。", encoding="utf-8")
    points = [
        _point("biology-016", "光合作用", "junior"),
        _point("biology-s016", "光合作用与能量转化", "senior"),
    ]
    monkeypatch.setattr(wiki, "_load_points", lambda: points)

    async def fake_complete(*args: Any, **kwargs: Any) -> str:
        return (
            '{"title":"摘要","summary":"概括","sections":[{"heading":"一",'
            '"body":"光合作用","citations":[1]}],"key_points":[],'
            '"related_knowledge":["光合作用","光合作用与能量转化"]}'
        )

    monkeypatch.setattr(wiki, "llm_complete", fake_complete)
    page = await wiki.generate_page(source, title=source.name, stage="junior")

    ids = [item["id"] for item in page["related_knowledge"]]
    assert ids == ["biology-016"]


def test_prepare_version_archives_previous_without_nesting() -> None:
    old = {
        "title": "旧版",
        "generated_at": "2026-12-13T10:00:00+00:00",
        "version": 2,
        "history": [{"title": "更早", "version": 1, "generated_at": "t1"}],
    }
    page = wiki.prepare_version(
        {"title": "新版", "generated_at": "2026-12-13T11:00:00+00:00"}, old
    )
    assert page["version"] == 3
    assert [item["title"] for item in page["history"]] == ["更早", "旧版"]
    assert "history" not in page["history"][-1]


def test_prepare_version_caps_history() -> None:
    old = {
        "title": "v0",
        "generated_at": "t0",
        "version": 6,
        "history": [
            {"title": f"v{index}", "version": index, "generated_at": f"t{index}"}
            for index in range(1, 6)
        ],
    }
    page = wiki.prepare_version({"title": "new", "generated_at": "t9"}, old)
    assert page["version"] == 7
    assert len(page["history"]) == wiki.MAX_HISTORY
    assert page["history"][-1]["title"] == "v0"


def test_prepare_version_skips_duplicate_restore_archive() -> None:
    old = {
        "title": "旧版",
        "generated_at": "t1",
        "version": 2,
        "history": [{"title": "旧版", "generated_at": "t1", "version": 1}],
    }
    page = wiki.prepare_version({"title": "新版", "generated_at": "t2"}, old)
    assert len(page["history"]) == 1


def test_move_page_remaps_file_and_folder_keys(tmp_path: Path) -> None:
    wiki.save_pages(
        tmp_path,
        {
            "version": 1,
            "pages": {
                "a.docx": {"title": "A"},
                "unit/b.docx": {"title": "B"},
                "other/c.docx": {"title": "C"},
            },
        },
    )
    wiki.move_page(tmp_path, "a.docx", "单元/a.docx")
    wiki.move_page(tmp_path, "unit", "单元")
    pages = wiki.load_pages(tmp_path)["pages"]
    assert set(pages) == {"单元/a.docx", "单元/b.docx", "other/c.docx"}


def test_remove_page_drops_file_and_folder_summaries(tmp_path: Path) -> None:
    wiki.save_pages(
        tmp_path,
        {
            "version": 1,
            "pages": {
                "unit/b.docx": {"title": "B"},
                "other/c.docx": {"title": "C"},
            },
        },
    )
    wiki.remove_page(tmp_path, "unit")
    pages = wiki.load_pages(tmp_path)["pages"]
    assert set(pages) == {"other/c.docx"}


def test_page_is_stale_detects_changed_source_snapshot(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("第一版内容", encoding="utf-8")
    page = {
        "title": "note.txt",
        "generated_at": "2026-12-15T00:00:00+00:00",
        **wiki.page_source_snapshot(source),
    }
    assert wiki.page_is_stale(page, source) is False

    source.write_text("第二版内容更长", encoding="utf-8")
    assert wiki.page_is_stale(page, source) is True


def test_old_page_without_snapshot_compares_generated_at_with_mtime(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("内容", encoding="utf-8")
    stat = source.stat()
    old_page = {"generated_at": "2020-01-01T00:00:00+00:00"}
    assert wiki.page_is_stale(old_page, source) is True
    newer_page = {
        "generated_at": __import__("datetime").datetime.fromtimestamp(
            stat.st_mtime + 5, __import__("datetime").timezone.utc
        ).isoformat()
    }
    assert wiki.page_is_stale(newer_page, source) is False


def test_list_wiki_marks_summary_stale_after_file_changes(tmp_path: Path) -> None:
    kb_dir = tmp_path / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    source = raw_dir / "note.txt"
    source.write_text("原始内容", encoding="utf-8")
    snapshot = wiki.page_source_snapshot(source)
    wiki.save_pages(
        kb_dir,
        {
            "version": 1,
            "pages": {
                "note.txt": {
                    "title": "note.txt",
                    "generated_at": "2026-12-15T00:00:00+00:00",
                    "version": 1,
                    "history": [],
                    **snapshot,
                }
            },
        },
    )
    listed = wiki.list_wiki(kb_dir, raw_dir)
    assert listed["files"][0]["stale"] is False

    source.write_text("更新后的内容", encoding="utf-8")
    listed_again = wiki.list_wiki(kb_dir, raw_dir)
    assert listed_again["files"][0]["stale"] is True


@pytest.mark.asyncio
async def test_generate_page_records_source_snapshot(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("光合作用在叶绿体中进行。", encoding="utf-8")
    monkeypatch.setattr(wiki, "_load_points", lambda: [])

    async def fake_complete(*args: Any, **kwargs: Any) -> str:
        return (
            '{"title":"摘要","summary":"概括","sections":[{"heading":"一",'
            '"body":"光合作用","citations":[1]}],"key_points":[],'
            '"related_knowledge":[]}'
        )

    monkeypatch.setattr(wiki, "llm_complete", fake_complete)
    page = await wiki.generate_page(source, title=source.name)
    stat = source.stat()
    assert page["source_mtime_ns"] == stat.st_mtime_ns
    assert page["source_size"] == stat.st_size
    assert wiki.page_is_stale(page, source) is False
