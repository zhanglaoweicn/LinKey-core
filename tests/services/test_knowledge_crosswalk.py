"""Knowledge crosswalk: old curriculum cards ↔ new K12 fine-grained points."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import knowledge_cards
from deeptutor.services import knowledge_sync
from deeptutor.services.knowledge_cards.crosswalk import crosswalk_for, resolve_card_ids


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(knowledge_cards.router, prefix="/api")
    return TestClient(app)


def test_old_card_maps_to_new_curriculum_points() -> None:
    group = crosswalk_for("math-009")
    assert group is not None
    assert group["role"] == "old"
    assert group["old"]["id"] == "math-009"
    new_ids = [item["id"] for item in group["new_points"]]
    assert new_ids == ["math-j3-c05-kp08", "math-j3-c05-kp09", "math-j3-c05-kp10"]
    assert group["total_points"] == 3


def test_new_point_maps_back_to_old_card_and_siblings() -> None:
    group = crosswalk_for("math-j3-c05-kp10")
    assert group is not None
    assert group["role"] == "new"
    assert group["old"]["id"] == "math-009"
    assert group["old"]["title"].startswith("解一元一次方程")
    assert group["total_points"] == 3
    assert "math-j3-c05-kp08" in resolve_card_ids("math-j3-c05-kp10")
    assert crosswalk_for("biology-001") is None


def test_card_detail_api_includes_crosswalk() -> None:
    client = _client()
    old_payload = client.get("/api/knowledge-cards/math-009").json()
    assert old_payload["found"] is True
    assert old_payload["crosswalk"]["role"] == "old"
    assert old_payload["crosswalk"]["new_points"][0]["id"] == "math-j3-c05-kp08"

    new_payload = client.get("/api/knowledge-cards/math-j3-c05-kp10").json()
    assert new_payload["found"] is True
    assert new_payload["crosswalk"]["role"] == "new"
    assert new_payload["crosswalk"]["old"]["id"] == "math-009"


def test_synced_crosswalk_snapshot_overrides_local_fallback(tmp_path, monkeypatch) -> None:
    sync_root = tmp_path / "knowledge-synced" / "knowledge"
    monkeypatch.setenv("LINKEY_KNOWLEDGE_SYNC_DIR", str(sync_root))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    # Use a synthetic snapshot with cards and a crosswalk entry so no repo files
    # are touched; the synced snapshot must be what the service reads.
    payload = {
        "ok": True,
        "schema_version": 1,
        "snapshot_id": "ks_crosswalk_test",
        "counts": {"cards": 2},
        "cards": [
            {"id": "math-001", "subject": "math", "title": "旧卡标题"},
            {"id": "math-j3-c01-kp01", "subject": "math", "title": "新点标题"},
        ],
        "k12_index": {"version": "1", "points": [{"id": "math-001"}]},
        "kgraph": {"nodes": [], "edges": []},
        "taxonomy": {"topics": []},
        "crosswalk": {
            "version": 1,
            "groups": [{"old_id": "math-001", "new_ids": ["math-j3-c01-kp01"]}],
        },
    }

    class _Resp:
        status_code = 200

        def json(self):
            return payload

    class _Client:
        async def get(self, url: str, **kwargs):
            if url.endswith("/v1/knowledge-snapshot/meta"):
                return _Resp()
            if url.endswith("/v1/knowledge-snapshot"):
                return _Resp()
            raise AssertionError(url)

    asyncio.run(
        knowledge_sync.sync_from_cloud(
            base_url="http://cloud.test", client=_Client(), home=tmp_path
        )
    )
    assert (sync_root / "crosswalk.json").is_file()
    group = crosswalk_for("math-001", home=tmp_path)
    assert group is not None
    assert group["role"] == "old"
    assert group["new_points"] == [
        {"id": "math-j3-c01-kp01", "title": "新点标题", "subject": "math", "grade": ""}
    ]
    # Reset process caches before other tests use the repo snapshot.
    knowledge_sync._invalidate_caches(sync_root)
