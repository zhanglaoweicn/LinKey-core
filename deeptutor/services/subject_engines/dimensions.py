"""量纲解析（物理学科检查器的底座）。

为什么物理要单独一条通道：数学沙箱只能验算术，物理答案的对错首先卡在
**单位/量纲**——数值算对、单位写错（"5 m" 当速度）在卷面上就是错，而
LLM 常常只盯数字。这里把单位串解析成七维基本量纲向量（M/L/T/I/Θ/N/J），
比较量纲而不是字符串：N 与 kg·m/s² 视为同一种量纲。

只做"量纲是否一致"这一件事：不做单位换算（5 km/h 与 5 m/s 数值不同，
但量纲相同——换算属于解题，不属于检查器）。
"""

from __future__ import annotations

import re

#: 量纲向量：(质量, 长度, 时间, 电流, 温度, 物质的量, 发光强度)
Dim = tuple[int, int, int, int, int, int, int]
ZERO: Dim = (0, 0, 0, 0, 0, 0, 0)


def _d(m: int = 0, l: int = 0, t: int = 0, i: int = 0, k: int = 0, n: int = 0, j: int = 0) -> Dim:
    return (m, l, t, i, k, n, j)


#: 单位符号 → 量纲。同量纲不同单位（m/cm/km、g/kg）值相同。
UNIT_DIMS: dict[str, Dim] = {
    "kg": _d(m=1),
    "g": _d(m=1),
    "mg": _d(m=1),
    "t": _d(m=1),  # 吨
    "m": _d(l=1),
    "km": _d(l=1),
    "cm": _d(l=1),
    "mm": _d(l=1),
    "dm": _d(l=1),
    "nm": _d(l=1),
    "μm": _d(l=1),
    "s": _d(t=1),
    "ms": _d(t=1),
    "min": _d(t=1),
    "h": _d(t=1),
    "A": _d(i=1),
    "mA": _d(i=1),
    "K": _d(k=1),
    "°C": _d(k=1),
    "℃": _d(k=1),
    "mol": _d(n=1),
    "cd": _d(j=1),
    "N": _d(m=1, l=1, t=-2),
    "J": _d(m=1, l=2, t=-2),
    "W": _d(m=1, l=2, t=-3),
    "Pa": _d(m=1, l=-1, t=-2),
    "Hz": _d(t=-1),
    "C": _d(t=1, i=1),
    "V": _d(m=1, l=2, t=-3, i=-1),
    "Ω": _d(m=1, l=2, t=-3, i=-2),
    "F": _d(m=-1, l=-2, t=4, i=2),
    "T": _d(m=1, t=-2, i=-1),
    "L": _d(l=3),
    "mL": _d(l=3),
    "kg/m³": _d(m=1, l=-3),
    # 计数/比例类：无量纲
    "%": ZERO,
    "个": ZERO,
    "次": ZERO,
    "倍": ZERO,
    "元": ZERO,
    "人": ZERO,
    "颗": ZERO,
    "度": ZERO,
    "°": ZERO,
}

#: 中文单位/组合单位 → 符号表达。**长的必须先替换**（"立方米"不能在"米"之后）。
_ZH_UNITS: dict[str, str] = {
    "米每二次方秒": "m/s^2",
    "米每平方秒": "m/s^2",
    "千米每小时": "km/h",
    "公里每小时": "km/h",
    "米每秒": "m/s",
    "千克每立方米": "kg/m^3",
    "牛每平方米": "N/m^2",
    "焦每千克摄氏度": "J/(kg*K)",
    "焦每千克": "J/kg",
    "立方米": "m^3",
    "立方厘米": "cm^3",
    "立方毫米": "mm^3",
    "立方分米": "dm^3",
    "平方米": "m^2",
    "平方厘米": "cm^2",
    "平方毫米": "mm^2",
    "平方千米": "km^2",
    "平方分米": "dm^2",
    "千米": "km",
    "公里": "km",
    "厘米": "cm",
    "毫米": "mm",
    "分米": "dm",
    "纳米": "nm",
    "微米": "μm",
    "米": "m",
    "千克": "kg",
    "公斤": "kg",
    "毫克": "mg",
    "克": "g",
    "吨": "t",
    "小时": "h",
    "分钟": "min",
    "毫秒": "ms",
    "秒": "s",
    "牛顿": "N",
    "牛": "N",
    "焦耳": "J",
    "焦": "J",
    "瓦特": "W",
    "瓦": "W",
    "帕斯卡": "Pa",
    "帕": "Pa",
    "赫兹": "Hz",
    "赫": "Hz",
    "安培": "A",
    "安": "A",
    "伏特": "V",
    "伏": "V",
    "欧姆": "Ω",
    "欧": "Ω",
    "库仑": "C",
    "开尔文": "K",
    "摄氏度": "°C",
    "摩尔": "mol",
    "升": "L",
    "毫升": "mL",
    "个百分点": "%",
}

