"""版本化知识快照同步：从云端拉取 cards/k12/kgraph/taxonomy 到本地缓存目录。

设计约束：
- 本地打包知识仍随安装包存在；云端快照是**可选覆盖层**，通过
  ``store._resolve_knowledge_subdir`` 在同步成功后优先读取；
- 先查 ``/v1/knowledge-snapshot/meta`` 比对 snapshot_id，未变化不下载全量；
- 写入临时目录后整体替换，半途失败不破坏上一版；同步失败完全静默回退
  本地知识，绝不阻断讲题/课件主链路；
- 快照本身是数据，不执行任何内容。
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.solution_bank import cloud_service_base

logger = logging.getLogger(__name__)

_SYNC_ENV = "LINKEY_KNOWLEDGE_SYNC_DIR"
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SAFE_SUBJECT = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def synced_root(home: str | os.PathLike | None = None) -> Path:
    """本地已同步快照的 ``knowledge`` 目录（其下为 cards/k12/kgraph/taxonomy）。

    目录名保持 ``knowledge`` 以满足既有运行时路径契约
    （``cards_root().parent.name == "knowledge"``）。
    """
    explicit = os.environ.get(_SYNC_ENV, "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    return get_runtime_home(home) / "knowledge-synced" / "knowledge"


def _read_json(path: Path) -> Any | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _local_snapshot(root: Path) -> dict[str, Any] | None:
    data = _read_json(root / "snapshot.json")
    return data if isinstance(data, dict) else None


def sync_status(home: str | os.PathLike | None = None) -> dict[str, Any]:
    """报告当前同步状态与云端配置（不联网）。"""
    from deeptutor.services.feature_flags import feature_enabled

    root = synced_root(home)
    snap = _local_snapshot(root)
    if not snap:
        # 本地精简模式没有 synced 快照时，报告随包分发（或仓库内置）的
        # knowledge/snapshot.json，便于前端拿到稳定的版本信号并明确来源。
        try:
            from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir

            for name in ("cards", "k12"):
                local_dir = _resolve_knowledge_subdir(name, home)
                if local_dir is None:
                    continue
                meta = _read_json(local_dir.parent / "snapshot.json")
                if isinstance(meta, dict):
                    snap = meta
                    break
        except Exception:  # noqa: BLE001 — status is best-effort
            pass
    state = _read_json(root.parent / "sync-state.json")
    if not isinstance(state, dict):
        state = {}
    cloud_enabled = feature_enabled("cloud_courseware_share")
    sync_env = os.environ.get(_SYNC_ENV, "").strip()
    if not cloud_enabled and not sync_env:
        # 本地精简模式下 store 读取随包/仓库知识；状态接口同步报告真正生效
        # 的本地快照，避免旧 knowledge-synced 缓存造成版本号/计数错位。
        try:
            from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir

            local_cards = _resolve_knowledge_subdir("cards", home)
            if local_cards is not None:
                bundle_snap = _read_json(local_cards.parent / "snapshot.json")
                if isinstance(bundle_snap, dict):
                    snap = bundle_snap
                    root = local_cards.parent
        except Exception:  # noqa: BLE001 — status is best-effort
            pass
    return {
        "ok": True,
        "enabled": cloud_enabled,
        "mode": "cloud-shared" if cloud_enabled else "local-only",
        "cloud_base": cloud_service_base(),
        "synced": bool(snap),
        "snapshot_id": (snap or {}).get("snapshot_id") or "",
        "schema_version": (snap or {}).get("schema_version"),
        "counts": (snap or {}).get("counts") or {},
        "synced_at": (snap or {}).get("synced_at"),
        "source": (snap or {}).get("source") or "",
        "root": str(root),
        "capabilities": (snap or {}).get("capabilities") or state.get("capabilities") or {},
        "files_downloaded": state.get("files_downloaded"),
        "last_error": state.get("last_error"),
        "previous_snapshot_id": state.get("previous_snapshot_id"),
        "last_checked_at": state.get("last_checked_at"),
    }


def _safe_name(value: Any) -> str:
    text = str(value or "").strip()
    return text if _SAFE_ID.match(text) else ""


def _validate_snapshot(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("snapshot payload is not an object")
    if payload.get("ok") is False:
        raise ValueError(str(payload.get("error") or "cloud rejected snapshot"))
    snapshot_id = str(payload.get("snapshot_id") or "").strip()
    if not snapshot_id:
        raise ValueError("snapshot has no snapshot_id")
    cards = payload.get("cards")
    if not isinstance(cards, list) or not cards:
        raise ValueError("snapshot has no cards")
    k12 = payload.get("k12_index")
    if not isinstance(k12, dict) or not isinstance(k12.get("points"), list):
        raise ValueError("snapshot k12_index invalid")
    kgraph = payload.get("kgraph")
    if not isinstance(kgraph, dict):
        raise ValueError("snapshot kgraph invalid")
    nodes, edges = kgraph.get("nodes"), kgraph.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise ValueError("snapshot kgraph nodes/edges invalid")
    taxonomy = payload.get("taxonomy")
    if not isinstance(taxonomy, dict) or not isinstance(taxonomy.get("topics"), list):
        raise ValueError("snapshot taxonomy invalid")
    crosswalk = payload.get("crosswalk")
    if crosswalk is not None:
        if not isinstance(crosswalk, dict) or not isinstance(crosswalk.get("groups"), list):
            raise ValueError("snapshot crosswalk invalid")
    return payload


def _write_snapshot(root: Path, payload: dict[str, Any], source: str) -> dict[str, Any]:
    """Validate and atomically replace synced snapshot directory."""
    payload = _validate_snapshot(payload)
    tmp = root.with_name(f".{root.name}.tmp-{uuid.uuid4().hex[:8]}")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        cards_dir = tmp / "cards"
        cards_dir.mkdir(parents=True, exist_ok=True)
        written = 0
        for card in payload["cards"]:
            if not isinstance(card, dict):
                continue
            cid = _safe_name(card.get("id"))
            if not cid:
                continue
            subject = str(card.get("subject") or "other").strip()
            if not _SAFE_SUBJECT.match(subject):
                subject = "other"
            subject_dir = cards_dir / subject
            subject_dir.mkdir(parents=True, exist_ok=True)
            (subject_dir / f"{cid}.json").write_text(
                json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            written += 1
        if not written:
            raise ValueError("snapshot has no valid cards")

        (tmp / "k12").mkdir(parents=True, exist_ok=True)
        (tmp / "k12" / "index.json").write_text(
            json.dumps(payload["k12_index"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (tmp / "kgraph").mkdir(parents=True, exist_ok=True)
        (tmp / "kgraph" / "nodes.json").write_text(
            json.dumps(payload["kgraph"]["nodes"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (tmp / "kgraph" / "edges.json").write_text(
            json.dumps(payload["kgraph"]["edges"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (tmp / "taxonomy").mkdir(parents=True, exist_ok=True)
        (tmp / "taxonomy" / "topics.json").write_text(
            json.dumps(payload["taxonomy"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        crosswalk = payload.get("crosswalk")
        if not isinstance(crosswalk, dict) or not isinstance(crosswalk.get("groups"), list):
            crosswalk = {"version": 1, "groups": []}
        (tmp / "crosswalk.json").write_text(
            json.dumps(crosswalk, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        meta = {
            "snapshot_id": str(payload["snapshot_id"]),
            "schema_version": payload.get("schema_version") or 1,
            "counts": payload.get("counts") or {},
            "source": source,
            "synced_at": time.time(),
        }
        (tmp / "snapshot.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        root.parent.mkdir(parents=True, exist_ok=True)
        backup = root.with_name(f".{root.name}.bak")
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        had_old = root.exists()
        if had_old:
            root.rename(backup)
        try:
            tmp.rename(root)
        except Exception:
            if had_old and backup.exists() and not root.exists():
                backup.rename(root)
            raise
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        _invalidate_caches(root)
        return meta
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)


def _invalidate_caches(root: Path) -> None:
    """Reset in-process knowledge caches after atomic swap."""
    try:
        from deeptutor.services.knowledge_cards import store as card_store

        card_store._CACHE.update(cards=None, stamp=None, root=None, by_id=None)
    except Exception:  # noqa: BLE001
        pass
    try:
        from deeptutor.services.curriculum_taxonomy import store as tax_store

        tax_store._CACHE.update(root=None, path=None, stamp=None, data=None)
    except Exception:  # noqa: BLE001
        pass
    try:
        from deeptutor.services.knowledge_cards import crosswalk

        crosswalk._CACHE.update(key=None, groups={})
    except Exception:  # noqa: BLE001
        pass
    # Snapshot-backed modules cache by path/mtime; clear them explicitly so a
    # fast swap or restored snapshot cannot serve stale graph/textbook data.
    try:
        from deeptutor.services import curriculum_context

        curriculum_context.CACHE.update(key=None, nodes={}, edges=[])
    except Exception:  # noqa: BLE001
        pass
    try:
        from deeptutor.services import kg_diagnosis

        kg_diagnosis._INDEX_CACHE.update(key=None, points=[], by_id={})
        kg_diagnosis._GRAPH_INDEX_CACHE.update(key=None, nodes={}, edges=[])
    except Exception:  # noqa: BLE001
        pass
    try:
        from deeptutor.services import textbook_structure

        textbook_structure._CACHE.update(key=None, data=None)
    except Exception:  # noqa: BLE001
        pass


def _safe_rel_path(value: Any) -> str:
    raw = str(value or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ValueError(f"invalid snapshot path: {value!r}")
    parts = [part for part in raw.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise ValueError(f"invalid snapshot path: {value!r}")
    return "/".join(parts)


def _record_sync_state(root: Path, **updates: Any) -> None:
    state_path = root.parent / "sync-state.json"
    state = _read_json(state_path)
    if not isinstance(state, dict):
        state = {}
    state.update(updates)
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except OSError:
        pass


def _materialize_v2(
    tmp: Path,
    file_map: dict[str, bytes],
    manifest: dict[str, Any],
    *,
    source: str,
    previous_snapshot_id: str = "",
) -> None:
    """把 v2 文件（含 cards/<subject>.json 聚合）展开成运行时目录并校验。"""
    expanded_cards = 0
    for raw_path, data in file_map.items():
        rel = _safe_rel_path(raw_path)
        target = tmp / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        if rel.startswith("cards/") and rel.endswith(".json") and rel != "cards/index.json":
            try:
                cards = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError(f"invalid cards file {rel}: {exc}") from exc
            if not isinstance(cards, list):
                raise ValueError(f"cards file is not a list: {rel}")
            for card in cards:
                if not isinstance(card, dict):
                    continue
                cid = _safe_name(card.get("id"))
                if not cid:
                    continue
                subject = str(card.get("subject") or "other").strip()
                if not _SAFE_SUBJECT.match(subject):
                    subject = "other"
                subject_dir = tmp / "cards" / subject
                subject_dir.mkdir(parents=True, exist_ok=True)
                (subject_dir / f"{cid}.json").write_text(
                    json.dumps(card, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                expanded_cards += 1

    k12 = _read_json(tmp / "k12" / "index.json")
    if not isinstance(k12, dict) or not isinstance(k12.get("points"), list):
        raise ValueError("snapshot k12/index.json invalid")
    nodes = _read_json(tmp / "kgraph" / "nodes.json")
    edges = _read_json(tmp / "kgraph" / "edges.json")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise ValueError("snapshot kgraph nodes/edges invalid")
    if expanded_cards <= 0:
        raise ValueError("snapshot has no cards")

    meta = {
        "snapshot_id": str(manifest.get("snapshot_id") or ""),
        "schema_version": 2,
        "counts": manifest.get("counts") or {},
        "capabilities": manifest.get("capabilities") or {},
        "files": {
            entry["path"]: {"sha256": entry["sha256"], "bytes": entry.get("bytes")}
            for entry in (manifest.get("files") or [])
            if isinstance(entry, dict) and entry.get("path")
        },
        "previous_snapshot_id": previous_snapshot_id,
        "source": source,
        "synced_at": time.time(),
    }
    (tmp / "snapshot.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


_FS_SWAP_LOCK = threading.RLock()


def _atomic_swap_with_prev(root: Path, tmp: Path, *, keep_previous: bool = False) -> None:
    """原子切换 root；默认保留上一版到 <root>.prev 供 rollback。"""
    with _FS_SWAP_LOCK:
        root.parent.mkdir(parents=True, exist_ok=True)
        prev = root.with_name(root.name + ".prev")
        if not keep_previous:
            if prev.exists():
                shutil.rmtree(prev, ignore_errors=True)
            had_old = root.exists()
            if had_old:
                root.rename(prev)
            try:
                tmp.rename(root)
            except Exception:
                if had_old and prev.exists() and not root.exists():
                    prev.rename(root)
                raise
            return
        # 相同 snapshot_id 的强制重刷：保留既有 prev，只替换 root。
        had_old = root.exists()
        old_tmp = root.with_name(f".{root.name}.old-{uuid.uuid4().hex[:8]}")
        if had_old:
            root.rename(old_tmp)
        try:
            tmp.rename(root)
        except Exception:
            if had_old and old_tmp.exists() and not root.exists():
                old_tmp.rename(root)
            raise
        if old_tmp.exists():
            shutil.rmtree(old_tmp, ignore_errors=True)


async def _fetch_v2_file(
    http: Any,
    base: str,
    entry: dict[str, Any],
    *,
    timeout: float,
) -> bytes:
    path = str(entry.get("path") or "")
    expected_sha = str(entry.get("sha256") or "")
    expected_bytes = entry.get("bytes")
    if not path or not expected_sha:
        raise ValueError("manifest file entry missing path/sha256")
    url = f"{base}/v1/knowledge-snapshot/file?path={quote(path, safe='')}&gzip=1"
    resp = await http.get(url, timeout=timeout)
    if resp.status_code != 200:
        raise RuntimeError(f"snapshot file {path} status {resp.status_code}")
    content = getattr(resp, "content", None)
    if content is None:
        payload = resp.json()
        content = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    headers = getattr(resp, "headers", None) or {}
    raw = bytes(content)
    # httpx transparently decodes a standard Content-Encoding: gzip but leaves
    # the header visible; only decompress when the payload itself is still
    # gzip-framed (magic bytes). Otherwise we would double-decompress.
    if raw[:2] == b"\x1f\x8b":
        data = gzip.decompress(raw)
    else:
        data = raw
    actual_sha = hashlib.sha256(data).hexdigest()
    if actual_sha != expected_sha:
        raise ValueError(f"snapshot file {path} sha256 mismatch")
    if expected_bytes is not None and len(data) != int(expected_bytes):
        raise ValueError(f"snapshot file {path} size mismatch")
    return data


async def _sync_v2(
    http: Any,
    base: str,
    root: Path,
    manifest: dict[str, Any],
    local: dict[str, Any] | None,
    *,
    timeout: float,
    force: bool,
) -> dict[str, Any]:
    local_id = str((local or {}).get("snapshot_id") or "")
    entries = [e for e in (manifest.get("files") or []) if isinstance(e, dict)]
    if not entries:
        raise ValueError("v2 manifest has no files")

    file_map: dict[str, bytes] = {}
    downloaded = 0
    skipped = 0
    for entry in entries:
        path = _safe_rel_path(entry.get("path"))
        expected_sha = str(entry.get("sha256") or "")
        local_abs = root / path
        reused = False
        if not force and local_abs.is_file():
            try:
                local_data = local_abs.read_bytes()
            except OSError:
                local_data = b""
            if local_data and hashlib.sha256(local_data).hexdigest() == expected_sha:
                if entry.get("bytes") is None or len(local_data) == int(entry["bytes"]):
                    file_map[path] = local_data
                    reused = True
        if reused:
            skipped += 1
            continue
        # 云端冷启动/瞬断时单文件读取偶发 ReadTimeout；重试一次再失败才回退旧版，
        # 避免每 60s 轮询因一次抖动长期卡在旧快照。
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                file_map[path] = await _fetch_v2_file(
                    http, base, entry, timeout=timeout
                )
                last_exc = None
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt == 0:
                    await asyncio.sleep(0.4)
        if last_exc is not None:
            raise last_exc
        downloaded += 1

    tmp = root.with_name(f".{root.name}.tmp-{uuid.uuid4().hex[:8]}")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        _materialize_v2(
            tmp,
            file_map,
            manifest,
            source=base,
            previous_snapshot_id=local_id,
        )
        same_snapshot = bool(local_id) and local_id == str(manifest.get("snapshot_id") or "")
        _atomic_swap_with_prev(root, tmp, keep_previous=same_snapshot)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    _invalidate_caches(root)
    meta = _local_snapshot(root) or {}
    now = time.time()
    _record_sync_state(
        root,
        active_snapshot_id=meta.get("snapshot_id") or manifest.get("snapshot_id"),
        active_dir=root.name,
        previous_snapshot_id=local_id,
        last_checked_at=now,
        last_success_at=now,
        last_error=None,
        capabilities=meta.get("capabilities") or manifest.get("capabilities") or {},
        files_downloaded=downloaded,
        files_skipped=skipped,
    )
    return {
        "ok": True,
        "updated": True,
        "snapshot_id": meta.get("snapshot_id") or manifest.get("snapshot_id"),
        "counts": meta.get("counts") or manifest.get("counts") or {},
        "schema_version": 2,
        "capabilities": meta.get("capabilities") or manifest.get("capabilities") or {},
        "synced_at": meta.get("synced_at"),
        "files_downloaded": downloaded,
        "files_skipped": skipped,
        "root": str(root),
    }


def rollback_snapshot(home: str | os.PathLike | None = None) -> dict[str, Any]:
    """回滚到上一版快照（<root>.prev），成功后旧 root 丢弃。"""
    root = synced_root(home)
    prev = root.with_name(root.name + ".prev")
    if not prev.is_dir():
        return {"ok": False, "error": "no-previous-snapshot"}
    tmp = root.with_name(f".{root.name}.rollback-{uuid.uuid4().hex[:8]}")
    try:
        with _FS_SWAP_LOCK:
            if root.exists():
                root.rename(tmp)
            prev.rename(root)
            if tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)
    except Exception as exc:  # noqa: BLE001
        if not root.exists() and tmp.exists():
            tmp.rename(root)
        return {"ok": False, "error": str(exc)}
    _invalidate_caches(root)
    meta = _local_snapshot(root) or {}
    _record_sync_state(
        root,
        active_snapshot_id=meta.get("snapshot_id") or "",
        active_dir=root.name,
        previous_snapshot_id="",
        last_success_at=time.time(),
        last_error=None,
        capabilities=meta.get("capabilities") or {},
    )
    return {
        "ok": True,
        "updated": True,
        "snapshot_id": meta.get("snapshot_id") or "",
        "counts": meta.get("counts") or {},
        "root": str(root),
    }


_SYNC_LOCK: asyncio.Lock | None = None


def _sync_lock() -> asyncio.Lock:
    global _SYNC_LOCK
    if _SYNC_LOCK is None:
        _SYNC_LOCK = asyncio.Lock()
    return _SYNC_LOCK


async def sync_from_cloud(
    *,
    base_url: str | None = None,
    timeout: float = 30.0,
    force: bool = False,
    home: str | os.PathLike | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Fetch latest snapshot metadata; download and swap only if changed."""
    async with _sync_lock():
        return await _sync_from_cloud_locked(
            base_url=base_url,
            timeout=timeout,
            force=force,
            home=home,
            client=client,
        )


