"""Idempotency cache: scoped keys, TTL expiry, oldest-eviction bound."""

from __future__ import annotations

from deeptutor.services import idempotency


def test_same_request_id_returns_cached_value_and_isolates_scope_owner() -> None:
    idempotency.clear()
    idempotency.put_cached("homework_grade", "kid-1", "req-1", {"ok": True, "v": 1})
    assert idempotency.get_cached("homework_grade", "kid-1", "req-1") == {"ok": True, "v": 1}
    assert idempotency.get_cached("homework_grade", "kid-2", "req-1") is None
    assert idempotency.get_cached("other", "kid-1", "req-1") is None
    assert idempotency.get_cached("homework_grade", "kid-1", "") is None


def test_ttl_expires_entries(monkeypatch) -> None:
    idempotency.clear()
    idempotency.put_cached("scope", "owner", "req-ttl", {"ok": True}, ttl_s=10)
    now = 1000.0
    monkeypatch.setattr(idempotency.time, "time", lambda: now)
    # saved_at was written with the real clock; re-put under the frozen clock.
    idempotency.put_cached("scope", "owner", "req-ttl", {"ok": True}, ttl_s=10)
    assert idempotency.get_cached("scope", "owner", "req-ttl", ttl_s=10) == {"ok": True}
    monkeypatch.setattr(idempotency.time, "time", lambda: now + 11)
    assert idempotency.get_cached("scope", "owner", "req-ttl", ttl_s=10) is None


def test_cache_is_bounded() -> None:
    idempotency.clear()
    old_max = idempotency.MAX_ENTRIES
    try:
        idempotency.MAX_ENTRIES = 2
        idempotency.put_cached("s", "o", "a", 1)
        idempotency.put_cached("s", "o", "b", 2)
        idempotency.put_cached("s", "o", "c", 3)
        assert idempotency.get_cached("s", "o", "a") is None
        assert idempotency.get_cached("s", "o", "b") == 2
        assert idempotency.get_cached("s", "o", "c") == 3
    finally:
        idempotency.MAX_ENTRIES = old_max
        idempotency.clear()
