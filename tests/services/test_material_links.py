import asyncio
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from deeptutor.services import material_links as ml, student_kb, solution_cards, profiles
from deeptutor.services.knowledge_cards import store
from deeptutor.services.k12_study import evidence
from deeptutor.services.mistakes.models import Mistake
from deeptutor.services.mistakes.store import MistakeStore
from deeptutor.api.routers import homework


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setattr(profiles, "_path", lambda: tmp_path / "profiles.json")
    monkeypatch.setattr(profiles, "_default_band", lambda: "junior")
    owner = profiles.resolve(None)
    folder = tmp_path / "kb" / profiles.kb_name_for(owner)
    raw, version = folder / "raw", folder / "version-1"
    raw.mkdir(parents=True)
    version.mkdir()
    (folder / "metadata.json").write_text('{"last_indexed_count": 1}')
    (version / "meta.json").write_text('{"state":"published"}')
    (version / "index_store.json").write_text("{}")
    nodes = {}
    def add(name, body, page=0):
        path = raw / name
        path.write_bytes(body.encode())
        digest = hashlib.sha256(body.encode()).hexdigest()
        nodes[name] = {"__data__":{"text":body,"metadata":{
            "document_key":name,"file_name":name,"source_digest":digest,
            "page_index":page,"page":page+1}}}
        (version / "docstore.json").write_text(json.dumps({"docstore/data":nodes}))
        return path
    paths = SimpleNamespace(user_data_dir=tmp_path/"user", get_knowledge_bases_root=lambda:folder.parent)
    monkeypatch.setattr("deeptutor.services.path_service.get_path_service", lambda:paths)
    monkeypatch.setattr(store, "list_cards", lambda: [
        dict(id="a", title="绝对值", subject="math", grade="七年级上"),
        dict(id="b", title="三角形", subject="math", grade="七年级下"),
        dict(id="c", title="绝对值函数", subject="math", grade="必修第一册"),
        dict(id="d", title="电路", subject="physics", grade="八年级上")])
    monkeypatch.setattr("deeptutor.services.knowledge_cards.match.match_question", lambda *a, **k: [])
    return owner, folder, add, paths


@pytest.mark.parametrize("title,kind,expected", [
    ("人教版七年级上册数学教材","textbook","junior"),
    ("高二物理讲义","handout","senior_high"),
    ("三年级期中试卷","paper","primary_low"),
    ("小学五年级数学作业","homework","primary_high")])
def test_metadata(title, kind, expected):
    info = ml.describe(title)
    assert info["kind"] == kind and info["grade_band"] == expected


def test_origin_and_knowledge_map(library):
    child, folder, add, paths = library
    add("人教版七年级上册数学教材.md", "第一章 有理数\n绝对值的定义和应用", 2)
    result = ml.report(child)
    assert result["info"]["edition"] == "renjiao"
    assert result["units"][0]["page"] == 3
    assert result["units"][0]["label"].startswith("第一章")
    assert result["points"][0]["id"] == "a"
    assert result["points"][0]["level"] is None
    assert evidence.list_mastery(child)["nodes"] == []
    assert not MistakeStore().list(child_id=child)
    ml.report(child)
    with sqlite3.connect(paths.user_data_dir/"material_links.sqlite3") as db:
        assert db.execute("select count(*) from material_kp").fetchone()[0] == 1


def test_link_history_active_mistake_and_mastery(library, monkeypatch):
    child, _, add, _ = library
    add("七年级数学讲义.md", "怎样理解绝对值")
    solution_cards.save_solution_card(child_id=child, question_text="求负数的绝对值", solution_text="讲解内容", kp_ids=["a"])
    solution_cards.save_solution_card(child_id="other", question_text="private", solution_text="private", kp_ids=["a"])
    mistakes = [Mistake(child_id=c, card_id="a", question_text=c) for c in [child, "other"]]
    monkeypatch.setattr(MistakeStore, "list", lambda self, **kwargs:mistakes)
    evidence.record_evidence(dict(child_id=child,node_id="a",subject="math",title="绝对值",evidence_type="activity",result="completed"))
    before = evidence.list_mastery(child)
    point = ml.report(child)["points"][0]
    assert point["level"] == before["nodes"][0]["mastery_level"]
    assert len(point["explanations"]) == 1
    assert point["explanations"][0]["solution"] == "讲解内容"
    assert [m["text"] for m in point["mistakes"]] == [child]
    assert before == evidence.list_mastery(child)


def test_replace_delete_and_cross_links(library):
    child, _, add, paths = library
    a = add("七年级数学教材.md", "绝对值")
    first = ml.report(child)["selected"]
    b = add("七年级数学讲义.md", "绝对值")
    second = ml._hash("file/"+b.name)
    assert ml.report(child, second)["points"][0]["related"][0]["id"] == first
    a.write_text("changed")
    assert "related" not in ml.report(child, second)["points"][0]
    assert not ml.report(child, first)["units"]
    add(a.name, "三角形")
    assert ml.report(child, first)["points"][0]["id"] == "b"
    a.unlink()
    with pytest.raises(LookupError):
        ml.report(child,first)
    ml.report(child)
    with sqlite3.connect(paths.user_data_dir/"material_links.sqlite3") as db:
        assert db.execute("select count(*) from material_kp where source=?", (first,)).fetchone()[0] == 0


