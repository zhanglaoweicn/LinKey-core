"""Deterministic science checks for scene-spec video lessons.

Mirrors the scene3d "contract + recompute" discipline for physics, chemistry
and biology lesson figures:

* chemEq: parse chemical formulas and require atom + charge conservation;
* particle: duplicate bonds and unmistakable over-valence (H/halogens);
* force: reuse the force-diagram validator (equilibrium / angle / ratio checks);
* circuit: reuse the circuit validator (wiring, short circuit, meter placement);
* optics: reject non-positive / out-of-range optical givens;
* pedigree: parent/child structure + optional inheritance-mode consistency;
* geometry: reuse the plane-geometry validator (coordinates vs stated checks);
* solid: reuse the 3D scene3d validator (coordinates vs stated checks);
* plot: validate sampled curves (expression-derived points are exact).

Everything is failure-open: a formula we cannot parse or a block missing the
fields needed for a check is skipped rather than guessed.
"""

from __future__ import annotations

from .diagnostics import diag as _diag

import json
import re
from typing import Any, Iterator

# Full element-symbol set; formulas naming anything else are treated as
# unparseable (skipped) instead of producing a bogus balance error.
_ELEMENTS = {
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si",
    "P", "S", "Cl", "Ar", "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni",
    "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr", "Nb",
    "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
    "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho",
    "Er", "Tm", "Yb", "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th", "Pa", "U", "Np",
    "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm", "Md", "No", "Lr", "Rf", "Db", "Sg",
    "Bh", "Hs", "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
}

_STATE_SUFFIX_RE = re.compile(r"(?:\((?:g|l|s|aq)\)|（(?:g|l|s|aq)）)$", re.I)
_CARET_CHARGE_RE = re.compile(r"\^\{?(\d*)([+-])\}?$")
_PLAIN_CHARGE_RE = re.compile(r"(\d*)([+-])$")
_ELEMENT_RE = re.compile(r"[A-Z][a-z]?")

_ATOM_OVER_VALENCE = {"H": 1, "F": 1, "Cl": 1, "Br": 1, "I": 1}

_INHERITANCE_ALIASES = {
    "autosomal_dominant": "autosomal_dominant",
    "ad": "autosomal_dominant",
    "常显": "autosomal_dominant",
    "常染色体显性": "autosomal_dominant",
    "autosomal_recessive": "autosomal_recessive",
    "ar": "autosomal_recessive",
    "常隐": "autosomal_recessive",
    "常染色体隐性": "autosomal_recessive",
    "x_linked_dominant": "x_linked_dominant",
    "xd": "x_linked_dominant",
    "伴x显": "x_linked_dominant",
    "伴x显性": "x_linked_dominant",
    "x_linked_recessive": "x_linked_recessive",
    "xr": "x_linked_recessive",
    "伴x隐": "x_linked_recessive",
    "伴x隐性": "x_linked_recessive",
    "y_linked": "y_linked",
    "yl": "y_linked",
    "伴y": "y_linked",
    "伴y遗传": "y_linked",
}


def _scene_blocks(spec: dict[str, Any]) -> Iterator[tuple[int, int, str, dict[str, Any]]]:
    scenes = spec.get("scenes") if isinstance(spec, dict) else None
    if not isinstance(scenes, list):
        return
    for scene_index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        blocks = scene.get("blocks")
        if not isinstance(blocks, list):
            continue
        for block_index, block in enumerate(blocks):
            if isinstance(block, dict):
                kind = str(block.get("type") or "").strip().lower()
                yield (
                    scene_index,
                    block_index,
                    f"scenes[{scene_index}].blocks[{block_index}]",
                    {**block, "type": kind},
                )


# ───────────────────────────────── chemistry: formula parser ────────────────


class FormulaError(ValueError):
    """Raised when a chemical formula cannot be parsed unambiguously."""


