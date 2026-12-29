"""Turn-local learner library policy. No query text or learner IDs in metrics."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

# None is a general DeepTutor turn. An empty tuple denies all student RAG.
scope = ContextVar("student_library", default=None)
teaching = ContextVar("student_material_profile", default=None)
log = logging.getLogger(__name__)


def metric(event, **numbers):
    log.info("student_kb event=%s %s", event, numbers)


def versions(folder):
    for path in folder.glob("version-*"):
        if not (path / "docstore.json").is_file() or not (path / "index_store.json").is_file():
            continue
        meta = json.loads((path / "meta.json").read_text("utf-8"))
        if meta.get("state") == "published" and meta.get("readiness_verified", True):
            yield path


def ready(folder):
    try:
        meta = json.loads((folder / "metadata.json").read_text("utf-8"))
        if meta.get("needs_reindex") or meta.get("indexing_state", "completed") != "completed":
            return False
        if meta.get("last_indexed_action") == "create" and meta.get("last_indexed_count") == 0:
            return False
        if not any(p.is_file() and p.stat().st_size for p in (folder / "raw").rglob("*")):
            return False
        if meta.get("rag_provider", "llamaindex") != "llamaindex":
            from deeptutor.services.rag.index_probe import has_ready_provider_index
            return has_ready_provider_index(folder, meta["rag_provider"])
        return any(versions(folder))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def select(root, child):
    from deeptutor.services import profiles

    profile = profiles.get(profiles.resolve(child))
    name = str((profile or {}).get("kb_name") or "").strip()
    if not name or Path(name).name != name or name in {".", ".."} or ":" in name:
        return ()
    folder = (root / name).resolve()
    if folder.parent != root.resolve() or folder.name != name or not ready(folder):
        return ()
    return (name, folder)


@lru_cache(maxsize=256)
def digest(path, size, mtime, ctime):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def valid(folder, row):
    key = row.get("document_key") or row.get("file_name") or row.get("source")
    if not key or not isinstance(key, str):
        return False
    raw = (folder / "raw").resolve()
    path = (raw / key).resolve()
    if raw.parent != folder.resolve() or not path.is_relative_to(raw) or not path.is_file():
        return False
    stat = path.stat()
    expected = row.get("source_digest")
    if not expected:
        # Legacy uploads predate per-passage identity. Only trust an indexed hash.
        key = path.relative_to(raw).as_posix()
        metadata = json.loads((folder / "metadata.json").read_text("utf-8"))
        expected = (metadata.get("file_hashes") or {}).get(key)
        if expected:
            row.update(document_key=key, source_digest=expected)
    if not expected or digest(path, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns) != expected:
        return False
    page = row.get("page")
    if row.get("page_index") is not None and (not page or not str(page).isdigit() or row.get("page_label")):
        page = row["page"] = int(row["page_index"]) + 1
    if row.get("page_count") and page and int(page) > int(row["page_count"]):
        return False
    if page == "":
        page = None
    if page is not None and (not str(page).isdigit() or int(page) < 1):
        return False
    if page is not None and row.get("page_index") is not None:
        return int(page) == int(row["page_index"]) + 1
    return True


def cache_valid(binding, meta):
    name, folder = binding
    citations = meta.get("citations")
    return bool(citations and ready(folder) and all(
        isinstance(row, dict) and row.get("kb_name") == name and valid(folder, row)
        for row in citations
    ))


def clean(folder, result, query=""):
    rows = result.get("sources") or []
    if not ready(folder) or not rows:
        return {"sources": [], "error_type": "unverified_source"}
    verified = [r for r in rows if valid(folder, r)]
    if teaching.get() and verified:
        from deeptutor.services.material_links import select_sources
        profile, subject = teaching.get()
        verified = select_sources(folder, verified, query, profile, subject)
        if not verified:
            metric("filtered")
            return {"sources": [], "answer": ""}
    if not verified:
        return {"sources": [], "error_type": "unverified_source"}
    if verified != rows:
        # Aggregated answer may contain passages from a removed source.
        return {"sources": verified, "answer": "\n".join(
            str(r.get("evidence_text") or r.get("content") or "") for r in verified)}
    return result


def local_search(folder, query):
    """Bounded offline keyword recovery using the published BM25 corpus."""
    terms = set(re.findall(r"[a-z0-9]+|[一-鿿]{2}", query.lower()))
    indexes = list(versions(folder))
    if not terms or len(indexes) != 1:
        return {}
    corpus = indexes[0] / "bm25_retriever" / "corpus.jsonl"
    hits = []
    start = time.monotonic()
    with corpus.open(encoding="utf-8") as stream:
        for i, line in enumerate(stream):
            if i >= 3000 or time.monotonic() - start > .35:
                break
            row = json.loads(line)
            text = json.loads(row["_node_content"]).get("text", "")[:2000]
            lower = text.lower()
            score = sum(term in lower for term in terms)
            if score >= min(2, len(terms)) and valid(folder, row):
                source = {k: row.get(k) for k in ("document_key", "source_digest", "page", "page_index")}
                source.update(type="rag", kb_name=folder.name, title=row["document_key"],
                              content=text[:650], chunk_id=row.get("node_id"))
                hits.append((score, source))
    rows = [item for _, item in sorted(hits, key=lambda x: -x[0])[:4]]
    return {"sources": rows, "answer": "\n".join(r["content"] for r in rows)}


async def search(binding, query, call, timeout=2.0, *, allow_fallback=True):
    _, folder = binding
    start = time.monotonic()
    metric("trigger")
    try:
        try:
            result = await asyncio.wait_for(call(), timeout)
            if result.get("needs_reindex"):
                metric("stale")
                return {"sources": [], "error_type": "needs_reindex"}
            if result.get("error_type"):
                raise RuntimeError
        except Exception as exc:
            metric("timeout" if isinstance(exc, TimeoutError) else "failure")
            if not allow_fallback:
                return {"sources": [], "error_type": "scoped_search_failed"}
            result = await asyncio.wait_for(asyncio.to_thread(local_search, folder, query), .5)
            metric("fallback")
        result = await asyncio.wait_for(asyncio.to_thread(clean, folder, result, query), .4)
        metric("hit" if result.get("sources") else "miss", count=len(result.get("sources", [])))
        return result
    except Exception:
        metric("unavailable")
        return {"sources": [], "error_type": "unavailable"}
    finally:
        metric("elapsed", ms=round((time.monotonic() - start) * 1000))


def record_citations(events, content):
    """Explicit source markers only. Never infer use from a retrieval hit."""
    ids = set()
    for event in events:
        if not isinstance(event, dict) or event.get("type") != "sources":
            continue
        data = event.get("metadata") or {}
        if not isinstance(data, dict) or not isinstance(data.get("sources"), list):
            continue
        for item in data["sources"]:
            if isinstance(item, dict) and item.get("source_id"):
                ids.add(str(item["source_id"]))
    metric("explicit_citations", available=len(ids),
           cited=sum(f"[{sid}]" in str(content) for sid in ids))
