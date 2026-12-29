"""Small in-process idempotency cache for costly POST endpoints.

A retry (double click / flaky network / client resend) that carries the same
``request_id`` gets the original JSON response instead of paying for a second
LLM grading / creating duplicate evidence. Bounded + TTL; losses on restart
are acceptable because the cache only prevents duplicate work within a session.
"""

from __future__ import annotations

import threading
import time
from typing import Any

DEFAULT_TTL_S = 30 * 60
MAX_ENTRIES = 512

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Any]] = {}


def _key(scope: str, owner: str, request_id: str) -> str:
    return f"{scope}\x1f{owner}\x1f{request_id}"


def get_cached(
    scope: str,
    owner: str,
    request_id: str,
    *,
    ttl_s: float = DEFAULT_TTL_S,
) -> Any | None:
    rid = str(request_id or "").strip()
    if not rid:
        return None
    now = time.time()
    key = _key(str(scope), str(owner or "default"), rid)
    with _LOCK:
        entry = _CACHE.get(key)
        if entry is None:
            return None
        saved_at, value = entry
        if now - saved_at > ttl_s:
            _CACHE.pop(key, None)
            return None
        return value


def put_cached(
    scope: str,
    owner: str,
    request_id: str,
    value: Any,
    *,
    ttl_s: float = DEFAULT_TTL_S,
) -> None:
    rid = str(request_id or "").strip()
    if not rid:
        return
    now = time.time()
    key = _key(str(scope), str(owner or "default"), rid)
    with _LOCK:
        if key not in _CACHE and len(_CACHE) >= MAX_ENTRIES:
            # Drop expired entries first, then the oldest.
            expired = [
                k for k, (saved_at, _) in _CACHE.items() if now - saved_at > ttl_s
            ]
            for k in expired:
                _CACHE.pop(k, None)
            if len(_CACHE) >= MAX_ENTRIES:
                oldest = min(_CACHE.items(), key=lambda kv: kv[1][0])[0]
                _CACHE.pop(oldest, None)
        _CACHE[key] = (now, value)


def clear() -> None:
    with _LOCK:
        _CACHE.clear()


__all__ = ["DEFAULT_TTL_S", "MAX_ENTRIES", "clear", "get_cached", "put_cached"]