def _parse_group(text: str, index: int, closer: str | None = None) -> tuple[dict[str, int], int]:
    counts: dict[str, int] = {}
    while index < len(text):
        char = text[index]
        if char in "([":
            closer_char = ")" if char == "(" else "]"
            inner, index = _parse_group(text, index + 1, closer_char)
            digits = ""
            while index < len(text) and text[index].isdigit():
                digits += text[index]
                index += 1
            multiplier = int(digits) if digits else 1
            for element, count in inner.items():
                counts[element] = counts.get(element, 0) + count * multiplier
            continue
        if char in ")]":
            if closer is None or char != closer:
                raise FormulaError("unexpected closing bracket")
            return counts, index + 1
        match = _ELEMENT_RE.match(text, index)
        if not match:
            raise FormulaError(f"unexpected character {char!r}")
        symbol = match.group(0)
        if symbol not in _ELEMENTS:
            raise FormulaError(f"unknown element {symbol!r}")
        index = match.end()
        digits = ""
        while index < len(text) and text[index].isdigit():
            digits += text[index]
            index += 1
        counts[symbol] = counts.get(symbol, 0) + (int(digits) if digits else 1)
    if closer is not None:
        raise FormulaError("unclosed group")
    return counts, index


def _strip_charge(text: str) -> tuple[str, int]:
    """Return ``(formula_body, charge)``; supports ``^2-`` and common ``Fe3+``."""
    caret = _CARET_CHARGE_RE.search(text)
    if caret:
        magnitude = int(caret.group(1) or "1")
        sign = 1 if caret.group(2) == "+" else -1
        return text[: caret.start()], sign * magnitude
    plain = _PLAIN_CHARGE_RE.search(text)
    if plain:
        digits, sign_text = plain.group(1), plain.group(2)
        body = text[: plain.start()]
        sign = 1 if sign_text == "+" else -1
        # ``Fe3+`` / ``Al3+`` / ``O2-``: a single element symbol followed by a
        # digit is a charge; ``NH4+`` / ``OH-`` keep the digits as subscripts.
        # Complex ions such as ``[Fe(CN)6]3-`` also carry the magnitude after
        # the bracket, never as a multiplier of the whole complex.
        if digits and (_ELEMENT_RE.fullmatch(body) or body.endswith(("]", ")"))):
            return body, sign * int(digits)
        if digits:
            return body + digits, sign
        return body, sign
    return text, 0


def _parse_species(text: str) -> tuple[dict[str, int], int]:
    body, charge = _strip_charge(text)
    if not body:
        raise FormulaError("empty species")
    if body.lower() == "e":
        return {}, charge or -1
    counts, index = _parse_group(body, 0)
    if index != len(body):
        raise FormulaError("trailing formula text")
    return counts, charge


def parse_chemical_formula(term: str) -> tuple[dict[str, int], int] | None:
    """Parse one reaction term like ``2H2O(l)``, ``Ca(OH)2``, ``CuSO4·5H2O``.

    Returns ``(atom_counts, net_charge)`` or ``None`` if the term is not a
    formula we can parse safely.
    """
    raw = str(term or "").strip()
    if not raw:
        return None
    raw = re.sub(r"\s+", "", raw)
    raw = re.sub(r"[↑↓]+$", "", raw)
    raw = _STATE_SUFFIX_RE.sub("", raw)
    if not raw:
        return None
    try:
        match = re.match(r"^(\d+)(.*)$", raw)
        outer = int(match.group(1)) if match else 1
        rest = match.group(2) if match else raw
        if not rest:
            return None
        total_atoms: dict[str, int] = {}
        total_charge = 0
        for segment in re.split(r"[·•*]", rest):
            if not segment:
                raise FormulaError("empty hydrate segment")
            seg_match = re.match(r"^(\d+)(.*)$", segment)
            coeff = int(seg_match.group(1)) if seg_match else 1
            species_text = seg_match.group(2) if seg_match else segment
            if not species_text:
                raise FormulaError("missing species")
            atoms, charge = _parse_species(species_text)
            for element, count in atoms.items():
                total_atoms[element] = total_atoms.get(element, 0) + count * coeff * outer
            total_charge += charge * coeff * outer
        if not total_atoms and total_charge == 0:
            return None
        return total_atoms, total_charge
    except (FormulaError, ValueError):
        return None


