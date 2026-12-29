"""Bounded equal-whole fraction comparisons shared by routing and rendering."""
import json
import math
import re


def valid_pair(values):
    return (isinstance(values, list) and len(values) == 2
            and all(isinstance(v, list) and len(v) == 2
                    and all(type(x) is int for x in v)
                    and 0 <= v[0] <= v[1] <= 24 for v in values)
            and math.lcm(values[0][1], values[1][1]) <= 48)


def comparison(text):
    text = re.sub(r"\\(?:d?frac)\{(\d+)\}\{(\d+)\}", r"\1/\2", text)
    text = re.sub(r"(\d{1,2})分之(\d{1,2})", r"\2/\1", text)
    text = text.translate(str.maketrans("／＝", "/="))
    if re.search(r"[-+−×÷*负]|百分之|带分数|概率|斜率|函数|方程|比值|路程|剩下|先后|小时", text):
        return None
    pairs = re.findall(r"(?<![\d.])(\d{1,2})\s*/\s*(\d{1,2})(?![\d.a-zA-Z/])", text)
    if len(pairs) != 2 or text.count("/") != 2 or not re.search(
            r"[=<>≤≥≠]|等于|等大|相等|比较|大小|谁大|谁小|哪个大|哪个小|通分|一样", text):
        return None
    values = [[int(a), int(b)] for a, b in pairs]
    return values if valid_pair(values) else None


def validate_fraction_bars(raw):
    try:
        data = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        data = None
    if isinstance(data, dict) and data.get("kind") == "fraction-bars" and valid_pair(data.get("values")):
        return True, {"kind": "fraction-bars", "values": data["values"]}, ""
    return False, None, "Use two [numerator, denominator] integer pairs in [0,1], denominators 1–24, LCM ≤48."