_SUPERSCRIPTS = {
    "²": "^2", "³": "^3", "⁴": "^4", "⁵": "^5", "⁶": "^6",
    "⁻": "-", "⁺": "+", "⁰": "0", "¹": "1",
}

_SYMBOL_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzμΩ°℃%")


def normalize_unit(unit: str) -> str:
    """把"人写的单位"归一到可解析表达式：中文 → 符号、乘号统一、上标展开。"""
    text = str(unit or "").strip()
    text = text.replace("／", "/").replace("·", "*").replace("⋅", "*")
    text = text.replace("×", "*").replace("÷", "/")
    for zh, sym in sorted(_ZH_UNITS.items(), key=lambda kv: len(kv[0]), reverse=True):
        text = text.replace(zh, sym)
    for sup, rep in _SUPERSCRIPTS.items():
        text = text.replace(sup, rep)
    # m2 / s3 这类"紧跟符号的数字"就是幂（m² 的 ASCII 写法）
    text = re.sub(r"([A-Za-zμΩ°℃%]+)([0-9]+)", r"\1^\2", text)
    return text.replace(" ", "")


def _tokenize(expr: str) -> list[tuple[str, object]] | None:
    tokens: list[tuple[str, object]] = []
    i = 0
    while i < len(expr):
        ch = expr[i]
        if ch.isspace():
            i += 1
            continue
        if ch in "*/^()":
            tokens.append(("op", ch))
            i += 1
            continue
        if ch.isdigit():
            j = i
            while j < len(expr) and expr[j].isdigit():
                j += 1
            tokens.append(("num", int(expr[i:j])))
            i = j
            continue
        if ch in _SYMBOL_CHARS:
            j = i + 1
            while j < len(expr) and expr[j] in _SYMBOL_CHARS:
                j += 1
            tokens.append(("sym", expr[i:j]))
            i = j
            continue
        return None  # 不认识的字符（汉字、标点）→ 不判
    return tokens or None


def _add(a: Dim, b: Dim) -> Dim:
    return tuple(x + y for x, y in zip(a, b))  # type: ignore[return-value]


def _scale(a: Dim, k: int) -> Dim:
    return tuple(x * k for x in a)  # type: ignore[return-value]


class _Parser:
    def __init__(self, tokens: list[tuple[str, object]]) -> None:
        self.tokens = tokens
        self.pos = 0

    def _peek(self) -> tuple[str, object] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _take(self) -> tuple[str, object] | None:
        tok = self._peek()
        if tok is not None:
            self.pos += 1
        return tok

    def expr(self) -> Dim | None:
        dim = self.term()
        if dim is None:
            return None
        while self._peek() == ("op", "*") or self._peek() == ("op", "/"):
            op = self._take()[1]
            rhs = self.term()
            if rhs is None:
                return None
            dim = _add(dim, rhs) if op == "*" else _add(dim, _scale(rhs, -1))
        return dim

    def term(self) -> Dim | None:
        dim = self.factor()
        if dim is None:
            return None
        if self._peek() == ("op", "^"):
            self._take()
            tok = self._take()
            if tok is None or tok[0] != "num":
                return None
            dim = _scale(dim, int(tok[1]))
        return dim

    def factor(self) -> Dim | None:
        tok = self._take()
        if tok is None:
            return None
        kind, value = tok
        if kind == "sym":
            return UNIT_DIMS.get(str(value))
        if kind == "op" and value == "(":
            inner = self.expr()
            if inner is None or self._take() != ("op", ")"):
                return None
            return inner
        return None


def parse_unit(unit: str) -> Dim | None:
    """单位串 → 量纲向量；解析不了返回 None（宁可不判，不猜）。"""
    tokens = _tokenize(normalize_unit(unit))
    if not tokens:
        return None
    parser = _Parser(tokens)
    dim = parser.expr()
    if dim is None or parser.pos != len(tokens):
        return None
    return dim


def format_dim(dim: Dim) -> str:
    """量纲的人读文本（"M·L·T⁻²"），用于给孩子的解释。"""
    names = ("M", "L", "T", "I", "Θ", "N", "J")
    sup = {"-2": "⁻²", "-3": "⁻³", "-1": "⁻¹", "2": "²", "3": "³", "4": "⁴"}
    parts = []
    for name, power in zip(names, dim):
        if power == 0:
            continue
        parts.append(name + (sup.get(str(power), f"^{power}") if power != 1 else ""))
    return "·".join(parts) if parts else "无量纲"
