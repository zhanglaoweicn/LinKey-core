"""Probability-tree visualizer payload validation (animation line, 2026-11-24).

The model declares events, probabilities and leaf outcomes; the renderer owns
the layout. This gate keeps a runaway tree from reaching the canvas: depth ≤ 4,
at most 40 nodes, and at least two leaves (a one-branch "tree" is not a tree).
"""

from __future__ import annotations

import json
import math
from typing import Any

MAX_BRANCHES = 4
MAX_DEPTH = 4
MAX_NODES = 40
MAX_STR = 60


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _clean_node(raw: Any, depth: int, counter: list[int]) -> tuple[bool, Any, str]:
    if not isinstance(raw, dict):
        return False, None, "each branch must be an object"
    label = str(raw.get("label") or "").strip()
    if not label or len(label) > 20:
        return False, None, "branch.label must be a non-empty string of at most 20 characters"
    counter[0] += 1
    if counter[0] > MAX_NODES:
        return False, None, f"tree has more than {MAX_NODES} nodes"

    item: dict[str, Any] = {"label": label}
    probability = raw.get("probability")
    if probability is not None:
        if isinstance(probability, str):
            if len(probability) > 16:
                return False, None, "branch.probability string is too long"
            item["probability"] = probability
        elif _finite(probability):
            item["probability"] = float(probability)
        else:
            return False, None, "branch.probability must be a string or a finite number"
    outcome = raw.get("outcome")
    if outcome is not None:
        if not isinstance(outcome, str) or len(outcome) > 20:
            return False, None, "branch.outcome must be a string of at most 20 characters"
        item["outcome"] = outcome

    children = raw.get("children")
    if children is not None:
        if not isinstance(children, list) or len(children) > MAX_BRANCHES:
            return False, None, f"branch.children must be an array of at most {MAX_BRANCHES} items"
        if depth + 1 > MAX_DEPTH:
            return False, None, f"tree depth must be at most {MAX_DEPTH}"
        cleaned = []
        for child in children:
            ok, value, error = _clean_node(child, depth + 1, counter)
            if not ok:
                return False, None, error
            cleaned.append(value)
        item["children"] = cleaned
    return True, item, ""


def _leaf_count(node: dict[str, Any]) -> int:
    children = node.get("children")
    if not children:
        return 1
    return sum(_leaf_count(child) for child in children)


def validate_tree_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "tree":
        return False, None, 'payload.kind must be "tree"'

    branches = data.get("branches")
    if not isinstance(branches, list) or not (1 <= len(branches) <= MAX_BRANCHES):
        return False, None, f"branches must be an array of 1..{MAX_BRANCHES} items"

    counter = [0]
    cleaned = []
    for branch in branches:
        ok, value, error = _clean_node(branch, 1, counter)
        if not ok:
            return False, None, error
        cleaned.append(value)

    leaves = sum(_leaf_count(branch) for branch in cleaned)
    if leaves < 2:
        return False, None, "the tree needs at least two leaf outcomes"

    levels = data.get("levels")
    if levels is not None:
        if not isinstance(levels, list) or len(levels) > MAX_DEPTH or any(
            not isinstance(item, str) or len(item) > 12 for item in levels
        ):
            return False, None, f"levels must be at most {MAX_DEPTH} short strings"

    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"

    result = dict(data)
    result["branches"] = cleaned
    return True, result, ""


__all__ = ["validate_tree_payload"]