def _balance_text(left: dict[str, int], right: dict[str, int]) -> str:
    problems: list[str] = []
    for element in sorted(set(left) | set(right)):
        l_count, r_count = left.get(element, 0), right.get(element, 0)
        if l_count != r_count:
            problems.append(f"{element}: 左 {l_count} / 右 {r_count}")
    return "，".join(problems)


def check_chem_equations(spec: dict[str, Any]) -> list[dict[str, str]]:
    diagnostics: list[dict[str, str]] = []
    for _scene_index, _block_index, path, block in _scene_blocks(spec):
        if block["type"] != "chemeq":
            continue
        left_terms = [str(item) for item in (block.get("left") or []) if str(item).strip()]
        right_terms = [str(item) for item in (block.get("right") or []) if str(item).strip()]
        if not left_terms or not right_terms:
            continue
        parsed_left = [parse_chemical_formula(item) for item in left_terms]
        parsed_right = [parse_chemical_formula(item) for item in right_terms]
        if any(item is None for item in parsed_left + parsed_right):
            continue  # failure-open: unusual notation is left to the teaching review
        left_atoms: dict[str, int] = {}
        right_atoms: dict[str, int] = {}
        left_charge = 0
        right_charge = 0
        for atoms, charge in parsed_left:  # type: ignore[misc]
            for element, count in atoms.items():
                left_atoms[element] = left_atoms.get(element, 0) + count
            left_charge += charge
        for atoms, charge in parsed_right:  # type: ignore[misc]
            for element, count in atoms.items():
                right_atoms[element] = right_atoms.get(element, 0) + count
            right_charge += charge
        equation = " + ".join(left_terms) + " → " + " + ".join(right_terms)
        atom_diff = _balance_text(left_atoms, right_atoms)
        if atom_diff:
            diagnostics.append(
                _diag(
                    "error",
                    "chem-eq-unbalanced",
                    path,
                    f"化学方程式未配平：{equation}（{atom_diff}）。"
                    "请检查化学式或系数，使反应前后每种元素的原子数守恒。",
                )
            )
        if left_charge != right_charge:
            diagnostics.append(
                _diag(
                    "error",
                    "chem-eq-charge",
                    path,
                    f"化学方程式电荷不守恒：{equation}（左 {left_charge:+d} / 右 {right_charge:+d}）。"
                    "请检查离子符号与电荷。",
                )
            )
    return diagnostics


# ───────────────────────────────── chemistry: particles ─────────────────────