async def _sync_from_cloud_locked(
    *,
    base_url: str | None = None,
    timeout: float = 30.0,
    force: bool = False,
    home: str | os.PathLike | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    from deeptutor.services.feature_flags import feature_enabled

    root = synced_root(home)
    local = _local_snapshot(root)
    local_id = str((local or {}).get("snapshot_id") or "")
    if not str(base_url or "").strip() and not feature_enabled("cloud_courseware_share"):
        return {
            "ok": False,
            "disabled": True,
            "error": "cloud-courseware-share-disabled",
            "snapshot_id": local_id,
            "mode": "local-only",
            "root": str(root),
        }
    base = cloud_service_base(base_url)
    if not base:
        return {"ok": False, "error": "cloud-not-configured", "snapshot_id": local_id}
    own_client = client is None
    http = client
    try:
        if http is None:
            import httpx

            http = httpx.AsyncClient(timeout=timeout)
        meta_resp = await http.get(f"{base}/v1/knowledge-snapshot/meta", timeout=min(timeout, 8.0))
        if meta_resp.status_code == 200:
            meta = meta_resp.json()
            remote_id = str((meta or {}).get("snapshot_id") or "")
            meta_is_v2 = (
                isinstance(meta, dict)
                and isinstance(meta.get("files"), list)
                and int(meta.get("schema_version") or 0) >= 2
            )
            local_schema = int((local or {}).get("schema_version") or 0)
            # A v1 payload that previously synced must still migrate to the v2
            # manifest even when servers reuse the v1 snapshot id.
            if not force and remote_id and remote_id == local_id and not (
                meta_is_v2 and local_schema < 2
            ):
                now = time.time()
                _record_sync_state(
                    root,
                    active_snapshot_id=local_id,
                    last_checked_at=now,
                    last_success_at=now,
                    last_error=None,
                )
                return {
                    "ok": True,
                    "updated": False,
                    "snapshot_id": local_id,
                    "counts": (local or {}).get("counts") or (meta or {}).get("counts") or {},
                    "schema_version": (local or {}).get("schema_version"),
                    "capabilities": (local or {}).get("capabilities") or (meta or {}).get("capabilities") or {},
                    "root": str(root),
                }
            if meta_is_v2:
                return await _sync_v2(
                    http, base, root, meta, local, timeout=timeout, force=force
                )
        full_resp = await http.get(f"{base}/v1/knowledge-snapshot", timeout=timeout)
        if full_resp.status_code != 200:
            _record_sync_state(
                root,
                last_checked_at=time.time(),
                last_error=f"cloud status {full_resp.status_code}",
                active_snapshot_id=local_id,
            )
            return {
                "ok": False,
                "error": f"cloud status {full_resp.status_code}",
                "snapshot_id": local_id,
            }
        payload = full_resp.json()
        meta = _write_snapshot(root, payload, base)
        now = time.time()
        _record_sync_state(
            root,
            active_snapshot_id=meta.get("snapshot_id") or "",
            active_dir=root.name,
            last_checked_at=now,
            last_success_at=now,
            last_error=None,
            capabilities=meta.get("capabilities") or {},
        )
        return {
            "ok": True,
            "updated": True,
            "snapshot_id": meta["snapshot_id"],
            "counts": meta.get("counts") or {},
            "schema_version": meta.get("schema_version"),
            "synced_at": meta.get("synced_at"),
            "root": str(root),
        }
    except Exception as exc:  # noqa: BLE001 — local knowledge must remain usable
        detail = str(exc) or type(exc).__name__
        logger.warning("knowledge snapshot sync failed: %s: %s", type(exc).__name__, detail)
        _record_sync_state(
            root,
            last_checked_at=time.time(),
            last_error=detail,
            active_snapshot_id=local_id,
        )
        return {"ok": False, "error": detail, "snapshot_id": local_id}
    finally:
        if own_client and http is not None:
            try:
                await http.aclose()
            except Exception:  # noqa: BLE001
                pass


__all__ = ["synced_root", "sync_status", "sync_from_cloud", "rollback_snapshot"]
