"""Multi-field BM25-style card retrieval with option-aware multi-concept search.

Deterministic standard-library baseline for question → card retrieval. Cards
are indexed on title/chapter/key_points/definition with IDF-weighted CJK
bigrams + formula tokens; option-valued questions are searched per option and
returned as both primary/related matches and option-level matches. Curated
concept hints (when present) act as high-precision anchors on top of retrieval,
never as a replacement for the general index.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from typing import Any

from deeptutor.services.knowledge_cards.store import list_cards

_SUBSCRIPT = str.maketrans({
    "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5",
    "₆": "6", "₇": "7", "₈": "8", "₉": "9",
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5",
    "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
    "⁺": "+", "⁻": "-", "→": "->", "⇌": "=", "＝": "=",
    "（": "(", "）": ")", "，": ",", "。": ".", "；": ";", "：": ":",
})

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_FORMULA_RE = re.compile(r"(?:[A-Z][a-z]?\d*){2,}|[A-Z][a-z]?\d+")
_WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9]{1,}")
_OPTION_RE = re.compile(r"(?:(?<=\s)|^)([A-D])\s*[.．、:：]\s*", re.M)

_K1 = 1.5
_B = 0.75
_INDEX_CACHE: dict[str, Any] = {"cards": None, "index": None}

#: Single-character domain terms that carry signal (醇/醛/酚/铁/...).
_SINGLE_TERMS = frozenset(
    "醇醛酮酚醚酯酸碱盐苯烃铁铜钠氯氧氢氮硫碳硅力电光声热磁波酶"
    "细胞膜核基因粒线粒体植物动物细菌真菌病毒溶液分子原子离子键"
    "反应氧化还原平衡速度动量能量电路磁电路透镜"
)

#: Generic instruction bigrams that add noise when present in both query and card.
_STOP_TOKENS = frozenset({
    "b:下列", "b:列说", "b:说法", "b:法正", "b:正确", "b:确是", "b:的是",
    "b:错误", "b:误的", "b:有关", "b:无关", "b:关于", "b:叙述", "b:选项",
    "b:符合", "b:题目", "b:题意", "b:要求", "b:中的", "b:中正", "b:中错",
    "b:不正", "b:不正", "b:质量", "b:物质", "b:质的", "b:性质", "b:质的",
    "b:可以", "b:用于", "b:具有", "b:的是", "b:中的", "b:中的",
})


def normalize_text(text: Any) -> str:
    t = unicodedata.normalize("NFKC", str(text or ""))
    return t.translate(_SUBSCRIPT)


def _compact(text: Any) -> str:
    return re.sub(r"\s+", "", normalize_text(text))


def token_weights(text: Any, *, query: bool = False) -> dict[str, float]:
    norm = normalize_text(text)
    out: dict[str, float] = {}

    def add(tok: str, weight: float) -> None:
        if tok in _STOP_TOKENS:
            return
        out[tok] = out.get(tok, 0.0) + weight

    upper = norm.upper()
    for m in _FORMULA_RE.finditer(upper):
        add("f:" + m.group(0).lower(), 2.5 if query else 1.0)
    for m in _WORD_RE.finditer(norm):
        word = m.group(0).lower()
        if len(word) >= 2:
            add("w:" + word, 0.8 if query else 1.0)
    for run in _CJK_RE.findall(norm):
        for ch in run:
            if ch in _SINGLE_TERMS:
                add("u:" + ch, 0.9 if query else 0.5)
        for i in range(len(run) - 1):
            add("b:" + run[i : i + 2], 1.0)
    return out


def split_options(text: str) -> tuple[str, dict[str, str]]:
    raw = str(text or "").strip()
    matches = list(_OPTION_RE.finditer(raw))
    if len(matches) < 2:
        return raw, {}
    picked: list[re.Match[str]] = []
    for m in matches:
        letter = m.group(1)
        if not picked or ord(letter) == ord(picked[-1].group(1)) + 1:
            picked.append(m)
    if len(picked) < 2:
        return raw, {}
    stem = raw[: picked[0].start()].strip(" \t\r\n，,；;：:")
    options: dict[str, str] = {}
    for i, m in enumerate(picked):
        end = picked[i + 1].start() if i + 1 < len(picked) else len(raw)
        body = raw[m.end() : end].strip(" \t\r\n，,；;")
        if body:
            options[m.group(1)] = body
    return stem, options


def _field_tokens(card: dict[str, Any]) -> dict[str, float]:
    fields: list[tuple[str, float]] = [
        (str(card.get("title") or ""), 6.0),
        (str(card.get("chapter") or ""), 0.8),
    ]
    for item in card.get("aliases") or []:
        fields.append((str(item or ""), 4.0))
    for item in card.get("key_points") or []:
        fields.append((str(item or ""), 1.3))
    fields.append((str(card.get("definition") or ""), 0.5))
    combined: dict[str, float] = {}
    for text, field_weight in fields:
        if not text.strip():
            continue
        for tok, weight in token_weights(text).items():
            combined[tok] = combined.get(tok, 0.0) + field_weight * weight
    return combined


def _build_index(cards: list[dict[str, Any]]) -> dict[str, Any]:
    postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
    doc_len: list[float] = []
    titles: list[str] = []
    subjects: list[str] = []
    for idx, card in enumerate(cards):
        tf = _field_tokens(card)
        dl = sum(tf.values())
        doc_len.append(dl)
        titles.append(_compact(card.get("title") or ""))
        subjects.append(str(card.get("subject") or ""))
        for tok, weight in tf.items():
            postings[tok].append((idx, float(weight)))
    n = max(1, len(cards))
    avgdl = (sum(doc_len) / n) if n else 1.0
    idf = {
        tok: math.log((n + 1.0) / (len(rows) + 1.0)) + 1.0
        for tok, rows in postings.items()
    }
    return {
        "cards": cards,
        "postings": postings,
        "idf": idf,
        "doc_len": doc_len,
        "avgdl": avgdl,
        "titles": titles,
        "subjects": subjects,
    }


def _index_for(cards: list[dict[str, Any]]) -> dict[str, Any]:
    if _INDEX_CACHE.get("cards") is cards and _INDEX_CACHE.get("index") is not None:
        return _INDEX_CACHE["index"]
    index = _build_index(cards)
    _INDEX_CACHE["cards"] = cards
    _INDEX_CACHE["index"] = index
    return index


def _score_query(
    query: str,
    index: dict[str, Any],
    allowed: set[int] | None = None,
) -> dict[int, float]:
    tokens = token_weights(query, query=True)
    scores: dict[int, float] = defaultdict(float)
    postings = index["postings"]
    idf = index["idf"]
    doc_len = index["doc_len"]
    avgdl = max(1e-6, index["avgdl"])
    for tok, qweight in tokens.items():
        rows = postings.get(tok)
        if not rows:
            continue
        w_idf = idf.get(tok, 1.0)
        for idx, tf in rows:
            if allowed is not None and idx not in allowed:
                continue
            denom = tf + _K1 * (1.0 - _B + _B * doc_len[idx] / avgdl)
            scores[idx] += qweight * w_idf * (tf * (_K1 + 1.0)) / max(1e-6, denom)
    qn = _compact(query)
    for idx, title in enumerate(index["titles"]):
        if allowed is not None and idx not in allowed:
            continue
        if len(title) >= 3 and title in qn:
            scores[idx] += 20.0 + min(20.0, len(title) * 0.5)
    return scores


def _hint_boost(
    query: str,
    index: dict[str, Any],
    allowed: set[int] | None,
) -> dict[int, float]:
    """High-precision concept anchors from curated chemistry topic hints."""
    try:
        from deeptutor.services.knowledge_cards.match import (
            _detect_chemistry_hint,
            detect_subject,
        )
    except Exception:
        return {}
    if detect_subject(query) != "chemistry":
        return {}
    hint = _detect_chemistry_hint(query)
    if hint is None:
        return {}
    verified = [
        idx for idx, card in enumerate(index["cards"])
        if (allowed is None or idx in allowed)
        and hint["verify"].search(str(card.get("title") or ""))
    ]
    if not verified:
        return {}
    limited = set(verified)
    hint_scores = _score_query(hint["hint"], index, limited)
    if not hint_scores:
        hint_scores = {idx: 1.0 for idx in verified}
    best = max(hint_scores.values())
    return {idx: (score ** 1.5) for idx, score in hint_scores.items()}


def _score_with_hints(
    query: str,
    index: dict[str, Any],
    allowed: set[int] | None,
) -> dict[int, float]:
    scores = _score_query(query, index, allowed)
    for idx, bonus in _hint_boost(query, index, allowed).items():
        scores[idx] = scores.get(idx, 0.0) + bonus
    return scores


def _rank_dict(
    scores: dict[int, float],
    index: dict[str, Any],
    top_k: int,
    min_score: float = 0.0,
) -> list[tuple[dict[str, Any], float]]:
    cards = index["cards"]
    ranked = sorted(
        ((idx, score) for idx, score in scores.items() if score >= min_score),
        key=lambda item: (-item[1], item[0]),
    )
    return [(cards[idx], float(score)) for idx, score in ranked[: max(1, top_k)]]


def _subject_filter(cards: list[dict[str, Any]], query: str, explicit: str = "") -> set[int] | None:
    subject = str(explicit or "").strip()
    if not subject:
        try:
            from deeptutor.services.knowledge_cards.match import detect_subject
            subject = detect_subject(query)
        except Exception:
            subject = ""
    if not subject:
        return None
    allowed = {i for i, card in enumerate(cards) if str(card.get("subject") or "") == subject}
    return allowed or None


def search_cards_detailed(
    query: str,
    cards: list[dict[str, Any]] | None = None,
    top_k: int = 5,
    subject: str = "",
) -> dict[str, Any]:
    """Return primary matches plus per-option retrieval for multi-option questions."""
    if cards is None:
        cards = list_cards()
    if not cards:
        return {"matches": [], "option_matches": {}, "related": [], "primary": None}
    index = _index_for(cards)
    allowed = _subject_filter(cards, query, subject)
    full_scores = _score_with_hints(query, index, allowed)
    stem, options = split_options(query)
    option_matches: dict[str, list[tuple[dict[str, Any], float]]] = {}
    if options:
        for opt, text in options.items():
            opt_query = text
            opt_scores = _score_with_hints(opt_query, index, allowed)
            option_matches[opt] = _rank_dict(opt_scores, index, top_k=3)
        # Primary ranking blends full-question evidence with per-option evidence.
        # Use max option score per card (not sum) so a card matching several
        # noisy options does not dominate; cards in any option surface in related.
        for opt_scores in (
            _score_with_hints(text, index, allowed) for text in options.values()
        ):
            for idx, score in opt_scores.items():
                full_scores[idx] = full_scores.get(idx, 0.0) + score * 0.25
    matches = _rank_dict(full_scores, index, top_k=max(5, top_k))
    seen: set[str] = {str((c or {}).get("id") or "") for c, _ in matches[: max(1, top_k)]}
    related: list[dict[str, Any]] = []
    for rows in option_matches.values():
        for card, _score in rows[:2]:
            cid = str(card.get("id") or "")
            if cid and cid not in seen:
                seen.add(cid)
                related.append(card)
    return {
        "primary": matches[0][0] if matches else None,
        "matches": matches,
        "option_matches": option_matches,
        "related": related,
    }


def search_cards(
    query: str,
    cards: list[dict[str, Any]] | None = None,
    top_k: int = 5,
    subject: str = "",
) -> list[tuple[dict[str, Any], float]]:
    detail = search_cards_detailed(query, cards=cards, top_k=top_k, subject=subject)
    return detail["matches"][: max(1, top_k)]


def card_option_matches_payload(detail: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    return {
        opt: [
            {"score": round(float(score), 2), "card": card}
            for card, score in rows
        ]
        for opt, rows in (detail.get("option_matches") or {}).items()
    }


__all__ = [
    "normalize_text",
    "split_options",
    "search_cards",
    "search_cards_detailed",
    "card_option_matches_payload",
]