def check_particle_blocks(spec: dict[str, Any]) -> list[dict[str, str]]:
    diagnostics: list[dict[str, str]] = []
    for _scene_index, _block_index, path, block in _scene_blocks(spec):
        if block["type"] != "particle":
            continue
        atoms = block.get("atoms")
        bonds = block.get("bonds")
        if not isinstance(atoms, list) or not isinstance(bonds, list) or not bonds:
            continue
        seen_pairs: set[tuple[int, int]] = set()
        valence = [0] * len(atoms)
        flagged_pairs: set[tuple[int, int]] = set()
        for bond in bonds:
            if not isinstance(bond, dict):
                continue
            start, end = bond.get("from"), bond.get("to")
            if not isinstance(start, int) or not isinstance(end, int):
                continue
            if not (0 <= start < len(atoms) and 0 <= end < len(atoms)) or start == end:
                continue
            pair = (min(start, end), max(start, end))
            if pair in seen_pairs and pair not in flagged_pairs:
                flagged_pairs.add(pair)
                diagnostics.append(
                    _diag(
                        "error",
                        "particle-duplicate-bond",
                        path,
                        f"粒子图里原子 {pair[0]} 与 {pair[1]} 之间有重复的键；"
                        "双键/三键请用单个 bond 并设置 order:2/3，不要写两条键。",
                    )
                )
            seen_pairs.add(pair)
            order_raw = bond.get("order", 1)
            order = int(order_raw) if isinstance(order_raw, int) and 1 <= order_raw <= 3 else 1
            valence[start] += order
            valence[end] += order
        for index, atom in enumerate(atoms):
            if not isinstance(atom, dict) or atom.get("charge"):
                continue
            symbol = str(atom.get("element") or "").strip()
            normalized = symbol[:1].upper() + symbol[1:].lower() if symbol else ""
            cap = _ATOM_OVER_VALENCE.get(normalized)
            if cap is not None and valence[index] > cap:
                diagnostics.append(
                    _diag(
                        "error",
                        "particle-valence",
                        path,
                        f"粒子图里 {normalized} 原子（第 {index} 个）连接了 {valence[index]} 条键，"
                        f"超过常见价态上限 {cap}；请检查键的数量或结构。",
                    )
                )
    return diagnostics


# ───────────────────────────────── physics: force / circuit / optics ────────


def check_force_blocks(spec: dict[str, Any]) -> list[dict[str, str]]:
    try:
        from deeptutor.visualizers.diagrams import validate_force_payload
    except Exception:  # noqa: BLE001 — optional validator, stay failure-open
        return []
    diagnostics: list[dict[str, str]] = []
    for _scene_index, _block_index, path, block in _scene_blocks(spec):
        if block["type"] != "force":
            continue
        forces = block.get("forces")
        if not isinstance(forces, list) or not forces:
            continue
        payload = {
            key: block[key]
            for key in ("surface", "body", "forces", "decompose", "checks", "title", "caption")
            if key in block
        }
        payload["kind"] = "force"
        ok, _data, error = validate_force_payload(json.dumps(payload, ensure_ascii=False))
        if not ok:
            diagnostics.append(
                _diag(
                    "error",
                    "force-invalid",
                    path,
                    f"受力图与物理条件不一致：{error}。"
                    "请重新计算各力的大小/方向，或删除不成立的 checks。",
                )
            )
    return diagnostics


def check_circuit_blocks(spec: dict[str, Any]) -> list[dict[str, str]]:
    try:
        from deeptutor.visualizers.circuit import validate_circuit_payload
    except Exception:  # noqa: BLE001 — optional validator, stay failure-open
        return []
    diagnostics: list[dict[str, str]] = []
    for _scene_index, _block_index, path, block in _scene_blocks(spec):
        if block["type"] != "circuit":
            continue
        parts = block.get("parts")
        if not isinstance(parts, list) or not parts:
            continue
        payload = {"kind": "circuit", "parts": parts}
        for field in ("title", "caption", "checks"):
            if field in block:
                payload[field] = block[field]
        ok, _data, error = validate_circuit_payload(json.dumps(payload, ensure_ascii=False))
        if not ok:
            diagnostics.append(
                _diag(
                    "error",
                    "circuit-invalid",
                    path,
                    f"电路图连接/数值有误：{error}。"
                    "请让导线端点落在元件接线柱（中心 ±26）上、补全闭合回路，"
                    "检查电流表串联、电压表并联、避免短路；写了 checks 时还要给"
                    "电源 voltage、电阻/灯泡 resistance 与目标 id/label，并重新核算数值。",
                )
            )
    return diagnostics


