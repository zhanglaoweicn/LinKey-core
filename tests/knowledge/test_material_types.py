"""Material classification and type-aware retrieval ordering."""

from __future__ import annotations

import json
from pathlib import Path

from deeptutor.knowledge import material_types as mt


def test_classify_by_filename() -> None:
    assert mt.classify_material("期中生物试卷.docx")["type"] == "paper"
    assert mt.classify_material("课后作业-第3章.docx")["type"] == "homework"
    assert mt.classify_material("生物讲义-绿色植物.docx")["type"] == "handout"
    assert mt.classify_material("家长会通知.docx")["type"] == "other"


def test_classify_by_content_when_name_is_opaque() -> None:
    body = "\n".join(
        [
            "1. 光合作用的场所是（ ）A. 叶绿体 B. 线粒体",
            "2. 呼吸作用的主要场所是（ ）",
            "答案：1.A 2.B",
            "解析：叶绿体进行光合作用，线粒体进行呼吸作用。",
        ]
    )
    assert mt.classify_material("IMG_2034.docx", body)["type"] == "paper"


def test_classify_query_intent() -> None:
    assert mt.classify_query_intent("第8题为什么选A？") == "problem"
    assert mt.classify_query_intent("家长会什么时候开？") == "logistics"
    assert mt.classify_query_intent("光合作用的场所是什么？") == "concept"


def _write_types(kb_dir: Path) -> None:
    mt.save_material_types(
        kb_dir,
        {
            "version": 1,
            "files": {
                "讲义.docx": {"type": "handout"},
                "试卷.docx": {"type": "paper"},
                "通知.docx": {"type": "other"},
            },
        },
    )


def test_rank_sources_drops_notice_and_prefers_paper(tmp_path: Path) -> None:
    _write_types(tmp_path)
    sources = [
        {"source": "通知.docx"},
        {"source": "讲义.docx"},
        {"source": "试卷.docx"},
    ]
    problem = mt.rank_sources(sources, tmp_path, "第 8 题怎么解？")
    assert [item["source"] for item in problem] == ["试卷.docx", "讲义.docx"]

    logistics = mt.rank_sources(sources, tmp_path, "家长会什么时候开？")
    assert logistics[0]["source"] == "通知.docx"


def test_ensure_material_types_reads_docstore(tmp_path: Path) -> None:
    version = tmp_path / "version-1"
    version.mkdir()
    docstore = {
        "docstore/data": {
            "a": {
                "__data__": {
                    "text": "1. 光合作用的场所是（ ） 2. 呼吸作用 答案：1.A 2.B",
                    "metadata": {"file_name": "IMG_001.docx"},
                }
            },
            "b": {
                "__data__": {
                    "text": "各位家长：本周五召开家长会，请准时参加。",
                    "metadata": {"file_name": "IMG_002.docx"},
                }
            },
        }
    }
    (version / "docstore.json").write_text(
        json.dumps(docstore, ensure_ascii=False), encoding="utf-8"
    )
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "IMG_001.docx").write_bytes(b"x")
    (raw / "IMG_002.docx").write_bytes(b"x")

    data = mt.ensure_material_types(tmp_path, raw)
    assert data["files"]["IMG_001.docx"]["type"] == "paper"
    assert data["files"]["IMG_002.docx"]["type"] == "other"


def test_move_and_remove_materials_keep_keys_in_sync(tmp_path: Path) -> None:
    mt.save_material_types(
        tmp_path,
        {
            "version": 1,
            "files": {
                "a.docx": {"type": "handout"},
                "unit/b.docx": {"type": "paper"},
            },
        },
    )
    mt.move_materials(tmp_path, "a.docx", "单元/a.docx")
    mt.move_materials(tmp_path, "unit", "单元")
    files = mt.load_material_types(tmp_path)["files"]
    assert set(files) == {"单元/a.docx", "单元/b.docx"}

    mt.remove_materials(tmp_path, "单元")
    assert mt.load_material_types(tmp_path)["files"] == {}


def test_classify_subject_and_query_subject() -> None:
    assert mt.classify_subject("生物讲义", "光合作用与呼吸作用") == "biology"
    assert mt.classify_subject("数学讲义", "一元二次方程求根公式") == "math"
    assert mt.classify_query_subject("英语一般现在时的否定句怎么变？") == "english"
    assert mt.classify_query_subject("这道题怎么做？") == ""


def test_rank_sources_filters_by_subject(tmp_path: Path) -> None:
    mt.save_material_types(
        tmp_path,
        {
            "version": 2,
            "files": {
                "生物.docx": {"type": "handout", "subject": "biology"},
                "数学.docx": {"type": "handout", "subject": "math"},
            },
        },
    )
    sources = [{"source": "数学.docx"}, {"source": "生物.docx"}]
    ranked = mt.rank_sources(sources, tmp_path, "光合作用的场所是什么？")
    assert [item["source"] for item in ranked] == ["生物.docx"]

    none = mt.rank_sources(sources, tmp_path, "英语否定句怎么变？")
    assert none == []


def test_rank_sources_prunes_assignment_and_logistics(tmp_path: Path) -> None:
    mt.save_material_types(
        tmp_path,
        {
            "version": 2,
            "files": {
                "作业.docx": {"type": "homework", "subject": "biology"},
                "试卷.docx": {"type": "paper", "subject": "biology"},
                "通知.docx": {"type": "other", "subject": ""},
            },
        },
    )
    sources = [
        {"source": "试卷.docx"},
        {"source": "作业.docx"},
        {"source": "通知.docx"},
    ]
    assignment = mt.rank_sources(sources, tmp_path, "今天作业有哪些？")
    assert [item["source"] for item in assignment] == ["作业.docx"]

    logistics = mt.rank_sources(sources, tmp_path, "家长会什么时候开？")
    assert [item["source"] for item in logistics] == ["通知.docx"]
