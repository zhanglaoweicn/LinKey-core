"""物理学科检查器：单位/量纲一致性（WP9-2）。

判什么：孩子答案末尾的单位，与题目**所求物理量**的量纲是否一致。
为什么这是硬错误：数值再对，速度写成 "5 m" 在卷面上就是错；LLM 复核
常常只比数字，量纲检查是模型之外的第二双眼睛。

边界（宁可不判，不误判）：
- 题目里找不到明确的所求量（没有"求/问/多少"或量名不在词表）→ unknown；
- 答案没写单位（"5"）→ 不判（缺单位属于书写规范，交给老师/LLM）；
- 单位串解析不了（"5 米左右"）→ 不判；
- 只比量纲，不做数值换算（5 km/h 与 5 m/s 量纲相同，值不同——值由数学沙箱/LLM 管）。
"""

from __future__ import annotations

import re

from .dimensions import ZERO, Dim, format_dim, parse_unit

#: 所求量 → 量纲。关键词按"长优先"匹配（"加速度"先于"速度"、"功率"先于"力"）。
_QUANTITIES: list[tuple[tuple[str, ...], Dim, str]] = [
    (("加速度",), (0, 1, -2, 0, 0, 0, 0), "加速度"),
    (("角速度",), (0, 0, -1, 0, 0, 0, 0), "角速度"),
    (("重力势能", "弹性势能", "机械能", "动能", "势能", "内能", "热量", "电功", "电能", "能量", "功"),
     (1, 2, -2, 0, 0, 0, 0), "能量"),
    (("电功率", "功率"), (1, 2, -3, 0, 0, 0, 0), "功率"),
    (("密度",), (1, -3, 0, 0, 0, 0, 0), "密度"),
    (("速度", "速率"), (0, 1, -1, 0, 0, 0, 0), "速度"),
    (("频率",), (0, 0, -1, 0, 0, 0, 0), "频率"),
    (("压强", "压力强度"), (1, -1, -2, 0, 0, 0, 0), "压强"),
    (("重力", "支持力", "摩擦力", "拉力", "推力", "合力", "浮力", "弹力", "压力", "力"),
     (1, 1, -2, 0, 0, 0, 0), "力"),
    (("路程", "距离", "位移", "长度", "高度", "深度", "半径", "直径", "周长", "波长", "厚度"),
     (0, 1, 0, 0, 0, 0, 0), "长度"),
    (("面积",), (0, 2, 0, 0, 0, 0, 0), "面积"),
    (("体积", "容积"), (0, 3, 0, 0, 0, 0, 0), "体积"),
    (("质量",), (1, 0, 0, 0, 0, 0, 0), "质量"),
    (("时间", "周期", "时刻", "时长"), (0, 0, 1, 0, 0, 0, 0), "时间"),
    (("电流",), (0, 0, 0, 1, 0, 0, 0), "电流"),
    (("电压",), (1, 2, -3, -1, 0, 0, 0), "电压"),
    (("电阻",), (1, 2, -3, -2, 0, 0, 0), "电阻"),
    (("电荷量", "电量"), (0, 0, 1, 1, 0, 0, 0), "电荷量"),
    (("电容",), (-1, -2, 4, 2, 0, 0, 0), "电容"),
    (("温度",), (0, 0, 0, 0, 1, 0, 0), "温度"),
    (("物质的量",), (0, 0, 0, 0, 0, 1, 0), "物质的量"),
    (("动量", "冲量"), (1, 1, -1, 0, 0, 0, 0), "动量"),
    (("机械效率", "效率"), ZERO, "效率"),
    (("个数", "数量", "次数", "倍数"), ZERO, "个数"),
]

#: 关键词长的优先（避免"力"吃掉"功率"、"速度"吃掉"加速度"）
_KW_ORDER = sorted(
    ((kw, dim, label) for kws, dim, label in _QUANTITIES for kw in kws),
    key=lambda item: len(item[0]),
    reverse=True,
)

_ASK_RE = re.compile(r"(?:求|问|试求|计算|则|那么|应|需要|是多少|多大|多少)")

