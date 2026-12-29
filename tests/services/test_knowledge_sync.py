"""Versioned cloud knowledge snapshot: source endpoint + local sync consumer."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path

from fastapi.testclient import TestClient

from deeptutor.services import knowledge_sync


def _load_cloud_script():
    root = Path(__file__).resolve().parents[4]
    path = root / "scripts" / "serve_cloud_lessons.py"
    spec = importlib.util.spec_from_file_location("serve_cloud_lessons_snapshot_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _snapshot_payload() -> dict:
    return {
        "ok": True,
        "schema_version": 1,
        "snapshot_id": "ks_test_001",
        "counts": {"cards": 2, "knowledge_points": 1, "kgraph_nodes": 1, "kgraph_edges": 0, "taxonomy_topics": 1},
        "cards": [
            {"id": "math-001", "subject": "math", "title": "一元一次方程", "definition": "d"},
            {"id": "math-002", "subject": "math", "title": "合并同类项", "definition": "d"},
        ],
        "k12_index": {
            "version": "1",
            "points": [{"id": "math-001", "subject": "math", "title": "一元一次方程"}],
        },
        "kgraph": {"nodes": [{"id": "math-001", "title": "一元一次方程"}], "edges": []},
        "taxonomy": {"topics": [{"id": "math-001", "name": "一元一次方程"}]},
        "crosswalk": {
            "version": 1,
            "groups": [{"old_id": "math-001", "new_ids": ["math-j3-c01-kp01"]}],
        },
    }


class _Resp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _FakeClient:
    def __init__(self, payload: dict, fail: bool = False):
        self.payload = payload
        self.fail = fail
        self.calls: list[str] = []

    async def get(self, url: str, **kwargs):
        self.calls.append(url)
        if self.fail:
            raise RuntimeError("offline")
        if url.endswith("/v1/knowledge-snapshot/meta"):
            return _Resp(
                200,
                {
                    "ok": True,
                    "snapshot_id": self.payload["snapshot_id"],
                    "schema_version": 1,
                    "counts": self.payload["counts"],
                },
            )
        if url.endswith("/v1/knowledge-snapshot"):
            return _Resp(200, self.payload)
        return _Resp(404, {"ok": False})

    async def aclose(self):
        return None


def test_cloud_snapshot_endpoints_return_versioned_payload(tmp_path) -> None:
    module = _load_cloud_script()
    client = TestClient(module.create_app(tmp_path, "bucket", "tcb", 600))
    meta = client.get("/v1/knowledge-snapshot/meta").json()
    full = client.get("/v1/knowledge-snapshot").json()
    assert meta["ok"] is True
    assert meta["snapshot_id"].startswith("ks_")
    assert meta["snapshot_id"] == full["snapshot_id"]
    assert meta["counts"]["cards"] >= 1
    assert isinstance(full["cards"], list) and full["cards"]
    assert isinstance(full["k12_index"]["points"], list)
    assert isinstance(full["kgraph"]["nodes"], list)
    assert isinstance(full["kgraph"]["edges"], list)
    assert isinstance(full["taxonomy"]["topics"], list)
    assert isinstance(full["crosswalk"]["groups"], list) and full["crosswalk"]["groups"]


def test_sync_writes_snapshot_and_is_idempotent(tmp_path, monkeypatch) -> None:
    payload = _snapshot_payload()
    client = _FakeClient(payload)
    monkeypatch.setenv("LINKEY_KNOWLEDGE_SYNC_DIR", str(tmp_path / "knowledge-synced" / "knowledge"))
    result = asyncio.run(
        knowledge_sync.sync_from_cloud(
            base_url="http://cloud.test", client=client, home=tmp_path
        )
    )
    assert result["ok"] is True
    assert result["updated"] is True
    root = knowledge_sync.synced_root(tmp_path)
    assert (root / "cards" / "math" / "math-001.json").is_file()
    assert json.loads((root / "k12" / "index.json").read_text(encoding="utf-8"))["version"] == "1"
    assert (root / "kgraph" / "nodes.json").is_file()
    assert (root / "taxonomy" / "topics.json").is_file()
    crosswalk = json.loads((root / "crosswalk.json").read_text(encoding="utf-8"))
    assert crosswalk["groups"][0]["old_id"] == "math-001"
    assert knowledge_sync.sync_status(tmp_path)["snapshot_id"] == "ks_test_001"

    # Meta matches local snapshot: full snapshot is not downloaded again.
    client.calls.clear()
    again = asyncio.run(
        knowledge_sync.sync_from_cloud(
            base_url="http://cloud.test", client=client, home=tmp_path
        )
    )
    assert again["ok"] is True and again["updated"] is False
    assert not any(url.endswith("/v1/knowledge-snapshot") for url in client.calls)


def test_sync_failure_preserves_existing_snapshot(tmp_path, monkeypatch) -> None:
    payload = _snapshot_payload()
    monkeypatch.setenv("LINKEY_KNOWLEDGE_SYNC_DIR", str(tmp_path / "knowledge-synced" / "knowledge"))
    first = asyncio.run(
        knowledge_sync.sync_from_cloud(
            base_url="http://cloud.test", client=_FakeClient(payload), home=tmp_path
        )
    )
    assert first["ok"] is True
    failed = asyncio.run(
        knowledge_sync.sync_from_cloud(
            base_url="http://cloud.test", client=_FakeClient(payload, fail=True), home=tmp_path,
            force=True,
        )
    )
    assert failed["ok"] is False
    root = knowledge_sync.synced_root(tmp_path)
    assert (root / "snapshot.json").is_file()
    assert knowledge_sync.sync_status(tmp_path)["snapshot_id"] == "ks_test_001"


def test_synced_snapshot_takes_precedence_for_knowledge_reads(tmp_path, monkeypatch) -> None:
    payload = _snapshot_payload()
    sync_root = tmp_path / "knowledge-synced" / "knowledge"
    monkeypatch.setenv("LINKEY_KNOWLEDGE_SYNC_DIR", str(sync_root))
    asyncio.run(
        knowledge_sync.sync_from_cloud(
            base_url="http://cloud.test", client=_FakeClient(payload), home=tmp_path
        )
    )
    from deeptutor.services.knowledge_cards import store

    assert store.cards_root(tmp_path) == sync_root / "cards"
    assert store.get_card("math-001", tmp_path)["title"] == "一元一次方程"
