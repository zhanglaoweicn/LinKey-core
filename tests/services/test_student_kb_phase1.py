import asyncio
import hashlib
import json
from contextlib import closing
from types import SimpleNamespace

import pytest

from deeptutor.services import profiles, solution_cards as cards, student_kb as kb
from deeptutor.agents.video_lesson import kb_context as video


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles, "_path", lambda: tmp_path / "profiles.json")
    monkeypatch.setattr(profiles, "_default_band", lambda: "primary_high")
    child = profiles.resolve(None)
    folder = tmp_path / profiles.kb_name_for(child)
    raw = folder / "raw"
    raw.mkdir(parents=True)
    (raw / "math.pdf").write_bytes(b"abc")
    index = folder / "version-1"
    index.mkdir()
    (index / "index_store.json").write_text("{}")
    (index / "docstore.json").write_text('{"nodes":1}')
    (index / "meta.json").write_text('{"state":"published"}')
    (folder / "metadata.json").write_text('{"last_indexed_count":1}')
    row = dict(document_key="math.pdf", page=1, page_index=0, content="math lesson",
               source_digest=hashlib.sha256(b"abc").hexdigest())
    return child, folder, row


def test_profile_isolation(library):
    child, folder, _ = library
    assert kb.select(folder.parent, child) == (folder.name, folder)
    assert not kb.select(folder.parent, "missing")
    other, _ = profiles.create("Other", "senior_high")
    assert not kb.select(folder.parent, other["id"])
    assert profiles.delete(other["id"])[0]
    new, _ = profiles.create("Other", "senior_high")
    assert new["kb_name"] != other["kb_name"]


@pytest.mark.parametrize("state", ["empty", "building", "stale", "broken", "unpublished"])
def test_not_ready(library, state):
    _, folder, _ = library
    if state == "empty":
        (folder / "raw/math.pdf").unlink()
    elif state == "unpublished":
        (folder / "version-1/meta.json").write_text('{"state":"building"}')
    else:
        (folder / "metadata.json").write_text(dict(
            building='{"indexing_state":"running"}', stale='{"needs_reindex":true}',
            broken="...")[state])
    assert not kb.ready(folder)


@pytest.mark.parametrize("change", ["delete", "overwrite", "bad_page", "escape"])
def test_sources_and_cache(library, monkeypatch, change):
    _, folder, row = library
    monkeypatch.setattr("deeptutor.services.path_service.get_path_service",
                        lambda: SimpleNamespace(get_knowledge_bases_root=lambda: folder.parent))
    before = video.kb_fingerprint([folder.name])
    result = {"answer": "secret", "sources": [row]}
    assert kb.clean(folder, result) == result
    raw = folder / "raw/math.pdf"
    if change == "delete":
        raw.unlink()
    elif change == "overwrite":
        raw.write_bytes(b"updated")
    elif change == "bad_page":
        row["page"] = 3
    else:
        row["document_key"] = "../metadata.json"
    assert not kb.clean(folder, result)["sources"]
    if change in {"delete", "overwrite"}:
        assert video.kb_fingerprint([folder.name]) != before


def test_partial_result_discards_stale_answer(library):
    _, folder, row = library
    other = dict(row, document_key="deleted.pdf")
    actual = kb.clean(folder, {"sources":[other,row], "answer":"deleted!"})
    assert actual == {"sources":[row], "answer":"math lesson"}


def test_timeout_fallback(library):
    _, folder, row = library
    corpus = folder / "version-1/bm25_retriever/corpus.jsonl"
    corpus.parent.mkdir()
    corpus.write_text(json.dumps(dict(row, _node_content=json.dumps({"text":"math lesson"}))))
    async def slow():
        await asyncio.sleep(10)
    result = asyncio.run(kb.search((folder.name, folder), "math", slow, .01))
    assert result["answer"] == "math lesson"


