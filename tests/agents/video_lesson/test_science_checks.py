"""Deterministic physics / chemistry / biology checks for video lesson figures."""

from __future__ import annotations

from deeptutor.agents.video_lesson.content_check import check_content
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.science_check import (
    check_chem_equations,
    parse_chemical_formula,
)


def _spec(block: dict, *, question: str = "") -> dict:
    return {
        "title": "测试课",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": "先看这道题。"}],
        "scenes": [
            {
                "voice": "s1",
                "frames": 180,
                "blocks": [block],
                "beats": [{"say": "先看这道题。", "reveal": [0]}],
            }
        ],
    }


def _codes(spec: dict, question: str = "") -> list[str]:
    normalized = normalize_lesson_spec(spec)
    assert normalized.spec is not None
    return [item["code"] for item in check_content(normalized.spec, question=question)]


# ───────────────────────────────────────────── chemistry


def test_formula_parser_handles_school_notation() -> None:
    assert parse_chemical_formula("2H2") == ({"H": 4}, 0)
    assert parse_chemical_formula("O2") == ({"O": 2}, 0)
    assert parse_chemical_formula("2H2O") == ({"H": 4, "O": 2}, 0)
    assert parse_chemical_formula("Ca(OH)2") == ({"Ca": 1, "O": 2, "H": 2}, 0)
    assert parse_chemical_formula("Al2(SO4)3") == ({"Al": 2, "S": 3, "O": 12}, 0)
    assert parse_chemical_formula("CuSO4·5H2O") == (
        {"Cu": 1, "S": 1, "O": 9, "H": 10},
        0,
    )
    assert parse_chemical_formula("SO4^2-") == ({"S": 1, "O": 4}, -2)
    assert parse_chemical_formula("NH4+") == ({"N": 1, "H": 4}, 1)
    assert parse_chemical_formula("Fe3+") == ({"Fe": 1}, 3)
    assert parse_chemical_formula("OH-") == ({"O": 1, "H": 1}, -1)
    assert parse_chemical_formula("[Fe(CN)6]3-") == ({"Fe": 1, "C": 6, "N": 6}, -3)
    assert parse_chemical_formula("2e-") == ({}, -2)
    assert parse_chemical_formula("H2O(l)") == ({"H": 2, "O": 1}, 0)
    assert parse_chemical_formula("不认识的式子") is None


def test_balanced_equation_passes_and_unbalanced_is_flagged() -> None:
    balanced = _spec({"type": "chemEq", "left": ["2H2", "O2"], "right": ["2H2O"]})
    assert _codes(balanced) == []

    unbalanced = _spec({"type": "chemEq", "left": ["H2", "O2"], "right": ["H2O"]})
    normalized = normalize_lesson_spec(unbalanced)
    assert normalized.spec is not None
    diagnostics = check_content(normalized.spec)
    assert [item["code"] for item in diagnostics] == ["chem-eq-unbalanced"]
    assert "O: 左 2 / 右 1" in diagnostics[0]["message"]


def test_charge_must_be_conserved_and_unparseable_is_failure_open() -> None:
    bad = _spec({"type": "chemEq", "left": ["Fe3+"], "right": ["Fe2+"]})
    diagnostics = check_chem_equations(bad)
    assert [item["code"] for item in diagnostics] == ["chem-eq-charge"]
    assert "左 +3 / 右 +2" in diagnostics[0]["message"]

    good = _spec({"type": "chemEq", "left": ["Fe3+", "e-"], "right": ["Fe2+"]})
    assert _codes(good) == []

    unknown = _spec({"type": "chemEq", "left": ["有机物+X"], "right": ["产物"]})
    assert _codes(unknown) == []


def test_particle_duplicate_bond_and_over_valent_hydrogen_are_flagged() -> None:
    good = _spec({
        "type": "particle",
        "atoms": [{"element": "O"}, {"element": "H"}, {"element": "H"}],
        "bonds": [{"from": 0, "to": 1}, {"from": 0, "to": 2}],
    })
    assert _codes(good) == []

    duplicate = _spec({
        "type": "particle",
        "atoms": [{"element": "O"}, {"element": "O"}],
        "bonds": [{"from": 0, "to": 1}, {"from": 0, "to": 1}],
    })
    assert "particle-duplicate-bond" in _codes(duplicate)

    over_valent = _spec({
        "type": "particle",
        "atoms": [{"element": "H"}, {"element": "O"}, {"element": "O"}],
        "bonds": [{"from": 0, "to": 1}, {"from": 0, "to": 2}],
    })
    assert "particle-valence" in _codes(over_valent)


