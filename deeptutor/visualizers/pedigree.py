"""Pedigree chart payload validation (animation line, 2026-11-24).

The model declares generations, sex, affected/carrier status and marriages;
the renderer draws the conventional squares/circles and descent lines. This
gate keeps every reference inside the declared family and the chart bounded.
"""

from __future__ import annotations

import json
from typing import Any

MAX_INDIVIDUALS = 48
MAX_UNIONS = 24
MAX_CHILDREN = 12
MAX_GENERATION = 6
MAX_ORDER = 16
MAX_STR = 60


def validate_pedigree_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "pedigree":
        return False, None, 'payload.kind must be "pedigree"'

    individuals = data.get("individuals")
    if not isinstance(individuals, list) or not (1 <= len(individuals) <= MAX_INDIVIDUALS):
        return False, None, f"individuals must be an array of 1..{MAX_INDIVIDUALS} items"

    lookup: dict[str, dict[str, Any]] = {}
    clean_people = []
    for index, person in enumerate(individuals):
        if not isinstance(person, dict):
            return False, None, f"individuals[{index}] must be an object"
        person_id = str(person.get("id") or "").strip()
        if not person_id or len(person_id) > 12 or person_id in lookup:
            return False, None, f"individuals[{index}].id must be unique and at most 12 characters"
        sex = str(person.get("sex") or "").strip().lower()
        if sex not in ("male", "female"):
            return False, None, f"individuals[{index}].sex must be male or female"
        generation = person.get("generation")
        order = person.get("order")
        if not isinstance(generation, int) or isinstance(generation, bool) or not (1 <= generation <= MAX_GENERATION):
            return False, None, f"individuals[{index}].generation must be 1..{MAX_GENERATION}"
        if not isinstance(order, int) or isinstance(order, bool) or not (0 <= order <= MAX_ORDER):
            return False, None, f"individuals[{index}].order must be 0..{MAX_ORDER}"
        item: dict[str, Any] = {
            "id": person_id,
            "sex": sex,
            "generation": generation,
            "order": order,
        }
        for flag in ("affected", "carrier", "deceased"):
            if person.get(flag) is True:
                item[flag] = True
        label = person.get("label")
        if label is not None:
            if not isinstance(label, str) or len(label) > 12:
                return False, None, f"individuals[{index}].label must be a string of at most 12 characters"
            item["label"] = label
        lookup[person_id] = item
        clean_people.append(item)

    unions = data.get("unions")
    if unions is not None and not isinstance(unions, list):
        return False, None, "unions must be an array"
    clean_unions = []
    for index, union in enumerate(unions or []):
        if index >= MAX_UNIONS:
            return False, None, f"unions must contain at most {MAX_UNIONS} items"
        if not isinstance(union, dict):
            return False, None, f"unions[{index}] must be an object"
        parents = union.get("parents")
        if (
            not isinstance(parents, list)
            or len(parents) != 2
            or parents[0] == parents[1]
            or any(str(parent) not in lookup for parent in parents)
        ):
            return False, None, f"unions[{index}].parents must be two distinct existing ids"
        children = union.get("children") or []
        if (
            not isinstance(children, list)
            or len(children) > MAX_CHILDREN
            or any(str(child) not in lookup for child in children)
        ):
            return False, None, f"unions[{index}].children must be existing ids (max {MAX_CHILDREN})"
        clean_unions.append(
            {"parents": [str(parents[0]), str(parents[1])], "children": [str(child) for child in children]}
        )

    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"

    result = dict(data)
    result["individuals"] = clean_people
    result["unions"] = clean_unions
    return True, result, ""


__all__ = ["validate_pedigree_payload"]
