"""卷面大题（section）与分值（points）识别（2026-12-04）。

## 为什么单独一层

打印端要「按题型重排」：一、选择题（每题 3 分）…二、填空题…，不同题型
排版规则不同（选择题并排选项、解答题留答题区），分值决定答题区留多高。
这些信息**只印在大题标题行里**：

    一、选择题（本大题共 10 小题，每题 3 分，共 30 分）

现有读题管线不但不解析它，还把它当噪声丢掉（`_drop_section_headers`）——
因为整页读常把标题并进第 1 题题干，画布会给它画框、点讲题会讲一段版面说明。
丢掉之后题型信息就彻底没了。

这里按**印刷格式**解析，比让视觉模型逐字抄稳定得多：序号 + 题型词 + 括号里
的分值说明，各地卷子格式基本一致，规则覆盖得住。

## 两条来源

1. 行级切题（`line_split.split_lines`）按阅读序逐行扫，标题行出现就切节，
   节内每题带 section/points——位置最准，知道标题在第几行。
2. 视觉通道整页读时标题被并进题干，`_strip_leading_section_headers` 裁它之前
   先把解析结果记到题上（见 `apply_sections`）。

## 边界

- 只认**印刷**大题标题。手写、竖排、整页单题（无大题）不在覆盖范围。
- 跨页大题：标题在前一页末尾、题目在下一页，本页识别不到 section，
  下游按「未分组」处理——宁可没分组，不能错分组。
"""

from __future__ import annotations

import re
from typing import Any

#: 题型词 → 内部类型。顺序有意义：先长后短（「选择题」不能先被「选择」吃掉）。
_KIND_LABEL: dict[str, str] = {
    "选择题": "choice",
    "单选题": "choice",
    "多选题": "choice",
    "不定项选择题": "choice",
    "填空题": "blank",
    "解答题": "solve",
    "计算题": "solve",
    "证明题": "solve",
    "应用题": "solve",
    "作图题": "solve",
    "简答题": "solve",
    "综合题": "solve",
    "实验题": "solve",
    "判断题": "judge",
    "阅读题": "reading",
    "文言文": "reading",
    "完形填空": "blank",
    "听力题": "listening",
    "听力": "listening",
    "作文": "essay",
}

_KINDS = "|".join(sorted(_KIND_LABEL, key=len, reverse=True))

#: 序号 + 顿号/点 + 题型词。
#:
#: 序号后**必须紧跟题型词**——「1. 下列代数式…」是最常见的误判陷阱，
#: 只认序号会让每道题的题号行都变成大题标题。
_SECTION_RE = re.compile(
    r"^\s*[（(]?\s*"
    r"(?P<no>[一二三四五六七八九十]{1,3}|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]{1,3}|\d{1,2})"
    r"\s*[)）、.．]\s*"
    rf"(?P<kind>{_KINDS})"
)

#: 每题 / 每空 / 每道 分值：「每题 3 分」「每小题 2.5 分」「每空 1 分」
_PER_RE = re.compile(r"每\s*(?:小)?\s*(?:题|空|道|个|处)\s*[（(]?\s*(?P<v>\d{1,3}(?:\.\d)?)\s*分")

#: 大题总分：「共 30 分」「满分 36 分」「本大题共 30 分」
_TOTAL_RE = re.compile(r"(?:共|满分|总分为?|合计)\s*[（(]?\s*(?P<v>\d{1,3}(?:\.\d)?)\s*分")

#: 小题数：「共 10 小题」「本大题共 8 题」
_COUNT_RE = re.compile(r"(?:共|本大题共)\s*(?P<v>\d{1,2})\s*(?:小)?\s*(?:题|空|道|个)")

#: 单题自带分值：「（本题 8 分）」「(本小题满分 12 分)」——出现在题干里，
#: 优先级高于节默认值（大题说每题 6 分，个别题标了 10 分，按 10 分留白）。
_Q_POINTS_RE = re.compile(
    r"[（(]\s*(?:本题|本小题|本问)?\s*(?:满分|共)?\s*(?P<v>\d{1,3}(?:\.\d)?)\s*分\s*[)）]"
)


_CN_DIGITS = {c: i + 1 for i, c in enumerate("一二三四五六七八九")}
_CN_DIGITS["十"] = 10
_ROMAN = {c: i + 1 for i, c in enumerate("ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ")}


def _ordinal_value(no: str) -> int:
    """大题序号 → 整数，用于「只接受递增」的闸门。

    十一、十二 这种两位中文数字也要认（一份卷子二十道大题不常见，但
    「十一」出现在综合卷里不算离谱）。
    """
    raw = no.strip()
    if raw.isdigit():
        return int(raw)
    if raw in _ROMAN:
        return _ROMAN[raw]
    if raw == "十":
        return 10
    if raw.startswith("十"):  # 十一、十二 …
        return 10 + _CN_DIGITS.get(raw[1:], 0)
    if raw.endswith("十"):  # 二十、三十 …
        return _CN_DIGITS.get(raw[:-1], 1) * 10
    if "十" in raw:  # 二十一 …
        head, _, tail = raw.partition("十")
        return _CN_DIGITS.get(head, 1) * 10 + _CN_DIGITS.get(tail, 0)
    return _CN_DIGITS.get(raw, 0)