def test_archive_and_ownership(library):
    child, _, add, _ = library
    other, _ = profiles.create("Other","junior")
    session = dict(id="abcd12345678", name="七年级数学月考", created_at=time.time(), child_id=child,
                   reads=[dict(n=2, subject="math", problems=[dict(text="1. 计算结果", kp_tags=[dict(kp_id="a")])])])
    (homework._session_dir()/"abcd12345678.json").write_text(json.dumps(session))
    result = asyncio.run(homework.material_links(child))
    assert result["sources"][0]["archive"] and result["units"][0]["page"] == 2
    assert result["units"][0]["ids"] == ["a"]
    assert not ml.report(other["id"])["sources"]
    for bad in [other["id"],"unknown"]:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(homework.material_links(bad, result["selected"]))
        assert exc.value.status_code == 404


def test_grade_subject_edition_filter_and_override(library):
    child, folder, add, _ = library
    docs = ["七年级数学人教版教材","高三数学人教版教材","七年级数学苏教版讲义","七年级物理人教版试卷"]
    for d in docs:
        add(d,"test")
    ml.material_types.ensure_material_types(folder)
    rows = [dict(document_key=d) for d in docs]
    profile = dict(grade_band="junior",textbook_edition="renjiao")
    assert ml.select_sources(folder, rows, "数学", profile, "math") == rows[:1]
    assert ml.select_sources(folder, rows, "苏教版", profile, "math") == rows[2:3]
    assert ml.select_sources(folder, rows, "高三", profile, "math") == rows[1:2]


def test_filters_remove_combined_answer(library):
    _, folder, add, _ = library
    rows = []
    for name in ["数学七年级教材","数学高二教材"]:
        path = add(name,name)
        rows.append(dict(document_key=name,content=name,source_digest=hashlib.sha256(path.read_bytes()).hexdigest()))
    token = student_kb.teaching.set(({"grade_band":"junior"}, "math"))
    try:
        reply = student_kb.clean(folder, dict(answer="private",sources=rows), "问题")
        assert reply["sources"] == rows[:1] and reply["answer"] == "数学七年级教材"
    finally:
        student_kb.teaching.reset(token)


def test_recover_only_attested_question_numbers():
    text = "13．绝对值的计算14．若a为正数\n15．三角形"
    assert ml._repair_numbers(text,set()) == text
    fixed = ml._repair_numbers(text,{"14"})
    assert [u[1] for u in ml._units([(2,fixed)],"paper")] == ["第13题","第14题","第15题"]


def test_unknown_does_not_create_mastery(library):
    child, _, add, _ = library
    add("数学讲义.md","未覆盖的知识内容")
    result = ml.report(child)
    assert result["units"][0]["method"] == "待确认"
    assert not result["points"]


def test_cache_separates_teaching_preferences(library):
    from deeptutor.agents.video_lesson.kb_context import kb_fingerprint
    _, folder, _, _ = library
    def fingerprint(band, edition):
        token = student_kb.teaching.set(({"grade_band":band, "textbook_edition":edition}, "math"))
        try:
            return kb_fingerprint([folder.name])
        finally:
            student_kb.teaching.reset(token)
    first = fingerprint("junior", "renjiao")
    assert first != fingerprint("junior", "sujiao")
    assert first != fingerprint("senior_high", "renjiao")


def test_manual_overrides_auto_and_subject_filter(library, monkeypatch):
    child, _, add, _ = library
    add("七年级数学讲义.md","三角形和绝对值")
    monkeypatch.setattr("deeptutor.services.knowledge_attribution.assigned_map",
                        lambda:{ml._question_hash("三角形和绝对值"):["b","d"]})
    unit = ml.report(child)["units"][0]
    assert unit["ids"] == ["b"] and unit["method"] == "人工归因"


def test_overlapping_and_whole_pdf_nodes(library):
    _, folder, add, _ = library
    path = add("数学.pdf","first middle second")
    store_path = folder/"version-1/docstore.json"
    data = json.loads(store_path.read_text())["docstore/data"]
    meta = data[path.name]["__data__"]["metadata"]
    data["extra"] = {"__data__":{"text":"middle second third","metadata":meta}}
    data["full"] = {"__data__":{"text":"first middle second third","metadata":dict(meta,page_index=None)}}
    store_path.write_text(json.dumps({"docstore/data":data}))
    assert ml._index_pages(folder,path.name) == [(1,"first middle second third")]


def test_route_index_matches_router():
    index = json.loads((Path(homework.__file__).parents[1]/"router_index.json").read_text("utf8"))
    assert "/homework/material-links" in {route.path for route in homework.router.routes}
    assert '"path": "/homework/material-links"' in json.dumps(index)


def test_review_priority_is_not_a_mastery_update(library, monkeypatch):
    child, _, add, _ = library
    add("七年级数学讲义.md","绝对值和三角形")
    m = Mistake(child_id=child, card_id="b", question_text="三角形")
    def active(self, **kw):
        assert kw["child_id"] == child and kw["status"] == "active" and not kw["repair"]
        return [m]
    monkeypatch.setattr(MistakeStore,"list",active)
    result = ml.report(child)
    assert [p["id"] for p in result["points"]] == ["b","a"]
    assert not evidence.list_mastery(child)["nodes"]
