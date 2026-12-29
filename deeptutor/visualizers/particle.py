"""Particle / molecule diagram payload validation (animation line, 2026-11-24).

Atoms are element symbols at coordinates; bonds reference atom indices. The
renderer picks colours and draw order, so the gate only has to keep the model
inside a sane graph: bounded size, valid indices, single/double/triple bonds.
"""

from __future__ import annotations

import json
import math
from typing import Any

MAX_ATOMS = 48
MAX_BONDS = 80
MAX_COORD = 10_000
MAX_STR = 60


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_particle_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "particle":
        return False, None, 'payload.kind must be "particle"'

    atoms = data.get("atoms")
    if not isinstance(atoms, list) or not (1 <= len(atoms) <= MAX_ATOMS):
        return False, None, f"atoms must be an array of 1..{MAX_ATOMS} items"

    clean_atoms = []
    for index, atom in enumerate(atoms):
        if not isinstance(atom, dict):
            return False, None, f"atoms[{index}] must be an object"
        element = str(atom.get("element") or "").strip()
        if not element or len(element) > 3 or not element.isalpha():
            return False, None, f"atoms[{index}].element must be 1-3 letters (H, O, Na, Cl, e…)"
        x, y = atom.get("x"), atom.get("y")
        if not _finite(x) or not _finite(y) or abs(float(x)) > MAX_COORD or abs(float(y)) > MAX_COORD:
            return False, None, f"atoms[{index}] needs finite x/y within ±{MAX_COORD}"
        item: dict[str, Any] = {"element": element, "x": float(x), "y": float(y)}
        charge = atom.get("charge")
        if charge is not None:
            if not isinstance(charge, str) or len(charge) > 4:
                return False, None, f"atoms[{index}].charge must be a short string"
            item["charge"] = charge
        label = atom.get("label")
        if label is not None:
            if not isinstance(label, str) or len(label) > 6:
                return False, None, f"atoms[{index}].label must be a string of at most 6 characters"
            item["label"] = label
        clean_atoms.append(item)

    bonds = data.get("bonds")
    if bonds is not None and not isinstance(bonds, list):
        return False, None, "bonds must be an array"
    clean_bonds = []
    for index, bond in enumerate(bonds or []):
        if index >= MAX_BONDS:
            return False, None, f"bonds must contain at most {MAX_BONDS} items"
        if not isinstance(bond, dict):
            return False, None, f"bonds[{index}] must be an object"
        a, b = bond.get("from"), bond.get("to")
        if not isinstance(a, int) or not isinstance(b, int) or a == b or not (0 <= a < len(atoms)) or not (0 <= b < len(atoms)):
            return False, None, f"bonds[{index}] needs distinct atom indices from/to"
        order = bond.get("order", 1)
        if order not in (1, 2, 3):
            return False, None, f"bonds[{index}].order must be 1, 2 or 3"
        item: dict[str, Any] = {"from": a, "to": b, "order": order}
        if bond.get("dashed") is True:
            item["dashed"] = True
        clean_bonds.append(item)

    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"

    result = dict(data)
    result["atoms"] = clean_atoms
    result["bonds"] = clean_bonds
    return True, result, ""


__all__ = ["validate_particle_payload"]
