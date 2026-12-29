"""Knowledge snapshot v2 incremental sync / rollback tests (no pytest fixtures)."""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from deeptutor.services import knowledge_sync


class _Resp:
    def __init__(self, status_code, payload=None, content=None, headers=None):
        self.status_code = status_code
        self._payload = payload
        self.content = content
        self.headers = headers or {}

    def json(self):
        return self._payload


class _FakeV2Client:
    def __init__(self, manifest, files, *, corrupt_path=""):
        self.manifest = manifest
        self.files = files
        self.corrupt_path = corrupt_path
        self.calls = []

    async def get(self, url, **kwargs):
        self.calls.append(url)
        if url.endswith("/v1/knowledge-snapshot/meta"):
            return _Resp(200, self.manifest)
        if "/v1/knowledge-snapshot/file?" in url:
            qs = parse_qs(urlparse(url).query)
            path = (qs.get("path") or [""])[0]
            if path not in self.files:
                return _Resp(404, {"error": "not found"})
            raw = self.files[path]
            if path == self.corrupt_path:
                raw = raw + b"X"
            return _Resp(
                200,
                content=gzip.compress(raw, mtime=0),
                headers={"x-snapshot-encoding": "gzip", "content-type": "application/gzip"},
            )
        return _Resp(404, {"error": "not found"})

    async def aclose(self):
        return None


def _make_v2(snapshot_id: str, k12_version: str, files_extra=None):
    files = {
        "k12/index.json": (
            json.dumps(
                {
                    "version": k12_version,
                    "points": [{"id": "math-001", "subject": "math", "title": k12_version}],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        ).encode(),
        "cards/math.json": (
            json.dumps(
                [{"id": "math-001", "subject": "math", "title": "t"}],
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        ).encode(),
        "cards/index.json": b'{"subjects": [{"subject": "math", "count": 1}], "total": 1}\n',
        "kgraph/nodes.json": b'[{"id": "math-001", "node_type": "concept"}]\n',
        "kgraph/edges.json": b"[]\n",
        "taxonomy/topics.json": b'{"topics": []}\n',
        "crosswalk.json": b'{"version": 1, "groups": []}\n',
    }
    if files_extra:
        files.update(files_extra)
    entries = [
        {
            "path": path,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "gzip_bytes": len(gzip.compress(data, mtime=0)),
        }
        for path, data in sorted(files.items())
    ]
    manifest = {
        "ok": True,
        "schema_version": 2,
        "snapshot_id": snapshot_id,
        "counts": {"files": len(files)},
        "capabilities": {"kgraph_v2": True, "textbook_evidence": False},
        "files": entries,
    }
    return manifest, files


def test_v2_first_sync_expands_cards_and_noop_rerun():
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        manifest, files = _make_v2("ks_v2_a", "v1")
        client = _FakeV2Client(manifest, files)
        result = asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=client, home=home
            )
        )
        assert result["ok"] is True and result["updated"] is True
        assert result["files_downloaded"] == len(files)
        assert result["files_skipped"] == 0
        root = knowledge_sync.synced_root(home)
        assert (root / "cards" / "math" / "math-001.json").is_file()
        assert (root / "k12" / "index.json").is_file()
        assert (root / "kgraph" / "edges.json").is_file()
        status = knowledge_sync.sync_status(home)
        assert status["schema_version"] == 2
        assert status["files_downloaded"] == len(files)

        client.calls.clear()
        again = asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=client, home=home
            )
        )
        assert again["ok"] is True and again["updated"] is False
        assert client.calls == ["http://cloud.test/v1/knowledge-snapshot/meta"]


def test_v2_incremental_downloads_only_changed_files():
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        m1, f1 = _make_v2("ks_v2_a", "v1")
        asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=_FakeV2Client(m1, f1), home=home
            )
        )
        m2, f2 = _make_v2("ks_v2_b", "v2")
        client = _FakeV2Client(m2, f2)
        result = asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=client, home=home
            )
        )
        assert result["ok"] is True
        assert result["files_downloaded"] == 1
        assert result["files_skipped"] == len(f1) - 1
        root = knowledge_sync.synced_root(home)
        k12 = json.loads((root / "k12" / "index.json").read_text(encoding="utf-8"))
        assert k12["version"] == "v2"


def test_v2_sha_mismatch_preserves_previous_snapshot():
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        m1, f1 = _make_v2("ks_v2_a", "v1")
        asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=_FakeV2Client(m1, f1), home=home
            )
        )
        m2, f2 = _make_v2("ks_v2_b", "v2")
        bad = _FakeV2Client(m2, f2, corrupt_path="k12/index.json")
        result = asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=bad, home=home
            )
        )
        assert result["ok"] is False
        root = knowledge_sync.synced_root(home)
        k12 = json.loads((root / "k12" / "index.json").read_text(encoding="utf-8"))
        assert k12["version"] == "v1"
        assert knowledge_sync.sync_status(home)["snapshot_id"] == "ks_v2_a"


def test_v2_rollback_restores_previous_version():
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        m1, f1 = _make_v2("ks_v2_a", "v1")
        asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=_FakeV2Client(m1, f1), home=home
            )
        )
        m2, f2 = _make_v2("ks_v2_b", "v2")
        asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=_FakeV2Client(m2, f2), home=home
            )
        )
        rb = knowledge_sync.rollback_snapshot(home)
        assert rb["ok"] is True and rb["snapshot_id"] == "ks_v2_a"
        root = knowledge_sync.synced_root(home)
        k12 = json.loads((root / "k12" / "index.json").read_text(encoding="utf-8"))
        assert k12["version"] == "v1"


