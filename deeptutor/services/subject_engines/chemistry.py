"""化学学科检查器：化学方程式配平/原子守恒（WP9-2）。

判什么：孩子写出的（或按孩子给的系数配平的）化学方程式，等号两边每种
元素的原子数是否相等。"看起来配平了"不算数——原子个数是可数的硬事实，
与数学沙箱同一条纪律（程序化复核优先于模型观感）。

边界：
- 题目里没有方程式、也没要求"配平/写化学方程式" → 不适用（None）；
- 孩子的答案既不是方程式也不是一串系数 → 不适用；
- 分子式解析失败（含汉字条件、未知符号）→ 不适用，绝不猜；
- 只验原子守恒，不验反应是否真实发生/产物是否合理（那属于题目知识）。
"""

from __future__ import annotations

import re
from collections import Counter

_EQUATION_SEPS = ("===", "==", "→", "->", "⟶", "＝", "=")
_CONDITION_CHARS = re.compile(r"[（(]\s*(?:g|l|s|aq|点燃|高温|催化剂|加热)\s*[）)]")
_STATE_MARKS = re.compile(r"[↑↓]")
_CHARGE_MARKS = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+|\^[0-9+\-]*|(?<=[A-Za-z0-9])[+\-−](?![0-9])")
_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_COEFF_RE = re.compile(r"^\s*(\d+)?\s*([A-Za-z(].*)")
_SPECIES_RE = re.compile(r"\s*(\d+)?\s*([A-Za-z(].*)")


def _clean_species(text: str) -> str | None:
    """分子式清洗：去状态符号、电荷、上下标，只留元素/括号/下标。"""
    s = str(text or "").strip()
    s = s.translate(_SUBSCRIPTS)
    s = _CONDITION_CHARS.sub("", s)
    s = _STATE_MARKS.sub("", s)
    s = _CHARGE_MARKS.sub("", s)
    s = s.replace("&nbsp;", "").replace("\u200b", "")
    s = s.strip(" \t\r\n")
    if not s:
        return None
    if not re.fullmatch(r"[A-Za-z0-9().·]+", s):
        return None  # 汉字条件/未知符号 → 不判
    return s


def _read_int(text: str, i: int) -> tuple[int, int]:
    j = i
    while j < len(text) and text[j].isdigit():
        j += 1
    return (int(text[i:j]) if j > i else 1), j


def _count_part(part: str) -> dict[str, int] | None:
    counts: dict[str, int] = {}
    stack: list[dict[str, int]] = [counts]
    i = 0
    while i < len(part):
        ch = part[i]
        if ch == "(":
            stack.append({})
            i += 1
            continue
        if ch == ")":
            i += 1
            num, i = _read_int(part, i)
            if len(stack) <= 1:
                return None
            group = stack.pop()
            for elem, n in group.items():
                stack[-1][elem] = stack[-1].get(elem, 0) + n * num
            continue
        if ch.isalpha():
            if not ch.isupper():
                return None
            elem = ch
            if i + 1 < len(part) and part[i + 1].islower():
                elem += part[i + 1]
                i += 1
            i += 1
            num, i = _read_int(part, i)
            stack[-1][elem] = stack[-1].get(elem, 0) + num
            continue
        return None  # 数字跟在非法位置 / 未知字符
    if len(stack) != 1:
        return None
    return counts


def atom_counts(formula: str) -> dict[str, int] | None:
    """分子式 → 原子数（支持括号：Ca(OH)₂、Al₂(SO₄)₃；结晶水：CuSO₄·5H₂O）。"""
    cleaned = _clean_species(formula)
    if not cleaned:
        return None
    total: Counter[str] = Counter()
    for part in re.split(r"[·.]", cleaned):
        m = _SPECIES_RE.match(part)
        if not m:
            return None
        coeff = int(m.group(1)) if m.group(1) else 1
        counts = _count_part(m.group(2))
        if counts is None:
            return None
        for elem, n in counts.items():
            total[elem] += coeff * n
    return dict(total) if total else None


class _Species:
    __slots__ = ("coeff", "formula", "atoms")

    def __init__(self, coeff: int, formula: str, atoms: dict[str, int]) -> None:
        self.coeff = coeff
        self.formula = formula
        self.atoms = atoms


def _parse_side(side: str) -> list[_Species] | None:
    out: list[_Species] = []
    for term in re.split(r"[+＋]", side):
        cleaned = _clean_species(term)
        if not cleaned:
            return None
        m = _COEFF_RE.match(cleaned)
        if not m:
            return None
        coeff = int(m.group(1)) if m.group(1) else 1
        formula = m.group(2)
        atoms = atom_counts(formula)
        if atoms is None:
            return None
        out.append(_Species(coeff, formula, atoms))
    return out or None


def _split_equation(text: str) -> tuple[str, str] | None:
    for sep in _EQUATION_SEPS:
        if sep in text:
            left, right = text.split(sep, 1)
            if left.strip() and right.strip():
                return _normalize_side(left), _normalize_side(right)
    return None