def test_scope_denies_other_library(library):
    from deeptutor.tools.rag_tool import rag_search
    _, folder, _ = library
    token = kb.scope.set((folder.name, folder))
    try:
        assert asyncio.run(rag_search("question", "other"))["error_type"] == "not_attached"
    finally:
        kb.scope.reset(token)
    assert kb.scope.get() is None


def test_verdict_not_a_solution(tmp_path, monkeypatch):
    monkeypatch.setattr(cards, "_db_path", lambda: tmp_path / "cards.db")
    q = "计算 123 + 456 的和是多少？"
    cards.record_learner_result("a", q, "correct")
    assert cards.list_recent_solution_cards("a") == []
    cards.save_solution_card(child_id="a", question_text=q, solution_text="579")
    cards.record_learner_result("a", q, "solved", "hint")
    with closing(cards._connect()) as db:
        rows = db.execute("select * from solution_cards").fetchall()
        assert len(rows) == 1 and rows[0]["solution_text"] == "579"
        assert json.loads(rows[0]["learner_result_json"])["verdict"] == "solved"


def test_metrics_exclude_private_text(monkeypatch):
    seen = []
    monkeypatch.setattr(kb, "metric", lambda event, **kw: seen.append((event, kw)))
    kb.record_citations([dict(type="sources", metadata={"sources":[
        {"source_id":"M1"}, {"source_id":"M2"}]})], "private [M2]")
    assert seen == [("explicit_citations", {"available":2, "cited":1})]


def test_cached_video_rechecks_origin(library):
    _, folder, row = library
    binding = (folder.name, folder)
    meta = {"citations": [dict(row, kb_name=folder.name)]}
    assert kb.cache_valid(binding, meta)
    assert not kb.cache_valid(("other", folder), meta)
    (folder / "raw/math.pdf").write_bytes(b"xyz")
    assert not kb.cache_valid(binding, meta)


def test_labeled_page_is_normalized(library):
    _, folder, row = library
    row.update(page="", page_label="", page_index=2)
    assert kb.valid(folder, row) and row["page"] == 3


def test_video_metadata_round_trip(library, tmp_path):
    from deeptutor.agents.video_lesson.meta import write_meta
    _, folder, row = library
    path = tmp_path / "video.json"
    write_meta(path, title="example", question="question", subject="math", duration_s=60,
               language="zh", citations=[dict(row, kb_name=folder.name, source_id="M1")],
               kb_fingerprint="v1")
    meta = json.loads(path.read_text("utf-8"))
    assert meta["kb_fingerprint"] == "v1"
    assert kb.cache_valid((folder.name, folder), meta)


def test_scoped_error_never_searches_other_documents(library):
    _, folder, _ = library
    async def fail():
        raise ConnectionError
    result = asyncio.run(kb.search((folder.name, folder), "math", fail, allow_fallback=False))
    assert result["error_type"] == "scoped_search_failed"


def test_resolver_denies_outside_scope(library):
    from deeptutor.multi_user.knowledge_access import resolve_for_rag
    _, folder, _ = library
    token = kb.scope.set((folder.name, folder))
    try:
        assert resolve_for_rag("other") is None
    finally:
        kb.scope.reset(token)

def test_non_pdf_origin_survives_indexing(library):
    from deeptutor.services.rag.pipelines.llamaindex.document_loader import _attach_source_identity
    _, folder, _ = library
    source = folder / "raw/lesson.md"
    source.write_text("lesson")
    doc = SimpleNamespace(metadata={"file_path": str(source)},
                          excluded_embed_metadata_keys=[], excluded_llm_metadata_keys=[])
    _attach_source_identity([doc], folder / "raw")
    assert doc.metadata["document_key"] == "lesson.md"
    assert "source_digest" in doc.excluded_embed_metadata_keys
    assert kb.valid(folder, doc.metadata)
    source.write_text("replaced")
    assert not kb.valid(folder, doc.metadata)


