"""Optional retrieval post-processing for the LlamaIndex pipeline."""

from __future__ import annotations

from collections.abc import Sequence
import re
from typing import Any

_TOKEN_PATTERN = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_PATTERN.findall((text or "").casefold()))


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    union = len(left | right)
    return len(left & right) / union if union else 0.0


def _normalized_scores(nodes: Sequence[Any]) -> list[float]:
    raw: list[float] = []
    for node in nodes:
        score = getattr(node, "score", None)
        try:
            raw.append(float(score) if score is not None else 0.0)
        except (TypeError, ValueError):
            raw.append(0.0)
    low = min(raw) if raw else 0.0
    high = max(raw) if raw else 0.0
    if high <= low:
        return [1.0 if high == low else 0.0 for _ in raw]
    span = high - low
    return [(value - low) / span for value in raw]


def select_mmr(
    nodes: Sequence[Any],
    *,
    top_k: int,
    lambda_mult: float,
) -> list[Any]:
    """Select up to ``top_k`` nodes with maximal marginal relevance.

    ``lambda_mult`` weights relevance (1.0 = pure relevance, 0.0 = pure
    diversity). Scores are min-max normalized per candidate pool so vector,
    BM25 and cross-encoder scales behave consistently. Ties keep the original
    order, making the result deterministic.
    """
    requested = max(1, int(top_k))
    candidates = [
        node
        for node in nodes
        if getattr(getattr(node, "node", None), "text", None)
        or getattr(getattr(node, "node", None), "get_content", None)
    ]
    if len(candidates) <= requested or lambda_mult >= 1.0:
        return list(nodes[:requested])

    lambda_value = max(0.0, min(1.0, float(lambda_mult)))
    scores = _normalized_scores(candidates)
    token_sets: list[set[str]] = []
    for node in candidates:
        inner = getattr(node, "node", None)
        text = ""
        if inner is not None:
            get_content = getattr(inner, "get_content", None)
            if callable(get_content):
                text = str(get_content())
            else:
                text = str(getattr(inner, "text", "") or "")
        token_sets.append(_tokens(text))

    remaining = list(range(len(candidates)))
    selected: list[int] = []
    max_redundancy = [0.0] * len(candidates)
    while remaining and len(selected) < requested:
        best_index = remaining[0]
        best_value = float("-inf")
        for index in remaining:
            diversity_penalty = (1.0 - lambda_value) * max_redundancy[index]
            value = lambda_value * scores[index] - diversity_penalty
            if value > best_value:
                best_value = value
                best_index = index
        selected.append(best_index)
        remaining.remove(best_index)
        chosen_tokens = token_sets[best_index]
        for index in remaining:
            similarity = _jaccard(token_sets[index], chosen_tokens)
            if similarity > max_redundancy[index]:
                max_redundancy[index] = similarity
    return [candidates[index] for index in selected]


__all__ = ["select_mmr"]