def _normalize_side(side: str) -> str:
    """去掉题干前缀（"配平下列方程式："）与句末标点，只留化学本体。

    题干常写成"配平：__Fe + __O2 = __Fe3O4。"——等号左侧带着中文前缀。
    这里从两端剥离非化学字符（保留系数/括号/结晶水符号），中间的条件文字
    （"点燃"）仍会留在物质之间，由 _clean_species 判为不可解析 → 不判。
    """
    s = str(side).replace("＿", "_")
    start = re.search(r"[A-Za-z0-9_(·.]", s)
    if start:
        s = s[start.start():]
    end = re.search(r"[A-Za-z0-9).·_+＋](?=[^A-Za-z0-9).·_+＋]*$)", s)
    if end:
        s = s[:end.end()]
    return s.strip()


def _totals(terms: list[_Species]) -> Counter[str]:
    total: Counter[str] = Counter()
    for sp in terms:
        for elem, n in sp.atoms.items():
            total[elem] += sp.coeff * n
    return total


def _element_set(terms: list[_Species]) -> frozenset[str]:
    return frozenset(elem for sp in terms for elem in sp.atoms)


def _asks_balance(question_text: str) -> bool:
    return bool(re.search(r"配平|化学方程式|写出.*方程式|完成.*方程式", question_text))


def _parse_coefficients(answer: str) -> list[int] | None:
    """纯系数答案："3, 2, 1" / "3 2 1" / "3、2、1"。"""
    cleaned = answer.strip()
    if not re.fullmatch(r"[0-9\s,，、;；]+", cleaned):
        return None
    nums = [int(n) for n in re.findall(r"[0-9]+", cleaned)]
    return nums if len(nums) >= 2 else None


def _verdict_result(balanced: bool, left: list[_Species], right: list[_Species],
                    *, can_affirm: bool, detail_prefix: str = "") -> dict:
    left_total, right_total = _totals(left), _totals(right)
    return {
        "verdict": "pass" if balanced else "fail",
        "detail": detail_prefix + (
            "等号两边各元素原子数相等，方程式已配平。"
            if balanced
            else "等号两边原子数不相等——方程式没有配平。"
            + "；".join(
                f"{elem}: 左 {left_total.get(elem, 0)} / 右 {right_total.get(elem, 0)}"
                for elem in sorted(set(left_total) | set(right_total))
                if left_total.get(elem, 0) != right_total.get(elem, 0)
            )
        ),
        "evidence": {
            "left": dict(left_total),
            "right": dict(right_total),
            "species": {
                "left": [sp.formula for sp in left],
                "right": [sp.formula for sp in right],
            },
        },
        "can_affirm": can_affirm,
    }


def check_equation_balance(question_text: str, child_answer: str) -> dict | None:
    """化学方程式守恒检查。不适用时返回 None。"""
    if not _asks_balance(question_text) and _split_equation(question_text) is None:
        return None

    question_eq = _split_equation(question_text)
    q_left = q_right = None
    if question_eq:
        q_left = _parse_side(question_eq[0].replace("_", "").replace("＿", ""))
        q_right = _parse_side(question_eq[1].replace("_", "").replace("＿", ""))

    # ① 孩子的答案本身就是一个方程式
    answer_eq = _split_equation(child_answer)
    if answer_eq:
        left = _parse_side(answer_eq[0])
        right = _parse_side(answer_eq[1])
        if left is None or right is None:
            return None
        balanced = _totals(left) == _totals(right)
        # 题干给了固定物种且问"配平"时，产物/反应物必须与题目同物种；
        # 不同物种（写成了另一条方程式）交给 LLM，避免把"另一种写法"判错
        species_match = True
        if q_left and q_right and _asks_balance(question_text):
            species_match = (
                _element_set(left) == _element_set(q_left)
                and _element_set(right) == _element_set(q_right)
            )
        can_affirm = balanced and species_match and _asks_balance(question_text)
        if balanced and not species_match:
            return None
        return _verdict_result(balanced, left, right, can_affirm=can_affirm)

    # ② 孩子只给了系数串，题目里给出了待配平的方程式
    coefficients = _parse_coefficients(child_answer)
    if not coefficients or not q_left or not q_right:
        return None
    if len(coefficients) != len(q_left) + len(q_right):
        return _verdict_result(
            False,
            [ _Species(1, sp.formula, sp.atoms) for sp in q_left],
            [ _Species(1, sp.formula, sp.atoms) for sp in q_right],
            can_affirm=True,
            detail_prefix="系数个数与方程式的物质个数不一致。",
        )
    left = [_Species(c, sp.formula, sp.atoms) for c, sp in zip(coefficients, q_left)]
    right = [_Species(c, sp.formula, sp.atoms) for c, sp in zip(coefficients[len(q_left):], q_right)]
    balanced = _totals(left) == _totals(right)
    return _verdict_result(balanced, left, right, can_affirm=True)