def check_optics_blocks(spec: dict[str, Any]) -> list[dict[str, str]]:
    try:
        from deeptutor.visualizers.optics import validate_optics_payload
    except Exception:  # noqa: BLE001 — optional validator, stay failure-open
        return []
    diagnostics: list[dict[str, str]] = []
    for _scene_index, _block_index, path, block in _scene_blocks(spec):
        if block["type"] != "optics":
            continue
        scene = str(block.get("scene") or "").strip().lower()
        payload: dict[str, Any] = {"kind": "optics", "scene": scene}
        if scene == "lens":
            payload.update(
                {
                    "lens": block.get("lens", "convex"),
                    "focal": block.get("focal", 10),
                    "objectDistance": block.get("objectDistance", 30),
                    "objectHeight": block.get("objectHeight", 4),
                }
            )
        elif scene == "mirror":
            payload.update(
                {
                    "mirror": "plane",
                    "objectDistance": block.get("objectDistance", 30),
                    "objectHeight": block.get("objectHeight", 4),
                }
            )
            if block.get("mirrorHeight") is not None:
                payload["mirrorHeight"] = block.get("mirrorHeight")
        elif scene == "refraction":
            payload.update(
                {
                    "n1": block.get("n1", 1),
                    "n2": block.get("n2", 1.33),
                    "incidence": block.get("incidence", 45),
                }
            )
        else:
            continue
        for field in ("title", "caption"):
            if isinstance(block.get(field), str):
                payload[field] = block[field]
        ok, _data, error = validate_optics_payload(json.dumps(payload, ensure_ascii=False))
        if not ok:
            diagnostics.append(
                _diag(
                    "error",
                    "optics-invalid",
                    path,
                    f"光学图参数不合法：{error}。请检查焦距、物距、物高、折射率或入射角。",
                )
            )
    return diagnostics


# ───────────────────────────────── biology: pedigree ────────────────────────


