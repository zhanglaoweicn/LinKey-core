"""Molecule / macromolecule payload validation for the 3Dmol renderer.

Two input forms are accepted:

* ``atoms`` + ``bonds`` (Cartesian coordinates in angstrom) — the validator
  converts them to a small MOL/SDF block for 3Dmol.js;
* raw ``data`` + ``format`` (sdf/mol/pdb/xyz/mol2) for structures copied from
  verified teaching resources. Raw data is bounded and never executed.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

MAX_STR = 240
MAX_DATA_CHARS = 60_000
_ELEMENT_RE = re.compile(r"^[A-Z][a-z]?$")
_FORMATS = ("sdf", "mol", "pdb", "xyz", "mol2")
_STYLES = ("ball_stick", "stick", "spacefill", "line")


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _text(value: Any, limit: int = MAX_STR) -> str:
    return str(value or "").strip()[:limit]


def _mol_block(atoms: list[dict[str, Any]], bonds: list[dict[str, Any]], name: str) -> str:
    """Build a minimal V2000 MOL block from validated atoms and bonds."""
    lines = [
        name or "molecule",
        "  LinKey molecular viewer",
        "",
        f"{len(atoms):3d}{len(bonds):3d}  0  0  0  0  0  0  0  0999 V2000",
    ]
    for atom in atoms:
        lines.append(
            f"{atom['x']:10.4f}{atom['y']:10.4f}{atom['z']:10.4f} "
            f"{atom['element']:<3s} 0  0  0  0  0  0  0  0  0  0  0  0"
        )
    for bond in bonds:
        lines.append(
            f"{bond['a'] + 1:3d}{bond['b'] + 1:3d}{bond['order']:3d}  0  0  0  0"
        )
    lines.append("M  END")
    return "\n".join(lines)


def validate_molecule_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "molecule":
        return False, None, 'payload.kind must be "molecule"'

    style = str(data.get("style") or "ball_stick").strip().lower()
    if style not in _STYLES:
        return False, None, 'style must be "ball_stick", "stick", "spacefill" or "line"'
    name = _text(data.get("name"), 120)
    title = _text(data.get("title"), 160) or name
    result: dict[str, Any] = {
        "kind": "molecule",
        "title": title,
        "caption": _text(data.get("caption")),
        "name": name,
        "formula": _text(data.get("formula"), 80),
        "style": style,
        "auto_spin": data.get("auto_spin") is not False,
    }

    raw_format = str(data.get("format") or "").strip().lower()
    raw_data = data.get("data")
    if isinstance(raw_data, str) and raw_data.strip():
        if raw_format not in _FORMATS:
            return False, None, 'format must be "sdf", "mol", "pdb", "xyz" or "mol2" when data is supplied'
        if len(raw_data) > MAX_DATA_CHARS:
            return False, None, f"data exceeds {MAX_DATA_CHARS} characters"
        result["format"] = raw_format
        result["data"] = raw_data
        result["computed"] = {"atom_count": 0, "bond_count": 0, "raw_format": raw_format}
        return True, result, ""

    if raw_format and raw_format not in _FORMATS:
        return False, None, 'format must be "sdf", "mol", "pdb", "xyz" or "mol2"'
    raw_atoms = data.get("atoms")
    if not isinstance(raw_atoms, list) or not (2 <= len(raw_atoms) <= 80):
        return False, None, "atoms must contain 2..80 items, or provide data with a format"
    atoms: list[dict[str, Any]] = []
    for index, item in enumerate(raw_atoms):
        if not isinstance(item, dict):
            return False, None, f"atoms[{index}] must be an object"
        element = _text(item.get("element"), 3)
        if not _ELEMENT_RE.fullmatch(element):
            return False, None, f"atoms[{index}].element must be a chemical symbol like C, H, O, Na"
        coords = []
        for axis in ("x", "y", "z"):
            value = item.get(axis, 0)
            if not _finite(value) or abs(float(value)) > 1000:
                return False, None, f"atoms[{index}].{axis} must be a finite coordinate in [-1000, 1000]"
            coords.append(float(value))
        atoms.append({
            "element": element,
            "x": coords[0],
            "y": coords[1],
            "z": coords[2],
            "label": _text(item.get("label"), 24),
        })

    raw_bonds = data.get("bonds") or []
    if not isinstance(raw_bonds, list) or len(raw_bonds) > 160:
        return False, None, "bonds must be an array of at most 160 items"
    bonds: list[dict[str, Any]] = []
    seen_pairs: set[tuple[int, int]] = set()
    for index, item in enumerate(raw_bonds):
        if not isinstance(item, dict):
            return False, None, f"bonds[{index}] must be an object"
        a_raw = item.get("a")
        b_raw = item.get("b")
        if not isinstance(a_raw, int) or isinstance(a_raw, bool) or not isinstance(b_raw, int) or isinstance(b_raw, bool):
            return False, None, f"bonds[{index}].a and .b must be integer atom indexes"
        if not (0 <= a_raw < len(atoms)) or not (0 <= b_raw < len(atoms)):
            return False, None, f"bonds[{index}] atom index out of range"
        if a_raw == b_raw:
            return False, None, f"bonds[{index}] cannot connect an atom to itself"
        order_raw = item.get("order", 1)
        if not _finite(order_raw) or int(order_raw) not in (1, 2, 3):
            return False, None, f"bonds[{index}].order must be 1, 2 or 3"
        a, b = sorted((a_raw, b_raw))
        if (a, b) in seen_pairs:
            return False, None, f"bonds[{index}] duplicates bond ({a}, {b})"
        seen_pairs.add((a, b))
        bonds.append({"a": a, "b": b, "order": int(order_raw)})

    result["atoms"] = atoms
    result["bonds"] = bonds
    result["data"] = _mol_block(atoms, bonds, name or title)
    result["format"] = "sdf"
    result["computed"] = {
        "atom_count": len(atoms),
        "bond_count": len(bonds),
        "raw_format": "generated_sdf",
    }
    return True, result, ""


__all__ = ["validate_molecule_payload"]