# ───────────────────────────────────────────── physics


_FORCE_OK = {
    "type": "force",
    "surface": {"type": "incline", "angle": 30},
    "body": {"shape": "block", "label": "m"},
    "forces": [
        {"id": "G", "dir": "down", "mag": 10},
        {"id": "N", "dir": "normal", "mag": 8.66, "origin": "contact"},
        {"id": "f", "dir": "alongUp", "mag": 5, "origin": "contact"},
    ],
    "decompose": [{"of": "G", "axes": "along-perp"}],
    "checks": [{"kind": "equilibrium"}, {"kind": "angle", "a": "N", "b": "f", "deg": 90}],
}


def test_force_checks_are_preserved_and_recomputed() -> None:
    normalized = normalize_lesson_spec(_spec(_FORCE_OK))
    assert normalized.spec is not None
    block = normalized.spec["scenes"][0]["blocks"][0]
    assert block["checks"][0] == {"kind": "equilibrium"}
    assert block["decompose"] == [{"of": "G", "axes": "along-perp"}]
    assert check_content(normalized.spec) == []

    wrong = {**_FORCE_OK, "forces": [
        {"id": "G", "dir": "down", "mag": 10},
        {"id": "N", "dir": "normal", "mag": 5, "origin": "contact"},
        {"id": "f", "dir": "alongUp", "mag": 5, "origin": "contact"},
    ]}
    diagnostics = check_content(normalize_lesson_spec(_spec(wrong)).spec or {})
    assert [item["code"] for item in diagnostics] == ["force-invalid"]
    assert "equilibrium" in diagnostics[0]["message"]


def test_force_unknown_check_kind_is_dropped_with_warning() -> None:
    raw = {**_FORCE_OK, "checks": [{"kind": "nonsense"}]}
    normalized = normalize_lesson_spec(_spec(raw))
    assert normalized.spec is not None
    codes = [item.code for item in normalized.diagnostics]
    assert "force-check-dropped" in codes
    assert "checks" not in normalized.spec["scenes"][0]["blocks"][0]


def test_circuit_validation_catches_dangling_wire_and_bad_meter() -> None:
    good = {
        "type": "circuit",
        "parts": [
            {"kind": "battery", "x": 100, "y": 100},
            {"kind": "resistor", "x": 300, "y": 100, "label": "R"},
            {"kind": "wire", "points": [[126, 100], [274, 100]]},
            {"kind": "wire", "points": [[326, 100], [326, 200], [74, 200], [74, 100]]},
        ],
    }
    assert _codes(_spec(good)) == []

    dangling = {
        "type": "circuit",
        "parts": [
            {"kind": "battery", "x": 100, "y": 100},
            {"kind": "wire", "points": [[126, 100], [274, 100]]},
        ],
    }
    assert "circuit-invalid" in _codes(_spec(dangling))

    # Ammeter wired directly across the battery is a short circuit.
    parallel_ammeter = {
        "type": "circuit",
        "parts": [
            {"kind": "battery", "x": 100, "y": 100},
            {"kind": "meter", "meter": "A", "x": 100, "y": 40},
            {"kind": "wire", "points": [[74, 100], [74, 40]]},
            {"kind": "wire", "points": [[126, 100], [126, 40]]},
        ],
    }
    assert "circuit-invalid" in _codes(_spec(parallel_ammeter))


def test_optics_rejects_invalid_given_values() -> None:
    good = {
        "type": "optics", "scene": "lens", "lens": "convex",
        "focal": 10, "objectDistance": 30, "objectHeight": 4,
    }
    assert _codes(_spec(good)) == []

    bad = {**good, "focal": -10}
    diagnostics = check_content(normalize_lesson_spec(_spec(bad)).spec or {})
    assert [item["code"] for item in diagnostics] == ["optics-invalid"]


# ───────────────────────────────────────────── biology


