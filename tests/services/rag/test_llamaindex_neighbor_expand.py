"""Opt-in same-page neighbor expansion for short LlamaIndex hits."""

from __future__ import annotations

from types import SimpleNamespace

from llama_index.core.schema import NodeWithScore, TextNode

from deeptutor.services.rag.pipelines.llamaindex import retrievers as retriever_module
from deeptutor.services.rag.pipelines.llamaindex.config import RetrievalConfig
from deeptutor.services.rag.pipelines.llamaindex.neighbor_expand import expand_short_nodes


def _docstore_node(node_id: str, text: str, metadata: dict, start: int | None = None) -> TextNode:
    node = TextNode(text=text, id_=node_id, metadata=metadata)
    if start is not None:
        node.start_char_idx = start
    return node


def _hit(node_id: str, text: str, metadata: dict, score: float = 0.5) -> NodeWithScore:
    inner = _docstore_node(node_id, text, metadata)
    return NodeWithScore(node=inner, score=score)


def _index(nodes: list[TextNode]):
    return SimpleNamespace(docstore=SimpleNamespace(docs={node.node_id: node for node in nodes}))


def test_short_hit_expands_with_same_page_neighbors_only() -> None:
    meta = {"document_key": "book.pdf", "page_index": 2, "page_label": "3"}
    docs = [
        _docstore_node("p1", "page1 text", {"document_key": "book.pdf", "page_index": 1}, 0),
        _docstore_node("a", "previous page 3 chunk", meta, 100),
        _docstore_node("b", "短句命中", meta, 200),
        _docstore_node("c", "next page 3 chunk", meta, 300),
        _docstore_node("d", "other page text", {"document_key": "book.pdf", "page_index": 3}, 400),
    ]
    hit = NodeWithScore(node=docs[2], score=0.9)
    expanded = expand_short_nodes([hit], _index(docs))
    assert len(expanded) == 1
    text = expanded[0].node.get_content()
    assert text == "previous page 3 chunk\n\n短句命中\n\nnext page 3 chunk"
    assert expanded[0].node.metadata == meta
    assert expanded[0].score == 0.9
    # Original docstore node was not mutated.
    assert docs[2].get_content() == "短句命中"


def test_expansion_respects_char_budget_and_long_hits_are_untouched() -> None:
    meta = {"document_key": "book.pdf", "page": 1}
    long_text = "长" * 400
    docs = [
        _docstore_node("a", "前" * 300, meta, 0),
        _docstore_node("b", "短", meta, 300),
        _docstore_node("c", "后" * 300, meta, 400),
        _docstore_node("d", long_text, meta, 500),
    ]
    expanded = expand_short_nodes(
        [NodeWithScore(node=docs[1], score=0.2), NodeWithScore(node=docs[3], score=0.3)],
        _index(docs),
        max_chars=120,
    )
    short_text = expanded[0].node.get_content()
    assert "短" in short_text
    assert len(short_text) <= 120
    assert expanded[1].node.get_content() == long_text


def test_expansion_honors_document_scope() -> None:
    meta = {"document_key": "book.pdf", "page": 1}
    docs = [
        _docstore_node("a", "neighbor one", meta, 0),
        _docstore_node("b", "hit", meta, 10),
        _docstore_node("c", "neighbor two", meta, 20),
    ]
    expanded = expand_short_nodes(
        [NodeWithScore(node=docs[1], score=0.5)],
        _index(docs),
        scope_node_ids=frozenset({"b", "c"}),
    )
    assert expanded[0].node.get_content() == "hit\n\nneighbor two"


def test_retrieve_nodes_expands_only_when_enabled(monkeypatch, tmp_path) -> None:
    meta = {"document_key": "notes.md", "page": 1}
    docs = [
        _docstore_node("a", "before", meta, 0),
        _docstore_node("b", "hit", meta, 10),
        _docstore_node("c", "after", meta, 20),
    ]
    index = _index(docs)

    class _Retriever:
        def retrieve(self, query: str):
            return [NodeWithScore(node=docs[1], score=0.7)]

    monkeypatch.setattr(
        retriever_module,
        "build_retriever",
        lambda *_a, **_k: _Retriever(),
    )
    monkeypatch.setattr(
        retriever_module,
        "retrieval_config_from_settings",
        lambda: RetrievalConfig(profile="vector", expand_short_chunks=False),
    )
    unchanged = retriever_module.retrieve_nodes(index, tmp_path, "probe", top_k=1)
    assert unchanged[0].node.get_content() == "hit"

    monkeypatch.setattr(
        retriever_module,
        "retrieval_config_from_settings",
        lambda: RetrievalConfig(profile="vector", expand_short_chunks=True),
    )
    expanded = retriever_module.retrieve_nodes(index, tmp_path, "probe", top_k=1)
    assert expanded[0].node.get_content() == "before\n\nhit\n\nafter"
