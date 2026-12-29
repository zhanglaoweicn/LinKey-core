"""KG v2 lesson consistency gate tests (pytest-free functions)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from deeptutor.agents.video_lesson import kg_check
from deeptutor.services import curriculum_context


def test_kg_check_warns_on_missing_prereq_and_strict_errors():
    with tempfile.TemporaryDirectory() as td:
        kg = Path(td) / "kgraph"
        kg.mkdir(parents=True)
        nodes = [
            {"id": "m1", "name": "正数", "node_type": "concept"},
            {"id": "m2", "name": "有理数运算", "node_type": "concept"},
            {"id": "e1", "name": "温度计实验", "node_type": "experiment"},
        ]
        edges = [
            {
                "type": "prerequisites_for", "source": "m2", "target": "m1",
                "topicId": "m2", "prerequisiteId": "m1",
                "strength": "hard", "review": "human_reviewed",
                "evidence": [{"quote": "x"}],
            },
            {
                "type": "verifies", "source": "e1", "target": "m2",
                "review": "human_reviewed", "evidence": [{"quote": "y"}],
            },
        ]
        (kg / "nodes.json").write_text(json.dumps(nodes, ensure_ascii=False), encoding="utf-8")
        (kg / "edges.json").write_text(json.dumps(edges, ensure_ascii=False), encoding="utf-8")
        old_dir, old_cache = curriculum_context._kgraph_dir, dict(curriculum_context.CACHE)
        try:
            curriculum_context._kgraph_dir = lambda home=None: kg
            curriculum_context.CACHE.update(key=None, nodes={}, edges=[])
            covered = {
                "narration": [{"id": "n1", "text": "先回顾正数，再学习有理数运算。"}],
                "scenes": [{"title": "有理数运算", "blocks": [{"type": "text", "text": "开始"}]}],
            }
            assert kg_check.check_kg_consistency(covered, card_id="m2") == []
            missing = {
                "narration": [{"id": "n1", "text": "今天直接讲有理数运算。"}],
                "scenes": [{"blocks": [{"type": "text", "text": "我们来看实验。"}]}],
            }
            diags = kg_check.check_kg_consistency(missing, card_id="m2")
            assert {d["code"] for d in diags} >= {"kg-prerequisite-missing", "kg-experiment-missing"}
            assert all(d["severity"] == "warning" for d in diags)
            os.environ["KG_LESSON_GATE_STRICT"] = "1"
            try:
                strict = kg_check.check_kg_consistency(missing, card_id="m2")
                assert all(d["severity"] == "error" for d in strict)
            finally:
                os.environ.pop("KG_LESSON_GATE_STRICT", None)
        finally:
            curriculum_context._kgraph_dir = old_dir
            curriculum_context.CACHE.clear()
            curriculum_context.CACHE.update(old_cache)