def test_legacy_origin_requires_known_hash(library):
    _, folder, row = library
    legacy = {"source": str(folder / "raw/math.pdf")}
    assert not kb.valid(folder, legacy)
    (folder / "metadata.json").write_text(json.dumps({"file_hashes":{"math.pdf":row["source_digest"]}}))
    assert kb.valid(folder, legacy)


def test_real_tool_to_video_and_chat(library, monkeypatch):
    from deeptutor.tools import rag_tool
    from deeptutor.agents.loop.pipeline import AgenticLoopPipeline
    _, folder, row = library
    monkeypatch.setattr("deeptutor.multi_user.knowledge_access.resolve_for_rag",
                        lambda name: SimpleNamespace(base_dir=folder.parent, name=name))
    async def search(self, **kwargs):
        return {"answer":"math lesson", "sources":[dict(row)]}
    monkeypatch.setattr(rag_tool.RAGService, "search", search)
    async def run():
        async def tool(*args, **kwargs):
            reply = await rag_tool.rag_search("math", folder.name)
            return dict(success=True, metadata=reply, sources=reply["sources"])
        pipeline = SimpleNamespace(event_source="chat", event_stage="responding",
                                   _execute_tool_call=tool, _t=lambda key, default: default)
        text, sources = await AgenticLoopPipeline._seed_search_one_kb(pipeline, folder.name, "math", None)
        assert "[K1]" in text and sources[0]["source_id"] == "K1"
        result = await video.retrieve_kb_context("math", [folder.name])
        assert result["citations"][0]["source_digest"] == row["source_digest"]
        (folder / "raw/math.pdf").unlink()
        assert not (await video.retrieve_kb_context("math", [folder.name]))["citations"]
    token = kb.scope.set((folder.name, folder))
    try:
        asyncio.run(run())
    finally:
        kb.scope.reset(token)


def test_video_budget_retains_instruction(monkeypatch):
    async def search(*args, **kwargs):
        return {"sources":[dict(title="Book", page=i, content=str(i)*640) for i in range(1, 7)]}
    monkeypatch.setattr("deeptutor.tools.rag_tool.rag_search", search)
    result = asyncio.run(video.retrieve_kb_context("math", ["library"]))
    assert len(result["block"]) <= video.MAX_BLOCK_CHARS
    assert "引用要求" in result["block"]
    assert 0 < len(result["citations"]) < 6
    assert all(f"[{c['source_id']}]" in result["block"] for c in result["citations"])


def test_migration_preserves_solution(tmp_path, monkeypatch):
    monkeypatch.setattr(cards, "_db_path", lambda: tmp_path / "cards.db")
    q = "计算 123 + 456 的和是多少？"
    cards.save_solution_card(child_id="a", question_text=q, solution_text="579")
    with closing(cards._connect()) as db:
        db.execute("alter table solution_cards drop column learner_result_json")
    cards.record_learner_result("a", q, "correct")
    cards.record_learner_result("b", q, "solved")
    assert cards.lookup_solution_card("a", q)["solution_text"] == "579"
    assert cards.lookup_solution_card("b", q) is None


def test_cited_pdf_rechecks_owner_and_file(library, monkeypatch):
    from fastapi import HTTPException
    from deeptutor.api.routers import knowledge

    child, folder, row = library
    target = folder / "raw" / "math.pdf"
    monkeypatch.setattr(knowledge, "_resolve_kb_raw_file_or_404", lambda *_: target)

    def open_pdf(owner=child, name=folder.name):
        return asyncio.run(knowledge.serve_kb_raw_file(name, target.name, owner, row["source_digest"]))

    response = open_pdf()
    assert response.media_type == "application/pdf"
    assert response.headers["Cache-Control"] == "private, no-store"
    for args in [("different",), (child, "other-library")]:
        with pytest.raises(HTTPException) as denied:
            open_pdf(*args)
        assert denied.value.status_code == 403
    target.write_bytes(b"new edition")
    with pytest.raises(HTTPException) as stale:
        open_pdf()
    assert stale.value.status_code == 409
