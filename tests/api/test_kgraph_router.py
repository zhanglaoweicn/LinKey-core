from __future__ import annotations

import asyncio
import json

from deeptutor.api.routers.knowledge import get_kgraph


def _write_graph(root):
    nodes = [
        {"id": "j1", "name": "初中前置", "subject": "math", "stage": "junior", "grade": "七年级上"},
        {"id": "j2", "name": "初中后续", "subject": "math", "stage": "junior", "grade": "七年级下"},
        {"id": "s1", "name": "高中依赖初中", "subject": "math", "stage": "senior", "grade": "必修第一册"},
        {"id": "s2", "name": "高中孤立点", "subject": "math", "stage": "senior", "grade": "必修第一册"},
        {"id": "s3", "name": "高中后续", "subject": "math", "stage": "senior", "grade": "必修第二册"},
    ]
    edges = [
        {"topicId": "j2", "prerequisiteId": "j1", "strength": "unreviewed"},
        {"topicId": "s1", "prerequisiteId": "j1", "strength": "unreviewed"},
        {"topicId": "s3", "prerequisiteId": "s1", "strength": "unreviewed"},
    ]
    (root / "nodes.json").write_text(json.dumps(nodes, ensure_ascii=False), encoding="utf-8")
    (root / "edges.json").write_text(json.dumps(edges, ensure_ascii=False), encoding="utf-8")


def test_senior_graph_keeps_cross_stage_prerequisite_context(tmp_path, monkeypatch):
    _write_graph(tmp_path)
    monkeypatch.setenv("DEEPTUTOR_KGRAPH_DIR", str(tmp_path))

    payload = asyncio.run(get_kgraph(stage="senior", with_edges=True))
    node_ids = [node["id"] for node in payload["nodes"]]
    edges = {(edge["source"], edge["target"]) for edge in payload["edges"]}

    assert payload["available"] is True
    assert set(node_ids) == {"j1", "s1", "s3"}
    assert "s2" not in node_ids
    assert edges == {("j1", "s1"), ("s1", "s3")}
    assert payload["stage_total"] == 3
    assert payload["library_total"] == 5
    assert payload["linked_total"] == 2
    assert payload["context_total"] == 1
    assert payload["total"] == 3


def test_without_edge_filter_returns_all_stage_nodes_plus_context(tmp_path, monkeypatch):
    _write_graph(tmp_path)
    monkeypatch.setenv("DEEPTUTOR_KGRAPH_DIR", str(tmp_path))

    payload = asyncio.run(get_kgraph(stage="senior", with_edges=False))
    node_ids = {node["id"] for node in payload["nodes"]}
    assert node_ids == {"j1", "s1", "s2", "s3"}
    assert payload["stage_total"] == 3
    assert payload["context_total"] == 1
    assert len(payload["edges"]) == 2


def test_junior_graph_does_not_show_future_senior_topics(tmp_path, monkeypatch):
    _write_graph(tmp_path)
    monkeypatch.setenv("DEEPTUTOR_KGRAPH_DIR", str(tmp_path))

    payload = asyncio.run(get_kgraph(stage="junior", with_edges=True))
    assert {node["id"] for node in payload["nodes"]} == {"j1", "j2"}
    assert [(e["source"], e["target"]) for e in payload["edges"]] == [("j1", "j2")]
    assert payload["context_total"] == 0


def test_missing_graph_reports_unavailable_with_stable_shape(monkeypatch):
    import deeptutor.api.routers.knowledge as knowledge

    monkeypatch.setattr(knowledge, "_kgraph_root", lambda: None)
    payload = asyncio.run(get_kgraph(stage="senior"))
    assert payload["available"] is False
    assert payload["nodes"] == []
    assert payload["edges"] == []
    assert payload["stage_total"] == 0
    assert payload["library_total"] == 0


def test_auxiliary_nodes_without_cards_are_hidden_from_map(tmp_path, monkeypatch):
    nodes = [
        {"id": "m1", "name": "主干一", "subject": "math", "stage": "junior", "grade": "七年级上", "is_knowledge_point": True},
        {"id": "m2", "name": "主干二", "subject": "math", "stage": "junior", "grade": "七年级下", "is_knowledge_point": True},
        {"id": "ext1", "name": "教材抽取图", "subject": "math", "stage": "junior", "grade": "七年级上", "node_type": "figure", "is_knowledge_point": False},
    ]
    edges = [
        {"topicId": "m1", "prerequisiteId": "ext1", "strength": "unreviewed"},
        {"topicId": "m2", "prerequisiteId": "m1", "strength": "unreviewed"},
        {"topicId": "ext1", "prerequisiteId": "m1", "strength": "unreviewed"},
    ]
    (tmp_path / "nodes.json").write_text(json.dumps(nodes, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "edges.json").write_text(json.dumps(edges, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("DEEPTUTOR_KGRAPH_DIR", str(tmp_path))

    payload = asyncio.run(get_kgraph(stage="", with_edges=False))
    node_ids = {node["id"] for node in payload["nodes"]}
    assert node_ids == {"m1", "m2"}
    assert payload["library_total"] == 2
    assert payload["stage_total"] == 2
    assert [(e["source"], e["target"]) for e in payload["edges"]] == [("m1", "m2")]