def _pedigree(**extra) -> dict:
    return {
        "type": "pedigree",
        "individuals": [
            {"id": "I1", "sex": "male", "generation": 1, "order": 0},
            {"id": "I2", "sex": "female", "generation": 1, "order": 1},
            {"id": "II1", "sex": "female", "generation": 2, "order": 0, "affected": True},
        ],
        "unions": [{"parents": ["I1", "I2"], "children": ["II1"]}],
        **extra,
    }


def test_pedigree_basic_structure_and_inheritance_checks() -> None:
    valid = _pedigree(inheritance="autosomal_recessive")
    normalized = normalize_lesson_spec(_spec(valid))
    assert normalized.spec is not None
    assert normalized.spec["scenes"][0]["blocks"][0]["inheritance"] == "autosomal_recessive"
    assert check_content(normalized.spec) == []

    # Autosomal dominant affected child must have an affected parent.
    ad = _pedigree(inheritance="常显")
    diagnostics = check_content(normalize_lesson_spec(_spec(ad)).spec or {})
    assert [item["code"] for item in diagnostics] == ["pedigree-inheritance"]
    assert "常染色体显性" in diagnostics[0]["message"]

    # X-linked recessive affected daughter needs an affected father.
    xr = {
        **_pedigree(inheritance="x_linked_recessive"),
        "individuals": [
            {"id": "I1", "sex": "male", "generation": 1, "order": 0},
            {"id": "I2", "sex": "female", "generation": 1, "order": 1, "carrier": True},
            {"id": "II1", "sex": "female", "generation": 2, "order": 0, "affected": True},
        ],
    }
    assert "pedigree-inheritance" in _codes(_spec(xr))

    # Y-linked cannot affect a female.
    yl = {
        "type": "pedigree",
        "inheritance": "y_linked",
        "individuals": [
            {"id": "I1", "sex": "male", "generation": 1, "order": 0, "affected": True},
            {"id": "II1", "sex": "female", "generation": 2, "order": 0, "affected": True},
        ],
        "unions": [{"parents": ["I1", "I2"], "children": ["II1"]}],
    }
    # I2 (mother) must exist for the union, otherwise the union is dropped.
    yl["individuals"].append({"id": "I2", "sex": "female", "generation": 1, "order": 1})
    assert "pedigree-inheritance" in _codes(_spec(yl))


def test_pedigree_catches_structural_contradictions() -> None:
    same_sex = {
        "type": "pedigree",
        "individuals": [
            {"id": "I1", "sex": "male", "generation": 1, "order": 0},
            {"id": "I2", "sex": "male", "generation": 1, "order": 1},
            {"id": "II1", "sex": "female", "generation": 2, "order": 0},
        ],
        "unions": [{"parents": ["I1", "I2"], "children": ["II1"]}],
    }
    assert "pedigree-union-sex" in _codes(_spec(same_sex))

    wrong_gen = {
        "type": "pedigree",
        "individuals": [
            {"id": "I1", "sex": "male", "generation": 1, "order": 0},
            {"id": "I2", "sex": "female", "generation": 1, "order": 1},
            {"id": "II1", "sex": "female", "generation": 3, "order": 0},
        ],
        "unions": [{"parents": ["I1", "I2"], "children": ["II1"]}],
    }
    assert "pedigree-generation" in _codes(_spec(wrong_gen))

    duplicate_child = {
        "type": "pedigree",
        "individuals": [
            {"id": "I1", "sex": "male", "generation": 1, "order": 0},
            {"id": "I2", "sex": "female", "generation": 1, "order": 1},
            {"id": "I3", "sex": "male", "generation": 1, "order": 2},
            {"id": "I4", "sex": "female", "generation": 1, "order": 3},
            {"id": "II1", "sex": "female", "generation": 2, "order": 0},
        ],
        "unions": [
            {"parents": ["I1", "I2"], "children": ["II1"]},
            {"parents": ["I3", "I4"], "children": ["II1"]},
        ],
    }
    assert "pedigree-duplicate-child" in _codes(_spec(duplicate_child))

    both_flags = _pedigree()
    both_flags["individuals"][2]["carrier"] = True
    assert "pedigree-contradiction" in _codes(_spec(both_flags))
