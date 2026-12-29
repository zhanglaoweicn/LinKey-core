"""Deterministic question/title → curriculum topic matching.

Zero-token, local bigram overlap with title/chapter weighted twice. Mirrors the
knowledge-card matcher's safety posture: refuse short/pure-symbol input and
require the best hit to beat the runner-up unless they share a subject+domain
family. Runtime callers use this only as a bounded supplement, never as an
authoritative answer key.
"""

from __future__ import annotations

import re
from typing import Any

from deeptutor.services.curriculum_taxonomy.store import list_topics

_NOISE = re.compile(r"[\s\d\u3000-\u303F!-/:-@\[-`{-~，。；：？！（）《》“”‘’、·…—]+")
_MIN_SCORE = 5
_DOMINANCE = 1.35


def _bigrams(text: str) -> set[str]:
    chars = _NOISE.sub("", text)
    if len(chars) < 2:
        return set()
    return {chars[i : i + 2] for i in range(len(chars) - 1)}


def _topic_vocab(topic: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Return (weak-vocab, strong-vocab).

    Strong = name+chapter (weighted 2x); weak = description+criteria (1x).
    Domain is deliberately not strong: sharing “图形与几何” says almost
    nothing about which specific concept is being asked.
    """
    strong = " ".join(
        str(topic.get(k) or "") for k in ("name", "chapter")
    )
    weak = " ".join(
        [
            str(topic.get("description") or ""),
            " ".join(str(x) for x in (topic.get("mastery_criteria") or []) if str(x)),
        ]
    )
    return _bigrams(weak), _bigrams(strong)


_VOCAB_CACHE: dict[tuple[int, int, int], list[tuple[dict[str, Any], set[str], set[str]]]] = {}


def _vocab(topics: list[dict[str, Any]]) -> list[tuple[dict[str, Any], set[str], set[str]]]:
    # Store returns a fresh list wrapper around cached dict objects; key on
    # the underlying dict identity so repeated calls reuse the built vocab.
    key = (len(topics), id(topics[0]) if topics else 0, id(topics[-1]) if topics else 0)
    cached = _VOCAB_CACHE.get(key)  # type: ignore[arg-type]
    if cached is not None:
        return cached
    rows = [(t, *_topic_vocab(t)) for t in topics]
    # Bound cache so repeated temporary stores in tests do not grow unboundedly.
    if len(_VOCAB_CACHE) > 8:
        _VOCAB_CACHE.clear()
    _VOCAB_CACHE[key] = rows  # type: ignore[index]
    return rows


def match_topic(
    text: str,
    *,
    subject: str | None = None,
    top_k: int = 1,
    min_score: int | None = None,
) -> list[tuple[dict[str, Any], float]]:
    """Return ``[(topic, score), ...]``; empty when no confident match."""
    raw = str(text or "").strip()
    if len(_NOISE.sub("", raw)) < 4:
        return []
    q_big = _bigrams(raw)
    if not q_big:
        return []
    topics = list_topics()
    if subject:
        subj = str(subject).strip().lower()
        topics = [t for t in topics if str(t.get("subject") or "").lower() == subj]
    if not topics:
        return []
    if min_score is None:
        min_score = max(4, min(_MIN_SCORE, len(q_big) // 4))
    raw_compact = _NOISE.sub("", raw)
    scored: list[tuple[float, dict[str, Any]]] = []
    for idx, (topic, weak, strong) in enumerate(_vocab(topics)):
        if not weak and not strong:
            continue
        score = len(q_big & weak) + 2 * len(q_big & strong)
        name = str(topic.get("name") or "").strip()
        # An explicit topic name in the question is a much stronger signal
        # than incidental generic bigrams (e.g. “直角三角形”“二次函数”).
        if name and len(name) >= 2 and name in raw_compact:
            score += 8 + len(name)
        if score > 0:
            scored.append((score * 1000 - idx, topic))
    if not scored:
        return []
    scored.sort(key=lambda x: -x[0])
    best_raw, best_topic = scored[0]
    best = best_raw / 1000
    second_raw = scored[1][0] if len(scored) > 1 else 0.0
    if best < min_score:
        return []
    if second_raw > 0:
        second = second_raw / 1000
        if best < second * _DOMINANCE:
            return []
    out: list[tuple[dict[str, Any], float]] = [(best_topic, best)]
    for raw_score, topic in scored[1:]:
        score = raw_score / 1000
        if score < min_score:
            break
        out.append((topic, score))
        if len(out) >= max(1, top_k):
            break
    return out


__all__ = ["match_topic"]