def test_v2_already_decoded_body_with_gzip_header_is_not_double_decompressed():
    class _DecodedClient(_FakeV2Client):
        async def get(self, url, **kwargs):
            self.calls.append(url)
            if url.endswith("/v1/knowledge-snapshot/meta"):
                return _Resp(200, self.manifest)
            if "/v1/knowledge-snapshot/file?" in url:
                qs = parse_qs(urlparse(url).query)
                path = (qs.get("path") or [""])[0]
                raw = self.files[path]
                # Simulate httpx transparently decoding Content-Encoding: gzip:
                # header still says gzip but body is already plain JSON.
                return _Resp(
                    200,
                    content=raw,
                    headers={
                        "content-encoding": "gzip",
                        "x-snapshot-encoding": "gzip",
                        "content-type": "application/json",
                    },
                )
            return _Resp(404, {"error": "not found"})

    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        manifest, files = _make_v2("ks_v2_decoded", "v1")
        result = asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test",
                client=_DecodedClient(manifest, files),
                home=home,
            )
        )
        assert result["ok"] is True and result["updated"] is True
        root = knowledge_sync.synced_root(home)
        assert json.loads((root / "k12" / "index.json").read_text(encoding="utf-8"))["version"] == "v1"


def test_v1_snapshot_migrates_to_v2_even_with_same_snapshot_id():
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        root = knowledge_sync.synced_root(home)
        payload = {
            "ok": True,
            "schema_version": 1,
            "snapshot_id": "ks_same",
            "cards": [{"id": "math-001", "subject": "math", "title": "v1-title"}],
            "k12_index": {"version": "v1", "points": [{"id": "math-001", "subject": "math", "title": "v1"}]},
            "kgraph": {"nodes": [{"id": "math-001", "node_type": "concept"}], "edges": []},
            "taxonomy": {"topics": []},
            "crosswalk": {"version": 1, "groups": []},
        }
        knowledge_sync._write_snapshot(root, payload, "http://cloud.test")
        assert knowledge_sync.sync_status(home)["schema_version"] == 1

        manifest, files = _make_v2("ks_same", "v2")
        result = asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test",
                client=_FakeV2Client(manifest, files),
                home=home,
            )
        )
        assert result["ok"] is True, result
        assert result.get("schema_version") == 2
        assert knowledge_sync.sync_status(home)["schema_version"] == 2
        k12 = json.loads((root / "k12" / "index.json").read_text(encoding="utf-8"))
        assert k12["version"] == "v2"


def test_v2_noop_clears_previous_error():
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        manifest, files = _make_v2("ks_v2_a", "v1")
        asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=_FakeV2Client(manifest, files), home=home
            )
        )
        root = knowledge_sync.synced_root(home)
        knowledge_sync._record_sync_state(root, last_error="old transient error")
        assert knowledge_sync.sync_status(home)["last_error"] == "old transient error"
        result = asyncio.run(
            knowledge_sync.sync_from_cloud(
                base_url="http://cloud.test", client=_FakeV2Client(manifest, files), home=home
            )
        )
        assert result["ok"] is True and result["updated"] is False
        status = knowledge_sync.sync_status(home)
        assert status["last_error"] is None


def test_curriculum_context_only_uses_reviewed_edges_by_default():
    from deeptutor.services import curriculum_context

    with tempfile.TemporaryDirectory() as td:
        kg = Path(td) / "kgraph"
        kg.mkdir(parents=True)
        nodes = [
            {"id": "math-1", "name": "概念一", "node_type": "concept"},
            {"id": "math-2", "name": "概念二", "node_type": "concept"},
            {"id": "exp-1", "name": "实验一", "node_type": "experiment"},
        ]
        edges = [
            {
                "id": "edge:prerequisites_for:math-2->math-1",
                "type": "prerequisites_for",
                "source": "math-2",
                "target": "math-1",
                "topicId": "math-2",
                "prerequisiteId": "math-1",
                "strength": "hard",
                "review": "human_reviewed",
                "evidence": [{"book_id": "pep_math_7a_2024", "page": 3, "quote": "..."}],
            },
            {
                "id": "edge:prerequisites_for:math-1->math-0",
                "type": "prerequisites_for",
                "source": "math-1",
                "target": "math-0",
                "strength": "soft",
                "review": "seed",
            },
            {
                "id": "edge:verifies:exp-1->math-2",
                "type": "verifies",
                "source": "exp-1",
                "target": "math-2",
                "review": "human_reviewed",
                "evidence": [{"book_id": "pep_physics_8a", "page": 10}],
            },
        ]
        (kg / "nodes.json").write_text(json.dumps(nodes, ensure_ascii=False), encoding="utf-8")
        (kg / "edges.json").write_text(json.dumps(edges, ensure_ascii=False), encoding="utf-8")
        old_dir, old_cache = curriculum_context._kgraph_dir, dict(curriculum_context.CACHE)
        try:
            curriculum_context._kgraph_dir = lambda home=None: kg
            curriculum_context.CACHE.update(key=None, nodes={}, edges=[])
            prereqs = curriculum_context.prerequisites_of("math-2")
            assert [p["id"] for p in prereqs] == ["math-1"]
            assert prereqs[0]["evidence"][0]["book_id"] == "pep_math_7a_2024"
            assert curriculum_context.prerequisites_of("math-1") == []
            hints = curriculum_context.prerequisites_of("math-1", include_unreviewed=True)
            assert hints == [] or hints[0]["id"] == "math-0"
            ctx = curriculum_context.related_context("math-2")
            assert ctx["experiments"] and ctx["experiments"][0]["id"] == "exp-1"
            block = curriculum_context.format_lesson_kg_context("math-2")
            assert "相关实验" in block and "教材/图谱证据" in block
        finally:
            curriculum_context._kgraph_dir = old_dir
            curriculum_context.CACHE.clear()
            curriculum_context.CACHE.update(old_cache)