#: 题目没写"求/问"时的兜底：结论句常见"…为多少""…是多少"
_NUM_WITH_UNIT_RE = re.compile(r"[-+]?\d+(?:\.\d+)?(?:\s*/\s*\d+)?")
_ANSWER_TAIL_RE = re.compile(r"[-+]?\d+(?:\.\d+)?(?:\s*/\s*\d+)?\s*([^\d]*)$")


def _match_quantity(segment: str) -> tuple[Dim, str] | None:
    """在一小段文字里找**最先出现**的所求量（长关键词优先）。"""
    hits: list[tuple[int, int, Dim, str]] = []
    for kw, dim, label in _KW_ORDER:
        pos = segment.find(kw)
        if pos >= 0:
            hits.append((pos, -len(kw), dim, label))
    if not hits:
        return None
    hits.sort()
    return hits[0][2], hits[0][3]


def _last_quantity(segment: str) -> tuple[Dim, str] | None:
    """问词在量名之后（"速度为多少"）时，取窗口里**最后出现**的量。

    同位置时取更长的关键词（"重力势能"优先于"重力"）。
    """
    hits: list[tuple[int, int, Dim, str]] = []
    for kw, dim, label in _KW_ORDER:
        pos = segment.rfind(kw)
        if pos >= 0:
            hits.append((pos, len(kw), dim, label))
    if not hits:
        return None
    hits.sort()
    return hits[-1][2], hits[-1][3]


def asked_quantity(text: str) -> tuple[Dim, str] | None:
    """从题干推断"题目要求的是哪个物理量"。"""
    # ① 问词之后（"求速度""问通过的路程是多少"）
    for m in _ASK_RE.finditer(text):
        hit = _match_quantity(text[m.end(): m.end() + 24])
        if hit:
            return hit
    # ② 问词之前（"速度为多少""温度是多少"）
    for m in _ASK_RE.finditer(text):
        hit = _last_quantity(text[max(0, m.start() - 24): m.start()])
        if hit:
            return hit
    return None


def _answer_unit(answer: str) -> str | None:
    """取答案里唯一数值后面的单位串；多个数值/无单位 → None（不判）。"""
    text = str(answer or "").strip()
    if not text:
        return None
    numbers = _NUM_WITH_UNIT_RE.findall(text)
    if len(numbers) != 1:
        return None  # 多值答案（"5 m/s，10 m"）语义不明，交给 LLM
    m = _ANSWER_TAIL_RE.search(text)
    if not m:
        return None
    tail = m.group(1).strip()
    # 去掉句末标点/括号说明；剩下的若不是单位形态，parse_unit 会返回 None
    tail = tail.strip("。，,；;、:：!！?？()（）[]【】 \t")
    return tail or None


def check_units(question_text: str, child_answer: str, *, question_latex: str = "") -> dict | None:
    """物理答案的量纲检查。返回 ``{verdict, detail, evidence}`` 或 None（不适用）。"""
    quantity = asked_quantity(question_text)
    if quantity is None:
        return None
    expected_dim, quantity_label = quantity
    unit = _answer_unit(child_answer)
    if not unit:
        return None
    actual_dim = parse_unit(unit)
    if actual_dim is None:
        return None
    if actual_dim == expected_dim:
        return {
            "verdict": "pass",
            "detail": f"答案单位「{unit}」与「{quantity_label}」的量纲一致。",
            "evidence": {
                "quantity": quantity_label,
                "unit": unit,
                "expected_dim": format_dim(expected_dim),
                "actual_dim": format_dim(actual_dim),
            },
        }
    return {
        "verdict": "fail",
        "detail": (
            f"求{quantity_label}，量纲应是 {format_dim(expected_dim)}；"
            f"答案单位「{unit}」的量纲是 {format_dim(actual_dim)}——单位不对，数值再对也不能得分。"
        ),
        "evidence": {
            "quantity": quantity_label,
            "unit": unit,
            "expected_dim": format_dim(expected_dim),
            "actual_dim": format_dim(actual_dim),
        },
    }