def normalize_inheritance(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    key = raw.lower().replace("-", "_").replace(" ", "_")
    return _INHERITANCE_ALIASES.get(key) or _INHERITANCE_ALIASES.get(raw) or ""


def check_pedigree_blocks(spec: dict[str, Any]) -> list[dict[str, str]]:
    diagnostics: list[dict[str, str]] = []
    for _scene_index, _block_index, path, block in _scene_blocks(spec):
        if block["type"] != "pedigree":
            continue
        individuals = block.get("individuals")
        unions = block.get("unions")
        if not isinstance(individuals, list) or not isinstance(unions, list):
            continue
        people: dict[str, dict[str, Any]] = {}
        for person in individuals:
            if isinstance(person, dict) and person.get("id"):
                people[str(person["id"])] = person
        if not people:
            continue
        parents_of: dict[str, list[str]] = {}
        child_set: set[str] = set()
        for union_index, union in enumerate(unions):
            if not isinstance(union, dict):
                continue
            parents = [str(item) for item in (union.get("parents") or [])]
            children = [str(item) for item in (union.get("children") or [])]
            if len(parents) != 2 or any(parent not in people for parent in parents):
                continue
            if parents[0] == parents[1]:
                diagnostics.append(
                    _diag("error", "pedigree-union", path, f"系谱第 {union_index + 1} 个婚配的父母不是两个不同个体。")
                )
                continue
            parent_sexes = {str(people[parent].get("sex") or "") for parent in parents}
            if parent_sexes != {"male", "female"}:
                diagnostics.append(
                    _diag(
                        "error",
                        "pedigree-union-sex",
                        path,
                        f"系谱第 {union_index + 1} 个婚配的父母必须为一男一女（当前：{sorted(parent_sexes)}）。",
                    )
                )
            parent_gen = max(int(people[parent].get("generation") or 1) for parent in parents)
            for child in children:
                if child not in people:
                    continue
                if child in parents:
                    diagnostics.append(
                        _diag("error", "pedigree-cycle", path, f"系谱中 {child} 同时是父母和子女。")
                    )
                    continue
                if child in child_set:
                    diagnostics.append(
                        _diag("error", "pedigree-duplicate-child", path, f"系谱中 {child} 出现在多个婚配的子女里。")
                    )
                child_set.add(child)
                parents_of.setdefault(child, []).extend(parents)
                child_gen = int(people[child].get("generation") or 1)
                if child_gen != parent_gen + 1:
                    diagnostics.append(
                        _diag(
                            "error",
                            "pedigree-generation",
                            path,
                            f"系谱中 {child} 位于第 {child_gen} 代，但父母在第 {parent_gen} 代；"
                            "子代应比父母晚一代。",
                        )
                    )
        # cycle detection over parent edges
        for person_id in people:
            seen: set[str] = set()
            stack = list(parents_of.get(person_id, []))
            while stack:
                current = stack.pop()
                if current == person_id:
                    diagnostics.append(
                        _diag("error", "pedigree-cycle", path, f"系谱亲子关系出现环：{person_id} 是自己的祖先。")
                    )
                    stack.clear()
                    break
                if current in seen:
                    continue
                seen.add(current)
                stack.extend(parents_of.get(current, []))
        for person_id, person in people.items():
            if person.get("affected") is True and person.get("carrier") is True:
                diagnostics.append(
                    _diag("error", "pedigree-contradiction", path, f"系谱中 {person_id} 同时标记为患病和携带者。")
                )
        mode = normalize_inheritance(block.get("inheritance") or block.get("mode"))
        if mode:
            diagnostics.extend(_inheritance_issues(people, unions, parents_of, mode, path))
    return diagnostics


def _inheritance_issues(
    people: dict[str, dict[str, Any]],
    unions: list[Any],
    parents_of: dict[str, list[str]],
    mode: str,
    path: str,
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    affected = {pid for pid, person in people.items() if person.get("affected") is True}

    def parents(pid: str) -> list[str]:
        return parents_of.get(pid, [])

    def children_of(pid: str) -> list[str]:
        result: list[str] = []
        for union in unions:
            if not isinstance(union, dict):
                continue
            pars = [str(item) for item in (union.get("parents") or [])]
            if pid in pars:
                result.extend(str(item) for item in (union.get("children") or []))
        return result

    if mode == "autosomal_dominant":
        for pid in sorted(affected):
            pars = parents(pid)
            if len(pars) == 2 and all(par not in affected for par in pars):
                issues.append(
                    _diag(
                        "error",
                        "pedigree-inheritance",
                        path,
                        f"常染色体显性遗传下，患病子代 {pid} 至少应有一个患病亲本，"
                        f"但 {'、'.join(pars)} 都未标记患病。",
                    )
                )
    elif mode == "autosomal_recessive":
        for union in unions:
            if not isinstance(union, dict):
                continue
            pars = [str(item) for item in (union.get("parents") or [])]
            if len(pars) == 2 and all(par in affected for par in pars):
                for child in union.get("children") or []:
                    cid = str(child)
                    if cid in people and cid not in affected:
                        issues.append(
                            _diag(
                                "error",
                                "pedigree-inheritance",
                                path,
                                f"常染色体隐性遗传下，双亲 {pars[0]}、{pars[1]} 均患病时子代 {cid} 必患病。",
                            )
                        )
    elif mode == "x_linked_recessive":
        for pid in sorted(affected):
            pars = parents(pid)
            person = people.get(pid) or {}
            if person.get("sex") == "female" and len(pars) == 2:
                father = next((p for p in pars if people.get(p, {}).get("sex") == "male"), None)
                if father and father not in affected:
                    issues.append(
                        _diag(
                            "error",
                            "pedigree-inheritance",
                            path,
                            f"伴 X 隐性遗传下，患病女儿 {pid} 的父亲 {father} 应患病。",
                        )
                    )
            if person.get("sex") == "female" and pid in affected:
                for child in children_of(pid):
                    if people.get(child, {}).get("sex") == "male" and child not in affected:
                        issues.append(
                            _diag(
                                "error",
                                "pedigree-inheritance",
                                path,
                                f"伴 X 隐性遗传下，患病母亲 {pid} 的儿子 {child} 必患病。",
                            )
                        )
    elif mode == "x_linked_dominant":
        for pid in sorted(affected):
            pars = parents(pid)
            if len(pars) == 2 and all(par not in affected for par in pars):
                issues.append(
                    _diag(
                        "error",
                        "pedigree-inheritance",
                        path,
                        f"伴 X 显性遗传下，患病子代 {pid} 至少应有一个患病亲本，但亲本均未患病。",
                    )
                )
            if people.get(pid, {}).get("sex") == "male":
                for child in children_of(pid):
                    if people.get(child, {}).get("sex") == "female" and child not in affected:
                        issues.append(
                            _diag(
                                "error",
                                "pedigree-inheritance",
                                path,
                                f"伴 X 显性遗传下，患病父亲 {pid} 的女儿 {child} 必患病。",
                            )
                        )
    elif mode == "y_linked":
        for pid in sorted(affected):
            person = people.get(pid) or {}
            if person.get("sex") == "female":
                issues.append(
                    _diag("error", "pedigree-inheritance", path, f"伴 Y 遗传只有男性患病，{pid} 不应标记为患病女性。")
                )
            if person.get("sex") == "male":
                for child in children_of(pid):
                    if people.get(child, {}).get("sex") == "male" and child not in affected:
                        issues.append(
                            _diag(
                                "error",
                                "pedigree-inheritance",
                                path,
                                f"伴 Y 遗传下，患病父亲 {pid} 的儿子 {child} 必患病。",
                            )
                        )
    return issues


def check_geometry_blocks(spec: dict[str, Any]) -> list[dict[str, str]]:
    """Reuse the plane-geometry validator: coordinates must satisfy `checks`.

    The lesson renderer's ``geometry`` block stores pixel-like x/y; reflection
    from the validator's y-up convention preserves every length/angle/ratio
    relation, so the same checks apply unchanged.
    """
    try:
        from deeptutor.visualizers.diagrams import validate_geometry_payload
    except Exception:  # noqa: BLE001 — optional validator, stay failure-open
        return []
    diagnostics: list[dict[str, str]] = []
    for _scene_index, _block_index, path, block in _scene_blocks(spec):
        if block["type"] != "geometry":
            continue
        points = block.get("points")
        if not isinstance(points, list) or len(points) < 2:
            continue
        payload: dict[str, Any] = {
            "kind": "geometry",
            "points": [
                {"id": str(point.get("id")), "at": [float(point["x"]), float(point["y"])]}
                for point in points
                if isinstance(point, dict) and "id" in point and "x" in point and "y" in point
            ],
            "segments": block.get("segments") or [],
            "circles": block.get("circles") or [],
            "angles": block.get("angles") or [],
        }
        if block.get("checks"):
            payload["checks"] = block["checks"]
        ok, _data, error = validate_geometry_payload(json.dumps(payload, ensure_ascii=False))
        if not ok:
            diagnostics.append(
                _diag(
                    "error",
                    "geometry-invalid",
                    path,
                    f"几何图坐标与题给条件不符：{error}。"
                    "请按题设重新计算各点坐标（或删掉不成立的 checks），"
                    "不要让图形与条件互相矛盾。",
                )
            )
    return diagnostics


def check_solid_blocks(spec: dict[str, Any]) -> list[dict[str, str]]:
    """Reuse the scene3d validator for the wireframe solid block."""
    try:
        from deeptutor.visualizers.scene3d import validate_scene3d_payload
    except Exception:  # noqa: BLE001 — optional validator, stay failure-open
        return []
    diagnostics: list[dict[str, str]] = []
    for _scene_index, _block_index, path, block in _scene_blocks(spec):
        if block["type"] != "solid":
            continue
        points = block.get("points")
        edges = block.get("edges")
        if not isinstance(points, list) or len(points) < 2 or not isinstance(edges, list):
            continue
        faces = []
        for face in block.get("faces") or []:
            if not isinstance(face, dict):
                continue
            entry = {"ids": face.get("ids")}
            opacity = face.get("opacity")
            if isinstance(opacity, (int, float)) and not isinstance(opacity, bool):
                entry["opacity"] = min(1.0, max(0.01, float(opacity)))
            faces.append(entry)
        payload: dict[str, Any] = {
            "kind": "scene3d",
            "points": [
                {"id": str(point.get("id")), "at": point.get("at")}
                for point in points
                if isinstance(point, dict) and "id" in point
            ],
            "edges": [
                {"from": str(edge.get("from")), "to": str(edge.get("to")), **({"style": edge["style"]} if edge.get("style") in ("solid", "dashed") else {})}
                for edge in edges
                if isinstance(edge, dict)
            ],
            "faces": faces,
            "targets": block.get("targets") or [],
        }
        if block.get("checks"):
            payload["checks"] = block["checks"]
        for extra in ("crossSection", "axes", "constraints", "view"):
            if block.get(extra) is not None:
                payload[extra] = block[extra]
        ok, _data, error = validate_scene3d_payload(json.dumps(payload, ensure_ascii=False))
        if not ok:
            diagnostics.append(
                _diag(
                    "error",
                    "solid-invalid",
                    path,
                    f"立体几何坐标与题给条件不符：{error}。"
                    "请按题设重新计算各点三维坐标（或删掉不成立的 checks）。",
                )
            )
    return diagnostics


def check_plot_blocks(spec: dict[str, Any]) -> list[dict[str, str]]:
    """Validate plot blocks with the shared plot validator."""
    try:
        from deeptutor.visualizers.diagrams import validate_plot_payload
    except Exception:  # noqa: BLE001 — optional validator, stay failure-open
        return []
    diagnostics: list[dict[str, str]] = []
    for _scene_index, _block_index, path, block in _scene_blocks(spec):
        if block["type"] != "plot":
            continue
        series = block.get("series")
        if not isinstance(series, list) or not series:
            continue
        # The normalizer already resolved expressions into points (possibly
        # split across segments); re-expanding would duplicate curves.
        plain_series = [
            {key: value for key, value in item.items() if key != "expression"}
            for item in series
            if isinstance(item, dict)
        ]
        payload = {key: block[key] for key in (
            "xRange", "yRange", "title", "caption", "xLabel", "yLabel",
        ) if key in block}
        payload["kind"] = "plot"
        payload["series"] = plain_series
        ok, _data, error = validate_plot_payload(json.dumps(payload, ensure_ascii=False))
        if not ok:
            diagnostics.append(
                _diag(
                    "error",
                    "plot-invalid",
                    path,
                    f"函数/关系曲线不合法：{error}。请修正表达式或采样点。",
                )
            )
    return diagnostics


def check_science_blocks(spec: dict[str, Any]) -> list[dict[str, str]]:
    """Run every deterministic science-figure check and return diagnostics."""
    diagnostics: list[dict[str, str]] = []
    diagnostics.extend(check_chem_equations(spec))
    diagnostics.extend(check_particle_blocks(spec))
    diagnostics.extend(check_force_blocks(spec))
    diagnostics.extend(check_circuit_blocks(spec))
    diagnostics.extend(check_optics_blocks(spec))
    diagnostics.extend(check_pedigree_blocks(spec))
    diagnostics.extend(check_geometry_blocks(spec))
    diagnostics.extend(check_solid_blocks(spec))
    diagnostics.extend(check_plot_blocks(spec))
    return diagnostics


__all__ = [
    "FormulaError",
    "check_circuit_blocks",
    "check_chem_equations",
    "check_force_blocks",
    "check_geometry_blocks",
    "check_optics_blocks",
    "check_particle_blocks",
    "check_pedigree_blocks",
    "check_plot_blocks",
    "check_science_blocks",
    "check_solid_blocks",
    "normalize_inheritance",
    "parse_chemical_formula",
]
