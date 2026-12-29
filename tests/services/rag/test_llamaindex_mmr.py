"""Opt-in MMR diversity for LlamaIndex retrieval."""

from __future__ import annotations

from llama_index.core.schema import NodeWithScore, TextNode

from deeptutor.services.rag.pipelines.llamaindex import retrievers as retriever_module
from deeptutor.services.rag.pipelines.llamaindex.config import (
    RetrievalConfig,
    normalize_mmr_lambda,
)
from deeptutor.services.rag.pipelines.llamaindex.postprocess import select_mmr


def _node(node_id: str, text: str, score: float) -> NodeWithScore:
    return NodeWithScore(node=TextNode(text=text, id_=node_id), score=score)


def test_mmr_prefers_diverse_passage_over_redundant_copy() -> None:
    nodes = [
        _node("a", "二次函数顶点坐标的求法", 0.99),
        _node("b", "二次函数顶点坐标的求法", 0.98),
        _node("c", "光合作用发生在叶绿体中", 0.80),
    ]
    selected = select_mmr(nodes, top_k=2, lambda_mult=0.5)
    assert [item.node_id for item in selected] == ["a", "c"]


def test_mmr_disabled_or_single_result_keeps_existing_order() -> None:
    nodes = [
        _node("a", "重复内容", 0.9),
        _node("b", "重复内容", 0.8),
        _node("c", "另一段内容", 0.7),
    ]
    assert [n.node_id for n in select_mmr(nodes, top_k=2, lambda_mult=1.0)] == ["a", "b"]
    assert [n.node_id for n in select_mmr(nodes[:1], top_k=5, lambda_mult=0.5)] == ["a"]
    assert normalize_mmr_lambda("0.65") == 0.65
    assert normalize_mmr_lambda("nan") == 0.0
    assert normalize_mmr_lambda(2) == 1.0
    assert normalize_mmr_lambda(-1) == 0.0


def test_retrieve_nodes_uses_larger_pool_and_mmr_only_when_enabled(monkeypatch, tmp_path) -> None:
    captured: dict[str, object] = {}

    class _Retriever:
        def retrieve(self, query: str):
            return [
                _node("a", "same topic repeated", 0.95),
                _node("b", "same topic repeated", 0.90),
                _node("c", "different topic", 0.80),
            ]

    def _fake_build(_index, _storage, *, top_k: int, config: RetrievalConfig):
        captured["top_k"] = top_k
        captured["config"] = config
        return _Retriever()

    monkeypatch.setattr(retriever_module, "build_retriever", _fake_build)
    monkeypatch.setattr(
        retriever_module,
        "retrieval_config_from_settings",
        lambda: RetrievalConfig(profile="vector", mmr_lambda=0.5),
    )
    selected = retriever_module.retrieve_nodes(object(), tmp_path, "probe", top_k=2)
    assert captured["top_k"] == 6
    assert [node.node_id for node in selected] == ["a", "c"]

    monkeypatch.setattr(
        retriever_module,
        "retrieval_config_from_settings",
        lambda: RetrievalConfig(profile="vector", mmr_lambda=0.0),
    )
    baseline = retriever_module.retrieve_nodes(object(), tmp_path, "probe", top_k=2)
    assert captured["top_k"] == 2
    assert [node.node_id for node in baseline] == ["a", "b"]