def _to_float(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    # 0 分或 >150 分都不像真的（印刷错误/识别串行），宁可不给
    return value if 0 < value <= 150 else None


def parse_section_header(text: str) -> dict[str, Any] | None:
    """「一、选择题（本大题共 10 小题，每题 3 分，共 30 分）」→ 结构化节信息。

    不是大题标题行返回 None。返回字段：

    - ``section``：标准名（保留原文序号与题型词，如「一、选择题」）
    - ``section_no``：序号原文（「一」/「Ⅲ」/「2」）
    - ``kind``：choice / blank / solve / judge / reading / listening / essay
    - ``per_points``：每题分值（从「每题 X 分」读，或 总分 ÷ 小题数）
    - ``total_points``：大题总分
    - ``count``：小题数
    """
    raw = str(text or "").strip()
    if not raw or len(raw) > 160:
        return None
    m = _SECTION_RE.match(raw)
    if not m:
        return None
    kind_word = m.group("kind")
    no = m.group("no")

    per = _PER_RE.search(raw)
    total = _TOTAL_RE.search(raw)
    count = _COUNT_RE.search(raw)

    per_points = _to_float(per.group("v") if per else None)
    total_points = _to_float(total.group("v") if total else None)
    box_count = int(count.group("v")) if count else None
    if box_count is not None and not (0 < box_count <= 60):
        box_count = None

    # 「本大题共 10 小题，共 30 分」没写每题多少 → 除一下。
    # 除不尽（30/8）说明识别串了，宁可不给分值，也不给一个错的答题区高度。
    if per_points is None and total_points and box_count:
        avg = total_points / box_count
        if abs(avg - round(avg * 2) / 2) < 0.01:  # 只接受 0.5 的整数倍
            per_points = round(avg, 1)

    return {
        "section": f"{no}、{kind_word}",
        "section_no": no,
        "order": _ordinal_value(no),
        "kind": _KIND_LABEL.get(kind_word, "other"),
        "per_points": per_points,
        "total_points": total_points,
        "count": box_count,
    }


def question_points(text: str) -> float | None:
    """题干里自带的分值标记：「（本题 8 分）」→ 8.0。

    没有标记返回 None——调用方回落到大题默认值，再回落就不留答题区。
    """
    m = _Q_POINTS_RE.search(str(text or "")[:200])
    return _to_float(m.group("v") if m else None)


def apply_sections(problems: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """视觉通道兜底：题干还带着大题标题时，把节信息记到题上。

    视觉整页读经常把「一、选择题（每题 3 分…）」并进第 1 题题干。
    `_strip_leading_section_headers` 随后会把这段裁掉——裁之前先解析一次，
    否则题型与分值就跟着那段文字一起丢了。

    只补**还没有** section 的题：OCR 通道的节信息来自行级切题，位置更准，
    不能被这里的文本猜测覆盖。
    """
    current: dict[str, Any] | None = None
    for pr in problems or []:
        if not isinstance(pr, dict):
            continue
        text = str(pr.get("question_text") or pr.get("text") or "")
        # 题上已有节（OCR 通道/上一轮已解析）→ 它成为后续无节题的当前节
        if pr.get("section"):
            current = {
                "section": pr.get("section"),
                "section_no": pr.get("section_no"),
                "kind": pr.get("section_kind") or "other",
                "per_points": pr.get("points"),
            }
        else:
            hit = parse_section_header(text)
            if hit is not None:
                current = hit
                pr["section"] = hit["section"]
                pr["section_no"] = hit["section_no"]
                pr["section_kind"] = hit["kind"]
                if pr.get("points") is None and hit.get("per_points"):
                    pr["points"] = hit["per_points"]
            elif current is not None:
                pr["section"] = current["section"]
                pr["section_no"] = current.get("section_no")
                pr["section_kind"] = current.get("kind") or "other"
                if pr.get("points") is None and current.get("per_points"):
                    pr["points"] = current["per_points"]
        own = question_points(text)
        if own is not None:
            pr["points"] = own
    return problems


def group_problems(problems: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 section 分组，保序；无 section 的归到「未分组」。

    打印端组卷用。返回值：
    ``[{"section": "一、选择题", "kind": "choice", "points": 3.0, "problems": [...]}]``
    """
    groups: list[dict[str, Any]] = []
    index: dict[str, int] = {}
    for pr in problems or []:
        name = str(pr.get("section") or "").strip()
        key = name or "__ungrouped__"
        pos = index.get(key)
        if pos is None:
            pos = len(groups)
            index[key] = pos
            kind = str(pr.get("section_kind") or "").strip()
            if not kind:
                back = parse_section_header(name)
                kind = back["kind"] if back else "other"
            groups.append({
                "section": name,
                "kind": kind,
                "points": pr.get("points"),
                "problems": [],
            })
        groups[pos]["problems"].append(pr)
    return groups
