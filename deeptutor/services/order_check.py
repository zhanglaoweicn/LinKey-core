"""Narrow independent checks for positive powers and monotone even functions."""
import math
import re


def _value(expr: str) -> float:
    power = re.fullmatch(r"([1-9]\d{0,2})\^\{(-?)\\frac\{(\d{1,2})\}\{([1-9]\d?)\}\}", expr)
    if power:
        return int(power[1]) ** (int(power[2] + power[3]) / int(power[4]))
    log = re.fullmatch(r"\\log_\{([2-9])\}\\frac\{([1-9]\d?)\}\{([1-9]\d?)\}", expr)
    if log:
        return math.log(int(log[2]) / int(log[3]), int(log[1]))
    raise ValueError


def checked_order(question: str) -> str:
    """Return a unique option only if every comparison can be evaluated."""
    if len(question) > 4000:
        return ""
    q = re.sub(r"[ \t$]", "", question.replace(r"\left", "").replace(r"\right", ""))
    q = re.sub(r"\\mathrm\{([a-z])\}", r"\1", q)
    rows = re.split(r"\n([A-D])[.．]", q.strip())
    if len(rows) != 9 or rows[1::2] != list("ABCD"):
        return ""
    stem = rows[0]
    even = "偶函数" in stem and r"(0,+\infty)单调递减" in stem
    if not even and not re.search(r"已知a=.+[,，]b=.+[,，]c=.+[,，]则[（(][）)]$", stem):
        return ""
    matches = []
    try:
        values = {} if even else {k: _value(v) for k, v in re.findall(r"([abc])=([^,，]+)", stem)}
        for label, option in zip(rows[1::2], rows[2::2]):
            sign = ">" if ">" in option else "<"
            terms = option.split(sign)
            if len(terms) != 3:
                return ""
            if even:
                if not all(re.fullmatch(r"f\(.+\)", t) for t in terms):
                    return ""
                nums = [-abs(_value(t[2:-1])) for t in terms]
                if 0 in nums:
                    return ""
            else:
                if set(terms) != set("abc"):
                    return ""
                nums = [values[t] for t in terms]
            if any(math.isclose(x, y) for x, y in zip(nums, nums[1:])):
                return ""
            if nums == sorted(nums, reverse=sign == ">"):
                matches.append(label)
    except (ValueError, KeyError):
        return ""
    return matches[0] if len(matches) == 1 else ""
