"""LessonSpec contract for video lessons.

The lesson model emits a JSON scene spec; this module is the single boundary that
validates, normalizes, and repairs it before the fixed Remotion renderer sees it.

Why a formal boundary (2026-12-08): the renderer (`remotion/scene_spec.tsx`) is a
fixed, trusted consumer, but the model output is wild. Without a normalizer, an
unknown block silently becomes plain text, a scene can reference missing narration,
and the prompt and the kit can drift (e.g. ``bulb`` vs ``lamp``). This module makes
those degradations explicit diagnostics instead of silent behavior.

Pure: standard library only, no React/Node/IO. The output is a plain dict that is
already compatible with ``scene_spec.tsx`` plus an additive ``spec_version``.
"""

from __future__ import annotations

import re

from dataclasses import dataclass, field
import math
from typing import Any

SPEC_VERSION = 2

MIN_SCENES = 1
MAX_SCENES = 12
PROMPT_SCENE_RANGE = (6, 10)
MAX_BLOCKS = 4
#: 一幕 2–4 拍：一拍一个短句 + 它负责揭示的画面。多了就变成逐字念稿。
MAX_BEATS = 4
#: beats 的 say 拼起来应当就是这一幕的旁白；超出这个比例的偏移视为"重写"，
#: 整组丢弃回退固定 stagger——音画错位比没有演出更糟。
BEAT_SLICE_TOLERANCE = 0.15
#: 末拍之后留白让学习者自己想：0.5–3 秒。太短没作用，太长像卡住。
THINK_MIN_FRAMES = 15
THINK_MAX_FRAMES = 90
#: 整节课的停顿总量上限（6 秒）：1–2 次是节奏，每幕都停就是拖。
MAX_THINK_TOTAL_FRAMES = 180
MAX_BULLETS = 5
MAX_FLOW_STEPS = 5
MAX_TABLE_ROWS = 4
MAX_TABLE_HEADERS = 6
MAX_MODEL_LIMITS = 3
DEFAULT_FRAMES = 180
MIN_FRAMES = 30
MAX_FRAMES = 900

CARD_TONES = {"ink", "soft", "accent", "muted", "blue", "green"}
CARD_TONE_ALIASES = {
    "warm": "accent",
    "red": "accent",
    "orange": "accent",
    "yellow": "accent",
}
CONCEPT_TONES = {"given", "target", "force", "motion", "energy", "aux", "error"}
CHART_TYPES = {"bar", "line"}
CIRCUIT_KINDS = {"battery", "resistor", "lamp", "switch", "meter", "wire"}
CIRCUIT_ALIASES = {
    "bulb": "lamp",
    "light": "lamp",
    "lamp": "lamp",
    "ammeter": "meter",
    "voltmeter": "meter",
}
OPTICS_SCENES = {"lens", "mirror", "refraction"}

#: 地图地名白名单，与 `remotion/kit.tsx` 的 `PLACES` 一一对应。渲染器遇到未知
#: 地名会直接抛错（整片出不来），所以这一层必须先挡下——把"瓦坎达"变成一个可
#: 回喂给模型的警告，而不是一次出片失败。两边一致性由测试解析 kit.tsx 校验。
MAP_PLACES = {
    "北京", "天津", "上海", "南京", "广州", "香港", "澳门", "武昌", "武汉", "长沙",
    "南昌", "瑞金", "井冈山", "遵义", "延安", "重庆", "西安", "沈阳", "旅顺", "大连",
    "威海", "青岛", "台北", "台湾", "福州", "厦门", "宁波", "杭州", "金田", "桂林",
    "成都", "昆明", "贵阳", "济南", "太原", "哈尔滨", "长春", "西柏坡", "卢沟桥", "徐州",
    "锦州", "拉萨", "乌鲁木齐", "兰州", "海口", "汕头", "大渡河", "赤水", "吴淞口", "虎门",
}

MAX_PEDIGREE_PEOPLE = 12
MAX_TIMELINE_EVENTS = 8
MAX_TIMELINE_ERAS = 3
MAX_MAP_PLACES = 8
MAX_MAP_ROUTES = 3
MAX_LABELED_PARTS = 6
MAX_TREE_DEPTH = 4
MAX_BASE_LABEL_CHARS = 6

#: 结构图的"底图 + 矢量标注"模式里，标注点只说到方位，不说像素。
#: 键是归一化后的方位词，值是底图内的相对位置（0–1，左上角为原点）。
#:
#: 为什么不收像素：底图是生成出来的，模型写下坐标时那张图还不存在，
#: 任何具体像素都是猜的。改成"把一个标注放到哪个方位"之后，同一句话
#: 会同时交给画图模型（构图要求）和渲染器（引线落点），两边遵守同一个
#: 约定——图在左上画了细胞核，引线就在左上指过去。方位只有九选一，
#: 指错也最多错九分之一，不会指到隔壁结构上。
LABEL_WHERE: dict[str, tuple[float, float]] = {
    "lefttop": (0.20, 0.22),
    "midtop": (0.50, 0.18),
    "righttop": (0.80, 0.22),
    "leftmid": (0.18, 0.50),
    "center": (0.50, 0.50),
    "rightmid": (0.82, 0.50),
    "leftbottom": (0.20, 0.78),
    "midbottom": (0.50, 0.82),
    "rightbottom": (0.80, 0.78),
}

#: 方位词别名 → 九宫格键。模型中英文混写、用 `topLeft` 还是 `left-top` 都行，
#: 但不在表里的一律不认（宁可退化成"按顺序铺"，也不要把"中间"猜到"上中"）。
LABEL_WHERE_ALIASES: dict[str, str] = {
    "左上": "lefttop", "左上方": "lefttop", "topleft": "lefttop", "upperleft": "lefttop",
    "上中": "midtop", "中上": "midtop", "上方中间": "midtop", "top": "midtop", "upper": "midtop",
    "topcenter": "midtop", "topmiddle": "midtop",
    "右上": "righttop", "右上方": "righttop", "topright": "righttop", "upperright": "righttop",
    "左中": "leftmid", "左": "leftmid", "左侧中部": "leftmid", "left": "leftmid",
    "midleft": "leftmid", "middleleft": "leftmid", "centerleft": "leftmid", "centreleft": "leftmid",
    "中": "center", "中间": "center", "中心": "center", "正中": "center", "middle": "center",
    "center": "center", "centre": "center",
    "右中": "rightmid", "右": "rightmid", "右侧中部": "rightmid", "right": "rightmid",
    "midright": "rightmid", "middleright": "rightmid", "centerright": "rightmid",
    "左下": "leftbottom", "左下方": "leftbottom", "bottomleft": "leftbottom", "lowerleft": "leftbottom",
    "中下": "midbottom", "下": "midbottom", "下方中间": "midbottom", "bottom": "midbottom",
    "bottomcenter": "midbottom", "bottommiddle": "midbottom", "lower": "midbottom",
    "右下": "rightbottom", "右下方": "rightbottom", "bottomright": "rightbottom", "lowerright": "rightbottom",
}

#: 底图在 760 × 480 中央设计框里的位置。这块图的画布其实是整个内容列
#: （1680，viewBox 左移半列），所以 620 宽的底图两侧各还有 500px 给标注文字。
#: 画布加宽是 `figures.tsx` 的 LabeledFigure 自己做的事，Python 不感知；
#: 但这个框必须与 scene_spec.tsx 的默认 body 一致（见比对测试）。
BASE_BOX = {"x": 70.0, "y": 60.0, "w": 620.0, "h": 360.0}
MAX_TREE_BRANCHES = 6
MAX_VENN_CIRCLES = 3
VENN_REGION_KEYS = {"a", "b", "c", "ab", "ac", "bc", "abc"}

#: 七种"学科图元"。它们在 `remotion/kit.tsx` 里早有实现，缺的只是这一层校验：
#: 不认识的 type 会落到"未知块 → 文本"，图直接变成一段话（生物/地理/历史三科
#: 因此一直是零）。注意这里用小写，因为 `_normalize_block` 已经 lower() 过。
SUBJECT_BLOCK_KINDS = {
    "pedigree", "particle", "timeline", "chinamap", "labeled", "tree", "venn",
}

_GEOMETRY_MAX_X = 760.0
_GEOMETRY_MAX_Y = 480.0


@dataclass(frozen=True)
class SpecDiagnostic:
    """One repair or rejection decision made while normalizing a spec."""

    severity: str  # info | warn | error
    code: str
    path: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "severity": self.severity,
            "code": self.code,
            "path": self.path,
            "message": self.message,
        }


@dataclass
class NormalizedLessonSpec:
    """A renderable spec (or ``None`` when too little survived) plus diagnostics."""

    spec: dict[str, Any] | None
    diagnostics: list[SpecDiagnostic] = field(default_factory=list)

    def error_messages(self) -> list[str]:
        return [d.message for d in self.diagnostics if d.severity == "error"]

    def warning_messages(self) -> list[str]:
        return [d.message for d in self.diagnostics if d.severity == "warn"]


def _diag(
    diagnostics: list[SpecDiagnostic],
    severity: str,
    code: str,
    path: str,
    message: str,
) -> None:
    diagnostics.append(SpecDiagnostic(severity, code, path, message))


def _text(value: Any, limit: int | None = None) -> str:
    if isinstance(value, str):
        text = value.strip()
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        text = str(value)
    else:
        return ""
    return text[:limit] if limit else text


def _number(value: Any, default: float | None = None) -> float | None:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return default
    return default


def _integer(value: Any, default: int | None = None) -> int | None:
    number = _number(value)
    if number is None:
        return default
    return int(number)


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _string_list(value: Any, *, limit: int | None = None) -> list[str]:
    items = [_text(item) for item in _list(value)]
    items = [item for item in items if item]
    return items[:limit] if limit else items


def _dedupe(values: list[Any]) -> list[Any]:
    out: list[Any] = []
    for value in values:
        if value not in out:
            out.append(value)
    return out


def _normalize_block(
    raw: Any, path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Validate one block; return a renderer-safe dict or drop it with a diagnostic."""
    if not isinstance(raw, dict):
        text = _text(raw)
        if text:
            _diag(diagnostics, "warn", "non-object-block", path, "Block was not an object; treated as text.")
            return {"type": "text", "text": text}
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a non-object block.")
        return None

    kind = _text(raw.get("type"), 24).lower() or "text"

    if kind == "text":
        text = _text(raw.get("text") or raw.get("value"))
        if not text:
            _diag(diagnostics, "warn", "invalid-block", path, "Dropped an empty text block.")
            return None
        if len(text) > 200:
            _diag(
                diagnostics, "warn", "long-text", path,
                f"Text block is {len(text)} chars; the renderer may clip it below 120 chars.",
            )
        return {"type": "text", "text": text}

    if kind == "formula":
        latex = _text(raw.get("latex") or raw.get("text"))
        if not latex:
            _diag(diagnostics, "warn", "invalid-block", path, "Dropped an empty formula block.")
            return None
        return {"type": "formula", "latex": latex}

    if kind == "bullets":
        items = _string_list(raw.get("items"), limit=MAX_BULLETS)
        if len(_list(raw.get("items"))) > MAX_BULLETS:
            _diag(diagnostics, "info", "clamped", path, f"Bullets trimmed to {MAX_BULLETS}.")
        if not items:
            _diag(diagnostics, "warn", "invalid-block", path, "Dropped an empty bullets block.")
            return None
        return {"type": "bullets", "items": items}

    if kind == "card":
        title = _text(raw.get("title"), 80)
        text = _text(raw.get("text") or raw.get("body"))
        if not title and not text:
            _diag(diagnostics, "warn", "invalid-block", path, "Dropped an empty card block.")
            return None
        tone = _text(raw.get("tone"), 12).lower()
        tone = CARD_TONE_ALIASES.get(tone, tone)
        if tone not in CARD_TONES:
            tone = "accent"
        return {"type": "card", "title": title, "text": text, "tone": tone}

    if kind == "flow":
        steps: list[dict[str, str]] = []
        for index, item in enumerate(_list(raw.get("steps"))):
            if isinstance(item, str):
                title = _text(item, 80)
                detail = ""
            elif isinstance(item, dict):
                title = _text(item.get("title") or item.get("text"), 80)
                detail = _text(item.get("detail"), 160)
            else:
                continue
            if title:
                steps.append({"title": title, "detail": detail})
            if len(steps) >= MAX_FLOW_STEPS:
                break
        if len(_list(raw.get("steps"))) > MAX_FLOW_STEPS:
            _diag(diagnostics, "info", "clamped", path, f"Flow steps trimmed to {MAX_FLOW_STEPS}.")
        if not steps:
            _diag(diagnostics, "warn", "invalid-block", path, "Dropped an empty flow block.")
            return None
        return {"type": "flow", "steps": steps}

    if kind == "table":
        headers = _string_list(raw.get("headers"), limit=MAX_TABLE_HEADERS)
        rows: list[list[str]] = []
        for row in _list(raw.get("rows")):
            if not isinstance(row, list):
                continue
            cells = [_text(cell) for cell in row[:MAX_TABLE_HEADERS]]
            rows.append(cells)
            if len(rows) >= MAX_TABLE_ROWS:
                break
        if len(_list(raw.get("rows"))) > MAX_TABLE_ROWS:
            _diag(diagnostics, "info", "clamped", path, f"Table rows trimmed to {MAX_TABLE_ROWS}.")
        if not headers and not rows:
            _diag(diagnostics, "warn", "invalid-block", path, "Dropped an empty table block.")
            return None
        return {"type": "table", "headers": headers, "rows": rows}

    if kind == "chart":
        chart_type = _text(raw.get("chartType"), 12).lower()
        if chart_type not in CHART_TYPES:
            chart_type = "bar"
        # Never filter labels/values independently or truncate to the shortest
        # series: one missing observation would move every later value left.
        labels = [_text(label) for label in _list(raw.get("labels"))]
        series: list[dict[str, Any]] = []
        for item in _list(raw.get("series")) or [raw]:
            if not isinstance(item, dict):
                series.clear()
                break
            try:
                values = [_number(v) for v in _list(item.get("values"))]
            except OverflowError:
                values = []
            if (not labels or not all(labels) or len(values) != len(labels)
                    or any(v is None or not math.isfinite(v) for v in values)):
                series.clear()
                break
            series.append({"label": _text(item.get("label"), 40), "values": values})
        if not series:
            _diag(diagnostics, "error", "chart-data-mismatch", path,
                  f"{path} 的标签与各组数值未逐项对齐。按题面恢复原顺序，不能删掉中间缺项或补零；数据不足时改用表格并标明缺测。")
            return None
        return {
            "type": "chart",
            "chartType": chart_type,
            "labels": labels,
            "series": series,
            "yLabel": _text(raw.get("yLabel"), 40),
        }

    if kind == "numberline":
        low = _number(raw.get("min"), 0.0)
        high = _number(raw.get("max"), 10.0)
        if low is None:
            low = 0.0
        if high is None:
            high = 10.0
        if low >= high:
            _diag(diagnostics, "warn", "invalid-block", path, "Number line min >= max; swapped.")
            low, high = high, low
            if low == high:
                high = low + 1
        step = _number(raw.get("step"), 1.0) or 1.0
        if step <= 0:
            step = 1.0
        points: list[dict[str, Any]] = []
        for item in _list(raw.get("points")):
            if isinstance(item, dict):
                raw_value = item.get("v")
                if raw_value is None:
                    raw_value = item.get("value")
                value = _number(raw_value)
                if value is None:
                    continue
                point = {"v": value}
                label = _text(item.get("label"), 20)
                if label:
                    point["label"] = label
                tone = _text(item.get("tone"), 12)
                if tone in CONCEPT_TONES:
                    point["tone"] = tone
                points.append(point)
            else:
                value = _number(item)
                if value is not None:
                    points.append({"v": value})
        highlight: list[float] = []
        for item in _list(raw.get("highlight"))[:2]:
            value = _number(item)
            if value is not None:
                highlight.append(value)
        block = {
            "type": "numberline",
            "min": low,
            "max": high,
            "step": step,
            "points": points,
        }
        if len(highlight) == 2:
            block["highlight"] = highlight
        return block

    # `kind` 已经 lower() 过（见本函数开头），别拿驼峰名来比：这行原来写的是
    # `"chemEq"`，永远不命中，化学方程式从 2026-11-24 起一直被当成未知块丢掉。
    if kind == "chemeq":
        left = _string_list(raw.get("left"))
        right = _string_list(raw.get("right"))
        if not left and not right:
            _diag(diagnostics, "warn", "invalid-block", path, "Dropped an empty chemEq block.")
            return None
        return {
            "type": "chemEq",
            "left": left,
            "right": right,
            "above": _text(raw.get("above"), 40),
            "below": _text(raw.get("below"), 40),
        }

    if kind == "illustration":
        # 模型只写意图，不写来源：`src`/`url` 一律不复制，否则模型编出来的地址
        # 会直接进渲染器的 <img src>，那是唯一能绕过白名单的网络入口。
        prompt = _text(raw.get("prompt"), 400)
        if not prompt:
            _diag(
                diagnostics,
                "warn",
                "invalid-block",
                path,
                "Dropped an illustration block with no prompt.",
            )
            return None
        return {
            "type": "illustration",
            "prompt": prompt,
            # 4 个、每个 8 字：图会缩到约 900px 宽上屏，画在图里的字越少越大，
            # 标注一多就变成一片糊。与 `labeled` 的矢量标注同口径。
            "labels": [label[:8] for label in _string_list(raw.get("labels"), limit=4)],
            "alt": _text(raw.get("alt"), 80),
        }

    if kind == "geometry":
        points: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in _list(raw.get("points")):
            if not isinstance(item, dict):
                continue
            point_id = _text(item.get("id"), 12)
            x = _number(item.get("x"))
            y = _number(item.get("y"))
            if not point_id or point_id in seen or x is None or y is None:
                continue
            clamped_x = min(_GEOMETRY_MAX_X, max(0.0, x))
            clamped_y = min(_GEOMETRY_MAX_Y, max(0.0, y))
            if (clamped_x, clamped_y) != (x, y):
                _diag(
                    diagnostics, "info", "geometry-clamped", path,
                    f"Point {point_id} clamped into the 760x480 canvas.",
                )
            point = {"id": point_id, "x": clamped_x, "y": clamped_y}
            label = _text(item.get("label"), 20)
            if label:
                point["label"] = label
            points.append(point)
            seen.add(point_id)
        if len(points) < 2:
            _diag(diagnostics, "warn", "invalid-block", path, "Dropped geometry with fewer than 2 points.")
            return None
        segments: list[dict[str, Any]] = []
        for item in _list(raw.get("segments")):
            if not isinstance(item, dict):
                continue
            start = _text(item.get("from"), 12)
            end = _text(item.get("to"), 12)
            if start in seen and end in seen and start != end:
                segment = {"from": start, "to": end}
                style = _text(item.get("style"), 10)
                if style in {"solid", "dashed", "aux"}:
                    segment["style"] = style
                label = _text(item.get("label"), 20)
                if label:
                    segment["label"] = label
                segments.append(segment)
        circles: list[dict[str, Any]] = []
        for item in _list(raw.get("circles")):
            if not isinstance(item, dict):
                continue
            center = _text(item.get("center"), 12)
            if center not in seen:
                continue
            circle = {"center": center}
            radius = _number(item.get("r"))
            if radius is not None and radius > 0:
                circle["r"] = radius
            through = _text(item.get("through"), 12)
            if through in seen:
                circle["through"] = through
            style = _text(item.get("style"), 10)
            if style in {"solid", "dashed", "aux"}:
                circle["style"] = style
            circles.append(circle)
        angles: list[dict[str, Any]] = []
        for item in _list(raw.get("angles")):
            if not isinstance(item, dict):
                continue
            vertex = _text(item.get("vertex"), 12)
            start = _text(item.get("from"), 12)
            end = _text(item.get("to"), 12)
            if vertex in seen and start in seen and end in seen:
                angle = {"vertex": vertex, "from": start, "to": end}
                degree = _number(item.get("deg"))
                if degree is not None:
                    angle["deg"] = degree
                if item.get("right"):
                    angle["right"] = True
                label = _text(item.get("label"), 20)
                if label:
                    angle["label"] = label
                angles.append(angle)
        block: dict[str, Any] = {
            "type": "geometry",
            "points": points,
            "segments": segments,
            "circles": circles,
            "angles": angles,
        }
        motion = raw.get("motion")
        if motion is not None and block["type"] == "geometry":
            valid = False
            if isinstance(motion, dict) and motion.get("kind") in ("translate","rotate","reflect","scale"):
                order = motion.get("vertices")
                if (isinstance(order, list) and len(order) == len(points) == 3
                        and all(isinstance(v,str) and len(v)<=3 for v in order)
                        and set(order) == seen and not circles and not angles):
                    mapping = {p["id"]:p for p in points}
                    a,b,c = [mapping[v] for v in order]
                    area = (b["x"]-a["x"])*(c["y"]-a["y"])-(c["x"]-a["x"])*(b["y"]-a["y"])
                    edges = {frozenset((e["from"], e["to"])) for e in segments}
                    if abs(area)>1e-8 and len(edges)==3 and all(not e.get("label") and e.get("style","solid")=="solid" for e in segments):
                        kind = motion["kind"]
                        allowed = {"translate":{"vector"}, "rotate":{"degrees","center"},
                                   "scale":{"factor","center"}, "reflect":set()}[kind]
                        valid = not (motion.keys() - allowed - {"kind","vertices"})
                        if kind == "scale" and "factor" not in motion:
                            valid = False
                        for key in allowed.intersection(motion):
                            value = motion[key]
                            if key in ("center", "vector"):
                                valid = valid and isinstance(value,list) and len(value)==2 and all(
                                    type(v) in (int,float) and -10000 <= v <= 10000 for v in value)
                            elif key == "factor":
                                valid = valid and type(value) in (int,float) and 0.1 <= value <= 5
                            else:
                                valid = valid and type(value) in (int,float) and -360 <= value <= 360
                        if valid:
                            block["motion"] = dict(motion,vertices=list(order))
            if not valid:
                _diag(diagnostics, "warn", "invalid-triangle-motion", path, "Check triangle, ordered IDs and motion parameters (factor 0.1–5, degrees ±360, coordinates ±10000). Retained static diagram.")
        checks = [dict(item) for item in _list(raw.get("checks"))[:16] if isinstance(item, dict)]
        if checks:
            block["checks"] = checks
        return block

    if kind == "circuit":
        parts: list[dict[str, Any]] = []
        for index, item in enumerate(_list(raw.get("parts"))):
            if not isinstance(item, dict):
                continue
            part_path = f"{path}.parts[{index}]"
            raw_kind = _text(item.get("kind"), 20).lower()
            mapped = CIRCUIT_ALIASES.get(raw_kind, raw_kind)
            if mapped not in CIRCUIT_KINDS:
                _diag(diagnostics, "warn", "invalid-circuit-part", part_path, f"Unknown part kind {raw_kind!r} dropped.")
                continue
            if mapped == "wire":
                points: list[list[float]] = []
                for point in _list(item.get("points")):
                    if isinstance(point, (list, tuple)) and len(point) == 2:
                        x = _number(point[0])
                        y = _number(point[1])
                        if x is not None and y is not None:
                            points.append([x, y])
                if len(points) < 2:
                    _diag(
                        diagnostics, "warn", "invalid-circuit-part", part_path,
                        "Wire needs at least two [x, y] points; dropped.",
                    )
                    continue
                parts.append({"kind": "wire", "points": points})
                continue
            x = _number(item.get("x"))
            y = _number(item.get("y"))
            if x is None or y is None:
                _diag(diagnostics, "warn", "invalid-circuit-part", part_path, "Part without x/y dropped.")
                continue
            part: dict[str, Any] = {"kind": mapped, "x": x, "y": y}
            rotation = _integer(item.get("rot"))
            if rotation in (0, 90, 180, 270):
                part["rot"] = rotation
            comp_id = _text(item.get("id"), 24)
            if comp_id:
                part["id"] = comp_id
            label = _text(item.get("label"), 24)
            if label:
                part["label"] = label
            for field in ("voltage", "resistance"):
                if field in item:
                    value = _number(item.get(field))
                    if value is not None and value > 0:
                        part[field] = round(value, 6)
                    else:
                        _diag(
                            diagnostics,
                            "warn",
                            "circuit-value-dropped",
                            part_path,
                            f"Circuit part {field} must be a positive number; dropped.",
                        )
            if mapped == "switch":
                part["closed"] = bool(item.get("closed"))
            if mapped == "meter":
                meter = _text(item.get("meter"), 1).upper()
                if meter not in {"A", "V"}:
                    meter = "A"
                    _diag(
                        diagnostics, "info", "circuit-meter-default", part_path,
                        "Meter without 'A'/'V' defaults to A.",
                    )
                part["meter"] = meter
                if raw_kind == "voltmeter":
                    part["meter"] = "V"
                elif raw_kind == "ammeter":
                    part["meter"] = "A"
            parts.append(part)
        if not any(part["kind"] != "wire" for part in parts):
            _diag(diagnostics, "warn", "invalid-block", path, "Dropped a circuit with no non-wire parts.")
            return None
        block: dict[str, Any] = {"type": "circuit", "parts": parts}
        checks: list[dict[str, Any]] = []
        for index, item in enumerate(_list(raw.get("checks"))[:16]):
            if not isinstance(item, dict):
                continue
            kind = _text(item.get("kind"), 24)
            if kind == "total_current":
                kind = "current"
            if kind not in {"current", "branch_current", "voltage", "total_resistance"}:
                _diag(
                    diagnostics,
                    "warn",
                    "circuit-check-dropped",
                    f"{path}.checks[{index}]",
                    f"Drop circuit check: unsupported kind {kind!r}.",
                )
                continue
            expected = _number(item.get("value"))
            if expected is None or expected < 0:
                _diag(
                    diagnostics,
                    "warn",
                    "circuit-check-dropped",
                    f"{path}.checks[{index}]",
                    "Drop circuit check: needs a non-negative numeric value.",
                )
                continue
            check: dict[str, Any] = {"kind": kind, "value": round(expected, 6)}
            if kind in {"branch_current", "voltage"}:
                target = _text(item.get("target"), 40)
                if not target:
                    _diag(
                        diagnostics,
                        "warn",
                        "circuit-check-dropped",
                        f"{path}.checks[{index}]",
                        "Drop circuit check: branch_current/voltage needs a component target.",
                    )
                    continue
                check["target"] = target
            tol = _number(item.get("tol"))
            if tol is not None and tol > 0:
                check["tol"] = round(tol, 6)
            checks.append(check)
        if checks:
            block["checks"] = checks
        for field in ("title", "caption"):
            value = _text(raw.get(field), 120)
            if value:
                block[field] = value
        return block

    if kind == "optics":
        scene = _text(raw.get("scene"), 16).lower()
        if scene not in OPTICS_SCENES:
            scene = "lens"
        block: dict[str, Any] = {"type": "optics", "scene": scene}
        lens = _text(raw.get("lens"), 12).lower()
        if lens in {"convex", "concave"}:
            block["lens"] = lens
        for key in ("focal", "objectDistance", "objectHeight", "mirrorHeight",
                    "n1", "n2", "incidence"):
            value = _number(raw.get(key))
            if value is not None:
                block[key] = value
        if isinstance(raw.get("showAnswer"), bool):
            block["showAnswer"] = raw["showAnswer"]
        return block

    if kind == "solid":
        return _normalize_solid_block(raw, path, diagnostics)

    if kind == "plot":
        return _normalize_plot_block(raw, path, diagnostics)

    if kind == "force":
        return _normalize_force_block(raw, path, diagnostics)

    if kind in {"column-arithmetic", "column_arithmetic", "columnarithmetic"}:
        return _normalize_column_arithmetic_block(raw, path, diagnostics)

    if kind in SUBJECT_BLOCK_KINDS:
        return _normalize_subject_block(kind, raw, path, diagnostics)

    fallback = _text(raw.get("text") or raw.get("latex") or raw.get("value"))
    if fallback:
        _diag(
            diagnostics, "warn", "unknown-block", path,
            f"Unknown block type {kind!r}; rendered as text.",
        )
        return {"type": "text", "text": fallback}
    _diag(diagnostics, "warn", "invalid-block", path, f"Dropped unknown block type {kind!r}.")
    return None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


FORCE_DIRS = {"down", "up", "left", "right", "normal", "alongDown", "alongUp", "horizontal"}
MAX_SOLID_POINTS = 24
MAX_SOLID_EDGES = 64
MAX_PLOT_SERIES = 6
MAX_PLOT_POINTS = 200
MAX_FORCE_ARROWS = 12


def _normalize_solid_block(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """3D wireframe (solid geometry / spatial vectors): points, edges, faces."""
    points: list[dict[str, Any]] = []
    lookup: set[str] = set()
    for index, item in enumerate(_list(raw.get("points"))[:MAX_SOLID_POINTS]):
        if not isinstance(item, dict):
            continue
        point_id = _text(item.get("id") or item.get("name"), 24)
        at = item.get("at")
        if (
            not point_id
            or point_id in lookup
            or not (isinstance(at, list) and len(at) == 3 and all(_number(v) is not None for v in at))
            or max(abs(float(v)) for v in at) > 10000
        ):
            _diag(
                diagnostics, "warn", "solid-point-dropped", f"{path}.points[{index}]",
                "Drop solid point: needs unique id and [x, y, z] finite coordinates.",
            )
            continue
        lookup.add(point_id)
        point: dict[str, Any] = {"id": point_id, "at": [round(float(v), 3) for v in at]}
        label = _text(item.get("label"), 24)
        if label:
            point["label"] = label
        points.append(point)
    if len(points) < 2:
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a solid block with fewer than two points.")
        return None

    edges: list[dict[str, Any]] = []
    for index, item in enumerate(_list(raw.get("edges"))[:MAX_SOLID_EDGES]):
        if not isinstance(item, dict):
            continue
        source, target = _text(item.get("from"), 24), _text(item.get("to"), 24)
        if not source or not target or source not in lookup or target not in lookup or source == target:
            _diag(
                diagnostics, "warn", "solid-edge-dropped", f"{path}.edges[{index}]",
                "Drop solid edge: endpoints must be two existing point ids.",
            )
            continue
        edge: dict[str, Any] = {"from": source, "to": target}
        style = _text(item.get("style"), 12).lower()
        if style in {"solid", "dashed"}:
            edge["style"] = style
        label = _text(item.get("label"), 24)
        if label:
            edge["label"] = label
        edges.append(edge)
    if not edges:
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a solid block with no valid edges.")
        return None

    faces: list[dict[str, Any]] = []
    for index, item in enumerate(_list(raw.get("faces"))[:12]):
        if not isinstance(item, dict):
            continue
        ids = [str(x).strip() for x in _list(item.get("ids")) if str(x).strip()]
        if len(ids) < 3 or any(pid not in lookup for pid in ids):
            _diag(
                diagnostics, "warn", "solid-face-dropped", f"{path}.faces[{index}]",
                "Drop solid face: ids must name at least three existing points.",
            )
            continue
        face: dict[str, Any] = {"ids": ids}
        opacity = _number(item.get("opacity"))
        if opacity is not None:
            face["opacity"] = _clamp(opacity, 0.0, 0.8)
        faces.append(face)

    block: dict[str, Any] = {"type": "solid", "points": points, "edges": edges}
    if faces:
        block["faces"] = faces
    view_raw = raw.get("view")
    if isinstance(view_raw, dict):
        view: dict[str, float] = {}
        for key, low, high in (("yaw", -180.0, 180.0), ("pitch", -80.0, 80.0), ("zoom", 0.4, 3.0)):
            value = _number(view_raw.get(key))
            if value is not None:
                view[key] = _clamp(value, low, high)
        if view:
            block["view"] = view
    targets: list[dict[str, Any]] = []
    for index, item in enumerate(_list(raw.get("targets"))[:8]):
        if not isinstance(item, dict):
            continue
        source, target = _text(item.get("from"), 24), _text(item.get("to"), 24)
        if source in lookup and target in lookup and source != target:
            entry: dict[str, Any] = {"from": source, "to": target}
            label = _text(item.get("label"), 24)
            if label:
                entry["label"] = label
            targets.append(entry)
    if targets:
        block["targets"] = targets
    if raw.get("autoHidden") is True:
        block["autoHidden"] = True
    axes_raw = raw.get("axes")
    if isinstance(axes_raw, dict):
        origin = _text(axes_raw.get("origin"), 24)
        length = _number(axes_raw.get("length"))
        if origin in lookup and length is not None and 0 < length <= 1000:
            axes: dict[str, Any] = {"origin": origin, "length": round(length, 3)}
            labels = [_text(item, 8) for item in _list(axes_raw.get("labels"))[:3]]
            labels = [item for item in labels if item]
            if len(labels) == 3:
                axes["labels"] = labels
            ticks = _integer(axes_raw.get("ticks"))
            if ticks is not None and 0 < ticks <= 20:
                axes["ticks"] = ticks
            block["axes"] = axes
        else:
            _diag(
                diagnostics, "warn", "solid-axes-dropped", f"{path}.axes",
                "Drop axes: origin must be an existing point id and length a positive number.",
            )
    cross_raw = raw.get("crossSection")
    if isinstance(cross_raw, dict):
        plane = [_text(item, 24) for item in _list(cross_raw.get("plane"))]
        plane = [item for item in plane if item]
        if len(plane) == 3 and len(set(plane)) == 3 and all(item in lookup for item in plane):
            cross: dict[str, Any] = {"plane": plane}
            label = _text(cross_raw.get("label"), 24)
            if label:
                cross["label"] = label
            block["crossSection"] = cross
        else:
            _diag(
                diagnostics, "warn", "solid-cross-section-dropped", f"{path}.crossSection",
                "Drop crossSection: plane must name three distinct existing point ids.",
            )
    checks = [dict(item) for item in _list(raw.get("checks"))[:24] if isinstance(item, dict)]
    if checks:
        block["checks"] = checks
    for field in ("title", "caption"):
        text = _text(raw.get(field), 160)
        if text:
            block[field] = text
    return block


def _plot_sample_mismatch(expression: str, points: list[list[float]]) -> str | None:
    """First point whose y disagrees with the expression (2% / 0.1 tolerance)."""
    from deeptutor.services.math_expr import sample_value

    checked = 0
    for x, y in points:
        expected = sample_value(expression, x)
        if expected is None:
            continue
        checked += 1
        tolerance = max(0.1, abs(expected) * 0.02)
        if abs(expected - y) > tolerance:
            return f"x={x:g}: points give y={y:g}, expression gives y={expected:.4g}"
    if checked == 0:
        return "expression has no real value at any supplied point's x"
    return None


def _normalize_plot_block(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Curve plot (functions / physical relationships) with deterministic axes.

    A series may carry an ``expression`` (preferred): the backend samples it
    deterministically over xRange, splits undefined points/jumps into
    segments, and checks any supplied points against the formula. Hand-written
    ``points`` remain supported for measured data.
    """
    from deeptutor.services.math_expr import ExpressionError, sample_curve

    x_range_raw = raw.get("xRange")
    x_range: list[float] | None = None
    if (
        isinstance(x_range_raw, list)
        and len(x_range_raw) == 2
        and _number(x_range_raw[0]) is not None
        and _number(x_range_raw[1]) is not None
        and float(x_range_raw[0]) < float(x_range_raw[1])
    ):
        x_range = [float(x_range_raw[0]), float(x_range_raw[1])]

    series: list[dict[str, Any]] = []
    for index, item in enumerate(_list(raw.get("series"))[:MAX_PLOT_SERIES]):
        if not isinstance(item, dict):
            continue
        label = _text(item.get("label"), 40) or f"y{index + 1}"
        dashed = item.get("dashed") if isinstance(item.get("dashed"), bool) else None
        points: list[list[float]] = []
        for pair in _list(item.get("points"))[:MAX_PLOT_POINTS]:
            if (
                isinstance(pair, list)
                and len(pair) == 2
                and _number(pair[0]) is not None
                and _number(pair[1]) is not None
            ):
                points.append([round(float(pair[0]), 4), round(float(pair[1]), 4)])
        points.sort(key=lambda p: p[0])
        expression = _text(item.get("expression") or item.get("expr"), 160)

        if expression:
            sample_range = x_range
            if sample_range is None and len(points) >= 2:
                sample_range = [points[0][0], max(points[-1][0], points[0][0] + 1e-6)]
            if sample_range is None:
                sample_range = [-5.0, 5.0]
            try:
                segments = sample_curve(
                    expression, sample_range[0], sample_range[1], samples=61
                )
            except ExpressionError as exc:
                _diag(
                    diagnostics, "error", "plot-expression-invalid",
                    f"{path}.series[{index}].expression",
                    f"Plot expression could not be evaluated: {exc}. "
                    "Use a formula in x (e.g. x^2-2x-3) or supply sampled points.",
                )
                segments = []
            if segments:
                if len(points) >= 2:
                    mismatch = _plot_sample_mismatch(expression, points)
                    if mismatch:
                        _diag(
                            diagnostics, "error", "plot-points-mismatch",
                            f"{path}.series[{index}].points",
                            f"Plot points disagree with the expression ({mismatch}); "
                            "the expression-derived curve is used — keep only the expression.",
                        )
                if x_range is None:
                    x_range = sample_range
                for segment in segments:
                    if len(series) >= 8:
                        _diag(
                            diagnostics, "warn", "plot-series-clamped", path,
                            "Plot exceeded 8 curves after splitting; extra segments dropped.",
                        )
                        break
                    entry: dict[str, Any] = {
                        "label": label,
                        "points": segment,
                        "expression": expression,
                    }
                    if dashed is not None:
                        entry["dashed"] = dashed
                    series.append(entry)
                continue
            # Un-evaluable expression: fall back to explicit points if present.
        if len(points) < 2:
            _diag(
                diagnostics, "warn", "plot-series-dropped", f"{path}.series[{index}]",
                "Drop plot series: needs an evaluable expression or at least two numeric [x, y] points.",
            )
            continue
        entry = {"label": label, "points": points}
        if dashed is not None:
            entry["dashed"] = dashed
        series.append(entry)
    if not series:
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a plot block with no usable series.")
        return None
    xs = [p[0] for s in series for p in s["points"]]
    ys = [p[1] for s in series for p in s["points"]]
    if x_range is None:
        x_range = [min(xs), max(xs) if max(xs) > min(xs) else min(xs) + 1.0]
        _diag(diagnostics, "info", "plot-range-default", f"{path}.xRange", "Derived xRange from sample points.")
    y_range_raw = raw.get("yRange")
    if (
        isinstance(y_range_raw, list)
        and len(y_range_raw) == 2
        and _number(y_range_raw[0]) is not None
        and _number(y_range_raw[1]) is not None
        and float(y_range_raw[0]) < float(y_range_raw[1])
    ):
        y_range = [float(y_range_raw[0]), float(y_range_raw[1])]
    else:
        lo, hi = min(ys), max(ys)
        if any("expression" in s for s in series):
            # An asymptote's near-pole samples would flatten the whole curve;
            # clip the auto yRange to a robust percentile when they dominate.
            magnitudes = sorted(abs(v) for v in ys if v != 0)
            if magnitudes:
                p90 = magnitudes[min(len(magnitudes) - 1, int(len(magnitudes) * 0.9))]
                limit = max(1.0, p90 * 1.5)
                if max(abs(lo), abs(hi)) > max(10.0, limit * 2):
                    lo = max(lo, -limit)
                    hi = min(hi, limit)
        if hi <= lo:
            lo, hi = lo - 1.0, hi + 1.0
        pad = (hi - lo) * 0.12
        y_range = [round(lo - pad, 3), round(hi + pad, 3)]
    block: dict[str, Any] = {
        "type": "plot",
        "xRange": x_range,
        "yRange": y_range,
        "series": series,
    }
    for field in ("title", "caption", "xLabel", "yLabel"):
        text = _text(raw.get(field), 80)
        if text:
            block[field] = text
    from deeptutor.services.figure_math import fit_intersections

    # A nonuniform projection changes angles even when the samples are correct.
    labels = " ".join([block.get("title", ""), block.get("caption", ""),
                       *(s["label"] for s in block["series"])])
    if re.search(r"垂直|中垂线|直角|正交|⊥|perpendicular|orthogonal", labels, re.I):
        block["equalScale"] = True
    problem = fit_intersections(block)
    if problem:
        _diag(diagnostics, "error", "plot-relationship", path, problem)
    return block


def _normalize_force_block(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Mechanics force diagram (semantic directions, consistent magnitudes)."""
    forces: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(_list(raw.get("forces"))[:MAX_FORCE_ARROWS]):
        if not isinstance(item, dict):
            continue
        fid = _text(item.get("id"), 24)
        if not fid or fid in seen:
            _diag(
                diagnostics, "warn", "force-arrow-dropped", f"{path}.forces[{index}]",
                "Drop force arrow: needs a unique non-empty id.",
            )
            continue
        seen.add(fid)
        mag = _number(item.get("mag"))
        if mag is None or mag <= 0:
            mag = 1.0
        direction = _text(item.get("dir"), 16)
        deg = _number(item.get("deg"))
        if direction not in FORCE_DIRS and deg is None:
            _diag(
                diagnostics, "warn", "force-arrow-dropped", f"{path}.forces[{index}]",
                "Drop force arrow: needs a semantic dir or numeric deg.",
            )
            seen.discard(fid)
            continue
        arrow: dict[str, Any] = {"id": fid, "mag": round(mag, 4)}
        if deg is not None:
            arrow["deg"] = round(deg, 2)
        else:
            arrow["dir"] = direction
        origin = _text(item.get("origin"), 12)
        if origin in {"center", "contact"}:
            arrow["origin"] = origin
        style = _text(item.get("style"), 12)
        if style in {"solid", "dashed"}:
            arrow["style"] = style
        label = _text(item.get("label"), 16)
        if label:
            arrow["label"] = label
        forces.append(arrow)
    if not forces:
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a force block with no valid arrows.")
        return None
    block: dict[str, Any] = {"type": "force", "forces": forces}
    surface_raw = raw.get("surface")
    if isinstance(surface_raw, dict):
        surface_type = _text(surface_raw.get("type"), 12).lower()
        if surface_type in {"incline", "horizontal", "none"}:
            surface: dict[str, Any] = {"type": surface_type}
            if surface_type == "incline":
                angle = _number(surface_raw.get("angle"))
                surface["angle"] = _clamp(angle if angle is not None else 30.0, 5.0, 85.0)
            block["surface"] = surface
    body_raw = raw.get("body")
    if isinstance(body_raw, dict):
        shape = _text(body_raw.get("shape"), 12).lower()
        body: dict[str, Any] = {"shape": shape if shape in {"block", "ball"} else "block"}
        label = _text(body_raw.get("label"), 16)
        if label:
            body["label"] = label
        block["body"] = body
    # Preserve the physics contract fields so content_check can recompute them
    # through the shared force validator (equilibrium / angle / ratio checks).
    decompose: list[dict[str, Any]] = []
    for index, item in enumerate(_list(raw.get("decompose"))[:8]):
        if not isinstance(item, dict):
            continue
        of = _text(item.get("of"), 24)
        axes = _text(item.get("axes"), 16)
        if of in seen and axes in {"along-perp", "h-v"}:
            decompose.append({"of": of, "axes": axes})
        else:
            _diag(
                diagnostics, "warn", "force-decompose-dropped", f"{path}.decompose[{index}]",
                "Drop decompose entry: it needs an existing force id and axes along-perp|h-v.",
            )
    if decompose:
        block["decompose"] = decompose
    checks: list[dict[str, Any]] = []
    for index, item in enumerate(_list(raw.get("checks"))[:16]):
        if not isinstance(item, dict):
            continue
        kind = _text(item.get("kind"), 20)
        if kind not in {"equilibrium", "angle", "perpendicular", "parallel", "ratio"}:
            _diag(
                diagnostics, "warn", "force-check-dropped", f"{path}.checks[{index}]",
                f"Drop force check: unsupported kind {kind!r}.",
            )
            continue
        check: dict[str, Any] = {"kind": kind}
        if kind == "equilibrium":
            ids = _string_list(item.get("forces"), limit=12)
            if ids:
                check["forces"] = ids
        else:
            for key in ("a", "b"):
                value = _text(item.get(key), 24)
                if value:
                    check[key] = value
        for key in ("tol", "deg", "ratio"):
            value = _number(item.get(key))
            if value is not None:
                check[key] = value
        checks.append(check)
    if checks:
        block["checks"] = checks
    for field in ("title", "caption"):
        text = _text(raw.get(field), 160)
        if text:
            block[field] = text
    return block


def _normalize_column_arithmetic_block(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Primary-school column arithmetic (竖式): validate via the shared contract."""
    from deeptutor.services.column_arithmetic import normalize_column_arithmetic

    data = {
        "kind": "column-arithmetic",
        "operator": raw.get("operator"),
        "a": raw.get("a"),
        "b": raw.get("b"),
        "result": raw.get("result"),
        "title": raw.get("title"),
        "caption": raw.get("caption"),
    }
    ok, clean, error = normalize_column_arithmetic(data)
    if not ok or not isinstance(clean, dict):
        _diag(
            diagnostics, "warn", "invalid-block", path,
            f"Dropped column-arithmetic block: {error or 'invalid payload'}",
        )
        return None
    block: dict[str, Any] = {
        "type": "column-arithmetic",
        "operator": clean["operator"],
        "a": clean["a"],
        "b": clean["b"],
        "result": clean["result"],
    }
    for key in ("carries", "borrows", "partials", "title", "caption"):
        if key in clean:
            block[key] = clean[key]
    return block


def _normalize_subject_block(
    kind: str, raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Validate one subject figure; return a renderer-safe block or ``None``.

    Every branch follows the same rule as the rest of the module: a single bad
    field costs that field, not the figure. The only hard failure is a figure with
    nothing left to draw — an empty map or a pedigree with no people — because
    rendering it would show the learner an empty box.
    """
    if kind == "pedigree":
        return _normalize_pedigree(raw, path, diagnostics)
    if kind == "particle":
        return _normalize_particle(raw, path, diagnostics)
    if kind == "timeline":
        return _normalize_timeline(raw, path, diagnostics)
    if kind == "chinamap":
        return _normalize_china_map(raw, path, diagnostics)
    if kind == "labeled":
        return _normalize_labeled(raw, path, diagnostics)
    if kind == "tree":
        return _normalize_tree(raw, path, diagnostics)
    if kind == "venn":
        return _normalize_venn(raw, path, diagnostics)
    return None


def _normalize_pedigree(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Genetics pedigree: people on a generation grid, plus the unions between them.

    ``sex`` decides the symbol (square/circle), so a person without one cannot be
    drawn — those are dropped rather than defaulted, because defaulting silently
    turns a daughter into a son.
    """
    people: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(_list(raw.get("individuals"))[:MAX_PEDIGREE_PEOPLE]):
        if not isinstance(item, dict):
            continue
        person_id = _text(item.get("id"), 24)
        sex = _text(item.get("sex"), 8).lower()
        sex = {"男": "male", "m": "male", "女": "female", "f": "female"}.get(sex, sex)
        generation = _integer(item.get("generation"))
        order = _integer(item.get("order"))
        if not person_id or person_id in seen or sex not in {"male", "female"} or generation is None or order is None:
            _diag(
                diagnostics, "warn", "pedigree-person-dropped", path,
                f"Drop pedigree person #{index}: needs a unique id, sex=male|female, generation and order.",
            )
            continue
        seen.add(person_id)
        person: dict[str, Any] = {
            "id": person_id,
            "sex": sex,
            "generation": int(_clamp(generation, 1, 6)),
            "order": int(_clamp(order, 0, 8)),
        }
        for flag in ("affected", "carrier", "deceased"):
            if isinstance(item.get(flag), bool):
                person[flag] = item[flag]
        label = _text(item.get("label"), 16)
        if label:
            person["label"] = label
        people.append(person)

    if not people:
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a pedigree block with no usable person.")
        return None

    unions: list[dict[str, Any]] = []
    for item in _list(raw.get("unions")):
        if not isinstance(item, dict):
            continue
        parents = _string_list(item.get("parents"), limit=2)
        if len(parents) != 2 or not set(parents) <= seen:
            _diag(diagnostics, "warn", "pedigree-union-dropped", path, "A union named a parent that is not in the pedigree.")
            continue
        children = [child for child in _string_list(item.get("children"), limit=8) if child in seen]
        unions.append({"parents": parents, "children": children})

    block: dict[str, Any] = {"type": "pedigree", "individuals": people, "unions": unions}
    from deeptutor.agents.video_lesson.science_check import normalize_inheritance

    inheritance = normalize_inheritance(raw.get("inheritance") or raw.get("mode"))
    if inheritance:
        block["inheritance"] = inheritance
    return block


def _normalize_particle(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Microscopic particles: atoms with optional bonds.

    The component derives its viewBox from the atom coordinates, so a missing
    coordinate is not "0, 0" — it is a broken bounding box. If *any* atom lacks
    one, every coordinate is ignored and the atoms are laid out on a ring: mixing
    "the model's coordinates" with "my synthetic ones" puts atoms on top of each
    other, which looks worse than a plain ring.
    """
    atoms: list[dict[str, Any]] = []
    for index, item in enumerate(_list(raw.get("atoms"))[:12]):
        if not isinstance(item, dict):
            continue
        element = _text(item.get("element") or item.get("label"), 4)
        if not element:
            _diag(diagnostics, "warn", "particle-atom-dropped", path, f"Drop atom #{index}: it has no element symbol.")
            continue
        atom: dict[str, Any] = {"element": element}
        x, y = _number(item.get("x")), _number(item.get("y"))
        if x is not None and y is not None:
            atom["x"], atom["y"] = round(x, 1), round(y, 1)
        charge = _text(item.get("charge"), 3)
        if charge:
            atom["charge"] = charge
        atoms.append(atom)

    if not atoms:
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a particle block with no atom.")
        return None

    if any("x" not in atom for atom in atoms):
        radius = 96
        for index, atom in enumerate(atoms):
            atom.pop("x", None)
            atom.pop("y", None)
            if len(atoms) == 1:
                atom["x"], atom["y"] = 0.0, 0.0
            elif index == 0:
                atom["x"], atom["y"] = 0.0, 0.0
            else:
                angle = (2 * math.pi * (index - 1)) / (len(atoms) - 1)
                atom["x"] = round(radius * math.cos(angle), 1)
                atom["y"] = round(radius * math.sin(angle), 1)

    bonds: list[dict[str, Any]] = []
    for item in _list(raw.get("bonds")):
        if not isinstance(item, dict):
            continue
        start, end = _integer(item.get("from")), _integer(item.get("to"))
        if start is None or end is None or not (0 <= start < len(atoms)) or not (0 <= end < len(atoms)) or start == end:
            _diag(diagnostics, "warn", "particle-bond-dropped", path, "A bond pointed at an atom that is not there.")
            continue
        bond: dict[str, Any] = {"from": start, "to": end}
        order = _integer(item.get("order"))
        if order is not None and 2 <= order <= 3:
            bond["order"] = order
        if isinstance(item.get("dashed"), bool) and item["dashed"]:
            bond["dashed"] = True
        bonds.append(bond)

    return {"type": "particle", "atoms": atoms, "bonds": bonds}


def _normalize_timeline(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """History timeline: dated events on one axis, sorted and fully in range.

    An event outside the declared ``[start, end]`` widens the axis instead of
    disappearing. Swallowing 1978 because the model guessed a 1950 end would
    delete the one date the lesson is about.
    """
    events: list[dict[str, Any]] = []
    for item in _list(raw.get("events"))[:MAX_TIMELINE_EVENTS]:
        if not isinstance(item, dict):
            continue
        year, label = _integer(item.get("year")), _text(item.get("label"), 20)
        if year in (None, 0) or not label:
            _diag(diagnostics, "warn", "timeline-event-dropped", path, "An event needs a nonzero historical year and a label.")
            continue
        event: dict[str, Any] = {"year": year, "label": label}
        tone = _text(item.get("tone"), 10).lower()
        if tone in CONCEPT_TONES:
            event["tone"] = tone
        events.append(event)

    if not events:
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a timeline block with no dated event.")
        return None

    events.sort(key=lambda event: event["year"])
    start, end = _integer(raw.get("start")), _integer(raw.get("end"))
    years = [event["year"] for event in events]
    if start is not None and end is not None and start < end:
        outside = [year for year in years if not (start <= year <= end)]
        if outside:
            _diag(
                diagnostics, "info", "timeline-event-outside-range", path,
                f"{len(outside)} event(s) fall outside {start}–{end}; the axis was widened instead of dropping them.",
            )
    low = min(years + ([start] if start is not None else []))
    high = max(years + ([end] if end is not None else []))
    if low == high:
        low, high = low - 1, high + 1

    eras: list[dict[str, Any]] = []
    for item in _list(raw.get("eras"))[:MAX_TIMELINE_ERAS]:
        if not isinstance(item, dict):
            continue
        era_from, era_to = _integer(item.get("from")), _integer(item.get("to"))
        label = _text(item.get("label"), 16)
        if not era_from or not era_to or not label or era_from >= era_to:
            _diag(diagnostics, "warn", "timeline-era-dropped", path, "An era needs from < to and a label.")
            continue
        eras.append({"from": era_from, "to": era_to, "label": label})

    block: dict[str, Any] = {"type": "timeline", "start": low, "end": high, "events": events}
    if eras:
        block["eras"] = eras
    return block


def _normalize_china_map(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Geography / history map: named places and routes on the national outline.

    Place names are resolved against a whitelist because the renderer throws on an
    unknown name. This is the one place where a hallucinated place name has to be
    caught in Python: an exception inside a Remotion component loses the whole
    video, not just the map.
    """
    def place_value(value: Any) -> Any:
        if isinstance(value, str):
            name = value.strip()
            return name if name in MAP_PLACES else None
        if isinstance(value, (list, tuple)) and len(value) == 2:
            lon, lat = _number(value[0]), _number(value[1])
            if lon is None or lat is None:
                return None
            if not (73 <= lon <= 135.5 and 17.5 <= lat <= 54):
                return None
            return [round(lon, 2), round(lat, 2)]
        return None

    places: list[dict[str, Any]] = []
    for item in _list(raw.get("places"))[:MAX_MAP_PLACES]:
        if not isinstance(item, dict):
            continue
        at = place_value(item.get("at"))
        if at is None:
            _diag(
                diagnostics, "warn", "china-map-place-dropped", path,
                f"Drop map place {item.get('at')!r}: use a known city name or [lon, lat] inside China.",
            )
            continue
        place: dict[str, Any] = {"at": at}
        label = _text(item.get("label"), 16)
        if label:
            place["label"] = label
        tone = _text(item.get("tone"), 10).lower()
        if tone in CONCEPT_TONES:
            place["tone"] = tone
        places.append(place)

    routes: list[dict[str, Any]] = []
    for item in _list(raw.get("routes"))[:MAX_MAP_ROUTES]:
        if not isinstance(item, dict):
            continue
        via = [place_value(entry) for entry in _list(item.get("via"))]
        stops = [entry for entry in via if entry is not None]
        if len(stops) < 2:
            _diag(
                diagnostics, "warn", "china-map-route-dropped", path,
                "A route needs at least two known places to draw a line between.",
            )
            continue
        route: dict[str, Any] = {"via": stops}
        label = _text(item.get("label"), 16)
        if label:
            route["label"] = label
        routes.append(route)

    if not places and not routes:
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a map block with no place and no route.")
        return None

    return {"type": "chinaMap", "places": places, "routes": routes}


def _where_token(
    raw: Any, path: str, diagnostics: list[SpecDiagnostic], label: str
) -> str | None:
    """Read one 9-grid placement token; ``None`` when absent or unrecognised."""
    text = _text(raw, 24).lower()
    if not text:
        return None
    key = text.replace("-", "").replace("_", "").replace(" ", "").replace("\u3000", "")
    if key in LABEL_WHERE:
        return key
    if key in LABEL_WHERE_ALIASES:
        return LABEL_WHERE_ALIASES[key]
    _diag(
        diagnostics, "warn", "labeled-where-ignored", path,
        f"Ignored where={text!r} on label {label!r}: use "
        "leftTop|midTop|rightTop|leftMid|center|rightMid|leftBottom|midBottom|rightBottom.",
    )
    return None


#: 模型没写方位时的默认铺法：中心一个，其余按左右两侧错开行。
#: 全挤在中心会让六条引线叠成一团，比指错更难看。
_WHERE_SPREAD = ("center", "lefttop", "rightmid", "leftbottom", "righttop", "midbottom")


def _normalize_labeled(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Labelled structure: one body outline plus leader-line labels.

    Two modes, same block:

    * **vector only** — the model places parts on a 760 × 480 design box and the
      renderer draws a plain outline. Fine for a schematic (a cell drawn as a
      rectangle, a lens barrel as two lines).
    * **base picture + vector labels** — `base.prompt` asks for a label-free
      generated picture, and each part names a 9-grid cell (`where`) instead of a
      pixel. The picture is the thing a textbook would print; the words stay
      vector, because a generator mangles Chinese characters and its text shrinks
      with the art. `where` doubles as the composition instruction handed to the
      image model, so the pointer and the picture agree by construction rather
      than by the model's guess at unseen pixels.

    A label parked outside the box is dropped rather than clamped: a clamped dot
    points at the wrong part of the cell, which teaches the wrong thing.
    """
    base_raw = raw.get("base") if isinstance(raw.get("base"), dict) else {}
    base_prompt = _text(base_raw.get("prompt"), 400)
    # ref 模式：底图不是生成的，而是引用原题照片里的配图（question_figure
    # 运行时填充）。ref 只认这一个字面量——模型写别的 ref 一律当 prompt 缺失
    # 处理，绝不把模型起的名当引用放过去。
    base_ref = _text(base_raw.get("ref"), 32)
    ref_ok = base_ref == "question_figure"
    has_base = bool(base_prompt) or ref_ok

    body_raw = raw.get("body") if isinstance(raw.get("body"), dict) else {}
    if has_base:
        # 底图占哪块画布由版面决定，不由模型决定：它得给两侧留出引线的地方。
        body: dict[str, Any] = dict(BASE_BOX)
        if any(_number(body_raw.get(key)) is not None for key in ("x", "y", "w", "h")):
            _diag(
                diagnostics, "info", "labeled-body-replaced", path,
                "Replaced the model's body rectangle with the base-picture box; "
                "leader lines need room on both sides of the picture.",
            )
    else:
        width = _number(body_raw.get("w")) or 0.0
        height = _number(body_raw.get("h")) or 0.0
        if width <= 0 or height <= 0:
            width, height = 380.0, 300.0
        width = float(_clamp(width, 60.0, _GEOMETRY_MAX_X))
        height = float(_clamp(height, 60.0, _GEOMETRY_MAX_Y))
        left = float(_clamp(_number(body_raw.get("x")) or 0.0, 0.0, _GEOMETRY_MAX_X - width))
        top = float(_clamp(_number(body_raw.get("y")) or 0.0, 0.0, _GEOMETRY_MAX_Y - height))
        body = {
            "x": round(left, 1),
            "y": round(top, 1),
            "w": round(width, 1),
            "h": round(height, 1),
        }
    shape = _text(body_raw.get("shape"), 8).lower()
    if shape in {"ellipse", "rect"}:
        body["shape"] = shape
    tone = _text(body_raw.get("tone"), 10).lower()
    if tone in CONCEPT_TONES:
        body["tone"] = tone

    parts: list[dict[str, Any]] = []
    for index, item in enumerate(_list(raw.get("parts"))[:MAX_LABELED_PARTS]):
        if not isinstance(item, dict):
            continue
        label = _text(item.get("label"), MAX_BASE_LABEL_CHARS if has_base else 8)
        if not label:
            _diag(diagnostics, "warn", "labeled-part-dropped", path, "A label needs text.")
            continue
        part: dict[str, Any] = {"label": label}
        if has_base:
            where = _where_token(item.get("where"), path, diagnostics, label)
            if where is None:
                where = _WHERE_SPREAD[min(index, len(_WHERE_SPREAD) - 1)]
                _diag(
                    diagnostics, "info", "labeled-where-defaulted", path,
                    f"Label {label!r} got where={where!r} by position; write `where` so the "
                    "picture is composed to match the pointer.",
                )
            nx, ny = LABEL_WHERE[where]
            part["where"] = where
            part["at"] = [
                round(body["x"] + nx * body["w"], 1),
                round(body["y"] + ny * body["h"], 1),
            ]
        else:
            point = item.get("at")
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                _diag(
                    diagnostics, "warn", "labeled-part-dropped", path,
                    "A label needs an [x, y] point (or a `where` cell with a base picture).",
                )
                continue
            px, py = _number(point[0]), _number(point[1])
            if px is None or py is None or not (0 <= px <= _GEOMETRY_MAX_X) or not (0 <= py <= _GEOMETRY_MAX_Y):
                _diag(
                    diagnostics, "warn", "labeled-part-dropped", path,
                    f"Drop label {label!r}: its point is outside the 760 × 480 drawing box.",
                )
                continue
            part["at"] = [round(px, 1), round(py, 1)]
        side = _text(item.get("side"), 8).lower()
        if side in {"left", "right"}:
            part["side"] = side
        part_tone = _text(item.get("tone"), 10).lower()
        if part_tone in CONCEPT_TONES:
            part["tone"] = part_tone
        parts.append(part)

    if has_base and not parts:
        _diag(
            diagnostics, "warn", "invalid-block", path,
            "Dropped a labeled block with a base picture but no labels: that is an "
            "`illustration`, and a picture with nothing pointing at it teaches nothing.",
        )
        return None

    block: dict[str, Any] = {"type": "labeled", "body": body, "parts": parts}
    if has_base:
        block["base"] = {"prompt": base_prompt} if base_prompt else {"ref": base_ref}
    return block


def _normalize_tree(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Branching structure: probability trees in maths, syntax trees in English.

    Depth is capped because the component lays levels out on a fixed grid; a model
    that keeps nesting produces a tree narrower than its own labels.
    """
    clamped = [False]

    def walk(item: Any, depth: int) -> dict[str, Any] | None:
        if not isinstance(item, dict) or depth > MAX_TREE_DEPTH:
            return None
        label = _text(item.get("label") or item.get("text"), 20)
        if not label:
            return None
        node: dict[str, Any] = {"label": label}
        probability = _text(item.get("probability"), 12)
        if probability:
            node["probability"] = probability
        outcome = _text(item.get("outcome"), 16)
        if outcome:
            node["outcome"] = outcome
        children = []
        for child in _list(item.get("children"))[:MAX_TREE_BRANCHES]:
            normalized = walk(child, depth + 1)
            if normalized is None:
                if isinstance(child, dict) and depth + 1 > MAX_TREE_DEPTH:
                    clamped[0] = True
                continue
            children.append(normalized)
        if children:
            node["children"] = children
        return node

    branches: list[dict[str, Any]] = []
    for item in _list(raw.get("branches"))[:MAX_TREE_BRANCHES]:
        normalized = walk(item, 1)
        if normalized is None:
            if isinstance(item, dict) and MAX_TREE_DEPTH < 1:
                clamped[0] = True
            continue
        branches.append(normalized)

    if not branches:
        _diag(diagnostics, "warn", "invalid-block", path, "Dropped a tree block with no usable branch.")
        return None
    if clamped[0]:
        _diag(
            diagnostics, "info", "tree-depth-clamped", path,
            f"Tree deeper than {MAX_TREE_DEPTH} levels was cut off at the limit.",
        )

    block: dict[str, Any] = {"type": "tree", "branches": branches}
    levels = _string_list(raw.get("levels"), limit=MAX_TREE_DEPTH + 1)
    if levels:
        block["levels"] = levels
    return block


def _normalize_venn(
    raw: dict[str, Any], path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Two or three overlapping circles with one label per region (概念关系)."""
    circles = [name[:8] for name in _string_list(raw.get("circles"), limit=MAX_VENN_CIRCLES)]
    if len(circles) < 2:
        _diag(diagnostics, "warn", "invalid-block", path, "A Venn diagram needs at least two circles.")
        return None

    regions: dict[str, str] = {}
    raw_regions = raw.get("regions")
    if isinstance(raw_regions, dict):
        for key, value in raw_regions.items():
            name = _text(key, 4).lower()
            text = _text(value, 8)
            if name not in VENN_REGION_KEYS or not text:
                _diag(
                    diagnostics, "warn", "venn-region-dropped", path,
                    f"Drop Venn region {key!r}: keys are a / b / c / ab / ac / bc / abc.",
                )
                continue
            regions[name] = text

    return {"type": "venn", "circles": circles, "regions": regions}


def _focus_of(item: Any, block_count: int) -> tuple[int | None, str | None]:
    """Read a beat's ``focus``: a bare block index or ``{block, element}``.

    The bare form is what P1 shipped and what most scenes still use — pointing at
    a whole block. The object form adds the thing OpenMAIC's spotlight actually
    does: point at one element *inside* the block.
    """
    if not isinstance(item, dict):
        return None, None
    raw = item.get("focus")
    if isinstance(raw, dict):
        block = _integer(raw.get("block"))
        element = _text(raw.get("element"), 40)
        return block, element or None
    return _integer(raw), None


def _focus_element(block: Any, element: str) -> str | None:
    """Resolve ``element`` against ``block``; return a canonical selector or ``None``.

    Canonical form is ``<kind>:<key>`` so the renderer never has to interpret the
    model's spelling: ``point:A``, ``segment:A-B`` (endpoint order normalised),
    ``circle:O`` (centre id), ``angle:A`` (vertex id), ``step:1``, ``ray:1``,
    ``image``. A selector written for the wrong block type resolves to ``None``,
    and the caller falls back to pointing at the whole block.
    """
    if not isinstance(block, dict):
        return None
    kind_in_block = _text(block.get("type"), 20)
    name, _, key = str(element or "").partition(":")
    name = name.strip().lower()
    key = key.strip()
    if not name:
        return None
    # 没有 key 的选择器指向块内唯一对象：光学的"像"、结构图主体、受力图的物体/接触面。
    keyless = (
        (kind_in_block == "optics" and name == "image")
        or (kind_in_block == "labeled" and name == "body")
        or (kind_in_block == "force" and name in {"body", "surface"})
        or (kind_in_block == "solid" and name == "crossSection")
        or (kind_in_block == "solid" and name == "axes")
    )
    if not key and not keyless:
        return None

    if kind_in_block == "geometry":
        points = {
            str(item.get("id"))
            for item in block.get("points") or []
            if isinstance(item, dict)
        }
        if name == "point":
            return f"point:{key}" if key in points else None
        if name == "segment":
            ends = [part.strip() for part in key.split("-") if part.strip()]
            if len(ends) != 2 or not all(end in points for end in ends):
                return None
            # 模型不必记住书写顺序：A-B 和 B-A 是同一条边，统一成 spec 里的顺序。
            for segment in block.get("segments") or []:
                if not isinstance(segment, dict):
                    continue
                start, end = str(segment.get("from")), str(segment.get("to"))
                if {start, end} == set(ends):
                    return f"segment:{start}-{end}"
            return None
        if name == "circle":
            centers = {
                str(item.get("center"))
                for item in block.get("circles") or []
                if isinstance(item, dict)
            }
            return f"circle:{key}" if key in centers else None
        if name == "angle":
            vertices = {
                str(item.get("vertex"))
                for item in block.get("angles") or []
                if isinstance(item, dict)
            }
            return f"angle:{key}" if key in vertices else None
        return None

    if kind_in_block == "flow":
        if name != "step":
            return None
        index = _integer(key)
        steps = block.get("steps")
        if index is None or not isinstance(steps, list) or not (0 <= index < len(steps)):
            return None
        return f"step:{index}"

    if kind_in_block == "optics":
        if name == "image":
            return "image"
        if name == "ray":
            index = _integer(key)
            if index is None or index < 0:
                return None
            # 光线数量由渲染器按场景算（凸透镜 4–7 条、平面镜 6 条、折射 2 条），
            # spec 阶段不复制那套几何，只守住一个宽松上限。
            return f"ray:{index}" if index < 12 else None
        return None

    if kind_in_block == "pedigree":
        if name != "person":
            return None
        people = {
            str(item.get("id"))
            for item in block.get("individuals") or []
            if isinstance(item, dict)
        }
        return f"person:{key}" if key in people else None

    if kind_in_block == "timeline":
        if name == "event":
            year = _integer(key)
            if year is None:
                return None
            years = {
                _integer(item.get("year"))
                for item in block.get("events") or []
                if isinstance(item, dict)
            }
            return f"event:{year}" if year in years else None
        if name == "era":
            index = _integer(key)
            eras = block.get("eras")
            if index is None or not isinstance(eras, list) or not (0 <= index < len(eras)):
                return None
            return f"era:{index}"
        return None

    if kind_in_block in {"labeled", "chinaMap", "particle"}:
        # 三个都是"块内有一列图元"的结构，选择器统一成 `<kind>:<下标>`，
        # 序号口径就是 spec 里数组的顺序（模型写什么顺序，画出来就是什么顺序）。
        if name == "body" and kind_in_block == "labeled":
            return "body"
        pools = {
            "labeled": {"part": "parts"},
            "chinaMap": {"place": "places", "route": "routes"},
            "particle": {"atom": "atoms"},
        }[kind_in_block]
        field = pools.get(name)
        if field is None:
            return None
        index = _integer(key)
        items = block.get(field)
        if index is None or not isinstance(items, list) or not (0 <= index < len(items)):
            return None
        return f"{name}:{index}"

    if kind_in_block == "solid":
        if name == "crossSection":
            return "crossSection" if block.get("crossSection") else None
        if name == "axes":
            return "axes" if block.get("axes") else None
        points = {
            str(item.get("id"))
            for item in block.get("points") or []
            if isinstance(item, dict)
        }
        if name == "point":
            return f"point:{key}" if key in points else None
        if name == "edge":
            ends = [part.strip() for part in key.split("-") if part.strip()]
            if len(ends) != 2 or not all(end in points for end in ends):
                return None
            for edge in block.get("edges") or []:
                if not isinstance(edge, dict):
                    continue
                start, end = str(edge.get("from")), str(edge.get("to"))
                if {start, end} == set(ends):
                    return f"edge:{start}-{end}"
            return None
        if name in {"target", "face"}:
            index = _integer(key)
            items = block.get("targets" if name == "target" else "faces")
            if index is None or not isinstance(items, list) or not (0 <= index < len(items)):
                return None
            return f"{name}:{index}"
        return None

    if kind_in_block == "plot":
        if name not in {"curve", "series"}:
            return None
        index = _integer(key)
        series = block.get("series")
        if index is None or not isinstance(series, list) or not (0 <= index < len(series)):
            return None
        return f"curve:{index}"

    if kind_in_block == "force":
        if name == "force":
            ids = {
                str(item.get("id"))
                for item in block.get("forces") or []
                if isinstance(item, dict) and item.get("id")
            }
            return f"force:{key}" if key in ids else None
        if name in {"body", "surface"}:
            return name
        return None

    if kind_in_block == "circuit":
        if name != "part":
            return None
        parts = [
            item for item in block.get("parts") or []
            if isinstance(item, dict) and item.get("kind") != "wire"
        ]
        ids = {str(item.get("id")) for item in parts if item.get("id")}
        if key in ids:
            return f"part:{key}"
        matches = [
            str(item.get("id") or item.get("label"))
            for item in parts
            if str(item.get("label") or "") == key
        ]
        if len(matches) == 1:
            return f"part:{matches[0]}"
        return None

    return None


def _normalize_beats(
    raw: Any,
    blocks: list[dict[str, Any]],
    narration_text: str,
    path: str,
    diagnostics: list[SpecDiagnostic],
) -> list[dict[str, Any]]:
    """Validate a scene's beats; return ``[]`` (drop the whole group) on bad input.

    丢弃策略是刻意的：beats 只决定"什么时候出现"，丢了画面照样完整播完，
    而一份错位的 beats 会让画面和声音各说各的。宁可不出彩，不可出错。
    """
    items = _list(raw)
    block_count = len(blocks)
    if not items:
        return []

    if len(items) > MAX_BEATS:
        _diag(
            diagnostics, "warn", "beats-dropped", f"{path}.beats",
            f"{len(items)} beats exceeds the {MAX_BEATS}-beat ceiling; kept the plain scene.",
        )
        return []

    says: list[str] = []
    reveals: list[list[int]] = []
    for index, item in enumerate(items):
        say = _text(item.get("say")) if isinstance(item, dict) else ""
        if not say:
            _diag(
                diagnostics, "warn", "beats-dropped", f"{path}.beats[{index}]",
                "A beat has no text; kept the plain scene.",
            )
            return []
        says.append(say)
        kept: list[int] = []
        for value in _list(item.get("reveal")):
            number = _integer(value)
            if number is None or not (0 <= number < block_count):
                _diag(
                    diagnostics, "warn", "beat-reveal-dropped", f"{path}.beats[{index}]",
                    f"reveal {value!r} is not a block index in this scene; ignored.",
                )
                continue
            kept.append(number)
        reveals.append(kept)

    joined = "".join("".join(says).split())
    target = "".join(str(narration_text or "").split())
    drift = abs(len(joined) - len(target)) / max(1, len(target))
    # Length alone misses equal-length substitutions (R1/R2, left/right).
    prosody = str.maketrans("", "", "，。！？；、…“”‘’!?;")
    if (drift > BEAT_SLICE_TOLERANCE
            or joined.translate(prosody) != target.translate(prosody)):
        _diag(
            diagnostics, "warn", "beats-dropped", f"{path}.beats",
            "Beat text is not a slice of this scene's narration; kept the plain scene.",
        )
        return []
    if drift > 0:
        _diag(
            diagnostics, "info", "beats-slice-drift", f"{path}.beats",
            f"Beat text differs from the narration by {round(drift * 100)}%; timing is still proportional.",
        )

    beats: list[dict[str, Any]] = []
    highest = -1
    on_screen: set[int] = set()
    last_index = len(items) - 1
    for index, (item, say, reveal) in enumerate(zip(items, says, reveals)):
        kept: list[int] = []
        for number in sorted(set(reveal)):
            # block 是纵向堆叠：上面的块不能比下面的块后出现，否则整摞会跳一下。
            if number < highest:
                _diag(
                    diagnostics, "warn", "beat-reveal-out-of-order", f"{path}.beats",
                    f"block {number} would appear after block {highest}; ignored to keep the stack stable.",
                )
                continue
            kept.append(number)
        if kept:
            highest = max(highest, kept[-1])
        on_screen.update(kept)
        beat: dict[str, Any] = {"say": say, "reveal": kept}

        block_index, element = _focus_of(item, block_count)
        if block_index is not None:
            if not (0 <= block_index < block_count):
                _diag(
                    diagnostics, "warn", "beat-focus-dropped", f"{path}.beats[{index}]",
                    f"focus {block_index} is not a block index in this scene; ignored.",
                )
            elif block_index not in on_screen:
                # 压暗一个还没出现的块没有意义，还会让"现在该看哪"变得莫名其妙。
                _diag(
                    diagnostics, "warn", "beat-focus-dropped", f"{path}.beats[{index}]",
                    f"focus {block_index} is not on screen yet at this beat; ignored.",
                )
            else:
                beat["focus"] = block_index
                if element is not None:
                    selector = _focus_element(blocks[block_index], element)
                    if selector is None:
                        # 写了个不存在的点/步：退回整块指向。整块打光仍然有用，
                        # 比把这一拍的指向整个丢掉好。
                        _diag(
                            diagnostics, "warn", "beat-focus-element-dropped",
                            f"{path}.beats[{index}]",
                            f"element {element!r} does not exist in block {block_index}; "
                            "fell back to pointing at the whole block.",
                        )
                    else:
                        beat["focusElement"] = selector

        think = _integer(item.get("think")) if isinstance(item, dict) else None
        if think is not None and think > 0:
            if index != last_index:
                # 整幕旁白是一条 clip，中间插不了静默：把后半句往后推会当场音画错位。
                _diag(
                    diagnostics, "warn", "beat-think-dropped", f"{path}.beats[{index}]",
                    "think is only possible after the last beat; ignored here.",
                )
            else:
                clamped = max(THINK_MIN_FRAMES, min(THINK_MAX_FRAMES, think))
                if clamped != think:
                    _diag(
                        diagnostics, "warn", "beat-think-clamped", f"{path}.beats[{index}]",
                        f"think {think} frames clamped to {clamped}.",
                    )
                beat["think"] = clamped

        beats.append(beat)
    return beats


MAX_CHECKPOINT_OPTIONS = 4
MIN_CHECKPOINT_OPTIONS = 2
MAX_CHECKPOINT_QUESTION = 160
MAX_CHECKPOINT_OPTION = 80
MAX_CHECKPOINT_HINT = 200
MAX_CHECKPOINT_EXPLAIN = 300
MAX_CHECKPOINT_FEEDBACK = 160


def _checkpoint_answer_index(value: Any, option_count: int) -> int | None:
    """Accept a 0-based index, a numeric string, or ``A``–``D`` for the answer."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        index = value
    elif isinstance(value, str):
        raw = value.strip().upper()
        if raw in ("A", "B", "C", "D"):
            index = ord(raw) - ord("A")
        else:
            try:
                index = int(raw)
            except ValueError:
                return None
    elif isinstance(value, float) and value.is_integer():
        index = int(value)
    else:
        return None
    return index if 0 <= index < option_count else None


def _normalize_checkpoint(
    raw: Any, path: str, diagnostics: list[SpecDiagnostic]
) -> dict[str, Any] | None:
    """Validate an optional per-scene step question (检查理解，不打断出片).

    Invalid checkpoints are dropped with a warning rather than failing the scene:
    the lesson still plays, the interactive quiz simply disappears.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        _diag(
            diagnostics, "warn", "checkpoint-dropped", f"{path}.checkpoint",
            "checkpoint is not an object; dropped.",
        )
        return None
    question = _text(raw.get("question"), MAX_CHECKPOINT_QUESTION)
    options_raw = _list(raw.get("options"))
    options: list[str] = []
    for item in options_raw[: MAX_CHECKPOINT_OPTIONS + 1]:
        option = _text(item, MAX_CHECKPOINT_OPTION)
        if option and option not in options:
            options.append(option)
    if (
        not question
        or len(options) < MIN_CHECKPOINT_OPTIONS
        or len(options) > MAX_CHECKPOINT_OPTIONS
    ):
        _diag(
            diagnostics, "warn", "checkpoint-dropped", f"{path}.checkpoint",
            "checkpoint needs a question and 2–4 unique options; dropped.",
        )
        return None
    raw_index = _checkpoint_answer_index(raw.get("answer"), len(options_raw))
    correct = _text(options_raw[raw_index], MAX_CHECKPOINT_OPTION) if raw_index is not None else ""
    answer = options.index(correct) if correct in options else None
    if answer is None:
        _diag(
            diagnostics, "warn", "checkpoint-dropped", f"{path}.checkpoint",
            "checkpoint answer must index one of the options; dropped.",
        )
        return None
    from .content_check import ambiguous_slope
    if ambiguous_slope(question, options, answer):
        _diag(diagnostics, "warn", "checkpoint-dropped", f"{path}.checkpoint",
              "Multiple exact slope calculations give the keyed result; single-choice quiz dropped.")
        return None
    checkpoint: dict[str, Any] = {
        "question": question,
        "options": options,
        "answer": answer,
    }
    hint = _text(raw.get("hint"), MAX_CHECKPOINT_HINT)
    explain = _text(raw.get("explain"), MAX_CHECKPOINT_EXPLAIN)
    if hint:
        checkpoint["hint"] = hint
    if explain:
        checkpoint["explain"] = explain
    # Per-option misconception feedback (Teachable Figures): the distractor is
    # only useful if a wrong pick explains the misconception that produced it.
    # Keep the list aligned with `options`; if duplicate options shifted the
    # indexes, skip it rather than attach feedback to the wrong choice.
    feedback_raw = raw.get("option_feedback")
    if (
        isinstance(feedback_raw, list)
        and len(options) == len(options_raw)
        and len(feedback_raw) == len(options_raw)
    ):
        option_feedback: list[str] = []
        for index, item in enumerate(feedback_raw[: len(options)]):
            if index == answer:
                option_feedback.append("")
                continue
            if isinstance(item, dict):
                item = item.get("feedback") or item.get("text") or item.get("message")
            option_feedback.append(_text(item, MAX_CHECKPOINT_FEEDBACK))
        if any(option_feedback):
            checkpoint["option_feedback"] = option_feedback
    return checkpoint


def _normalize_scene(
    raw: Any,
    index: int,
    narration_order: list[str],
    narration_text: dict[str, str],
    used_voice: set[str],
    diagnostics: list[SpecDiagnostic],
) -> dict[str, Any] | None:
    path = f"scenes[{index}]"
    if not isinstance(raw, dict):
        _diag(diagnostics, "warn", "invalid-scene", path, "Dropped a non-object scene.")
        return None

    voice = _text(raw.get("voice"), 40)
    if voice not in narration_order:
        reassigned = False
        candidates = narration_order[index:] + narration_order[:index]
        for candidate in candidates:
            if candidate not in used_voice:
                voice = candidate
                reassigned = True
                break
        if not voice or voice not in narration_order:
            _diag(diagnostics, "error", "missing-voice", path, "Scene has no matching narration; dropped.")
            return None
        if reassigned:
            _diag(
                diagnostics, "info", "voice-reassigned", path,
                f"Scene voice reassigned to {voice!r} by position.",
            )
    if voice in used_voice:
        _diag(diagnostics, "warn", "duplicate-voice", path, f"Scene reuses narration {voice!r}.")

    heading = _text(raw.get("heading"), 80)
    kicker = _text(raw.get("kicker"), 40)
    frames = _integer(raw.get("frames"), DEFAULT_FRAMES)
    if frames is None:
        frames = DEFAULT_FRAMES
    clamped = min(MAX_FRAMES, max(MIN_FRAMES, frames))
    if clamped != frames:
        _diag(
            diagnostics, "info", "frames-clamped", path,
            f"frames {frames} clamped to {clamped}.",
        )
    frames = clamped

    blocks: list[dict[str, Any]] = []
    raw_blocks = _list(raw.get("blocks"))
    if len(raw_blocks) > MAX_BLOCKS:
        _diag(diagnostics, "info", "clamped", path, f"Blocks trimmed to {MAX_BLOCKS}.")
    for block_index, block in enumerate(raw_blocks[:MAX_BLOCKS]):
        normalized = _normalize_block(block, f"{path}.blocks[{block_index}]", diagnostics)
        if normalized is not None:
            blocks.append(normalized)

    if not blocks and not heading and not kicker:
        _diag(diagnostics, "warn", "empty-scene", path, "Dropped a scene with no heading or blocks.")
        return None

    beats = _normalize_beats(
        raw.get("beats"), blocks, narration_text.get(voice, ""), path, diagnostics
    )
    checkpoint = _normalize_checkpoint(
        raw.get("checkpoint"), path, diagnostics
    )

    used_voice.add(voice)
    scene: dict[str, Any] = {
        "voice": voice,
        "frames": frames,
        "heading": heading,
        "kicker": kicker,
        "blocks": blocks,
    }
    if beats:
        scene["beats"] = beats
    if "animation" in raw:
        from .animation_library import normalize_animation
        animation = normalize_animation(raw["animation"], beats)
        if animation and blocks and not checkpoint:
            scene["animation"] = animation
        else:
            _diag(diagnostics, "warn", "animation-fallback", path,
                  "Unsupported parameters, actions or checkpoint. Keeping original blocks.")
    if checkpoint:
        scene["checkpoint"] = checkpoint
    return scene


def normalize_lesson_spec(raw: Any) -> NormalizedLessonSpec:
    """Validate and repair a model-produced lesson spec.

    Returns a renderer-compatible dict (``None`` when no scene survived) plus every
    repair decision. Never raises on model output; callers decide whether to retry
    based on ``spec is None`` / error diagnostics.
    """
    diagnostics: list[SpecDiagnostic] = []
    if not isinstance(raw, dict):
        _diag(diagnostics, "error", "invalid-spec", "$", "Lesson spec is not a JSON object.")
        return NormalizedLessonSpec(None, diagnostics)

    title = _text(raw.get("title"), 120)
    summary = _text(raw.get("summary"), 600)
    model_limits = _string_list(raw.get("model_limits"), limit=MAX_MODEL_LIMITS)

    narration: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(_list(raw.get("narration"))):
        path = f"narration[{index}]"
        if not isinstance(item, dict):
            _diag(diagnostics, "warn", "invalid-narration", path, "Dropped a non-object narration line.")
            continue
        line_id = _text(item.get("id"), 40)
        text = _text(item.get("text"))
        if not line_id or not text:
            _diag(diagnostics, "warn", "invalid-narration", path, "Dropped an empty narration line.")
            continue
        if line_id in seen_ids:
            _diag(diagnostics, "warn", "duplicate-narration", path, f"Dropped duplicate narration id {line_id!r}.")
            continue
        seen_ids.add(line_id)
        narration.append({"id": line_id, "text": text})
    if not narration:
        _diag(diagnostics, "error", "missing-narration", "$", "Lesson spec has no usable narration.")
        return NormalizedLessonSpec(None, diagnostics)

    narration_order = [line["id"] for line in narration]
    narration_text = {line["id"]: line["text"] for line in narration}
    scenes: list[dict[str, Any]] = []
    used_voice: set[str] = set()
    raw_scenes = _list(raw.get("scenes"))
    if len(raw_scenes) > MAX_SCENES:
        _diag(diagnostics, "info", "clamped", "$", f"Scenes trimmed to {MAX_SCENES}.")
    for index, scene in enumerate(raw_scenes[:MAX_SCENES]):
        normalized = _normalize_scene(
            scene, index, narration_order, narration_text, used_voice, diagnostics
        )
        if normalized is not None:
            scenes.append(normalized)

    if not scenes:
        _diag(diagnostics, "error", "missing-scenes", "$", "Lesson spec has no usable scenes.")
        return NormalizedLessonSpec(None, diagnostics)

    from deeptutor.services.figure_math import align_geometry

    for index, severity, message in align_geometry(scenes):
        _diag(diagnostics, severity, "geometry-coordinate-frame", f"scenes[{index}]", message)

    if not (PROMPT_SCENE_RANGE[0] <= len(scenes) <= PROMPT_SCENE_RANGE[1]):
        _diag(
            diagnostics, "info", "scene-count", "$",
            f"{len(scenes)} scenes; the prompt asks for {PROMPT_SCENE_RANGE[0]}-{PROMPT_SCENE_RANGE[1]}.",
        )

    # 停顿总预算：每幕都停一次，节奏就垮了——整节课的留白总量也得有上限。
    total_think = sum(
        int(beat.get("think") or 0)
        for scene in scenes
        for beat in (scene.get("beats") or [])
        if isinstance(beat, dict)
    )
    if total_think > MAX_THINK_TOTAL_FRAMES:
        _diag(
            diagnostics, "warn", "think-budget-exceeded", "$",
            f"{round(total_think / 30, 1)}s of thinking pauses in one lesson; "
            "one or two pauses is the point, more is dead air.",
        )

    # Keep narration in scene order; unused lines would only cost TTS time.
    used_order = [scene["voice"] for scene in scenes]
    by_id = {line["id"]: line for line in narration}
    kept_narration = [by_id[line_id] for line_id in used_order if line_id in by_id]
    if len(kept_narration) != len(narration):
        unused = [line["id"] for line in narration if line["id"] not in used_order]
        _diag(
            diagnostics, "info", "unused-narration", "$",
            f"Dropped narration not used by any scene: {', '.join(unused)}.",
        )

    spec = {
        "spec_version": SPEC_VERSION,
        "title": title,
        "summary": summary,
        "model_limits": model_limits,
        "narration": kept_narration,
        "scenes": scenes,
    }
    from .flight import connect
    try:
        connect(scenes)
        for scene in scenes:
            plan = scene.get("animation") or {}
            if plan.get("component") != "projectile" or plan["params"]["g"] != 10:
                continue
            # Correct the common shorthand only when the configured acceleration matches.
            for row, field in ([(by_id[scene["voice"]], "text")] if scene["voice"] in by_id else []) + [
                (b, "say") for b in scene.get("beats", [])
            ] + [(b,"text") for b in scene.get("blocks",[]) if b.get("type") == "text"]:
                if isinstance(row.get(field), str):
                    row[field] = re.sub(r"重力取十(?=[，。；])","重力加速度取十米每二次方秒",row[field])
    except ValueError as exc:
        _diag(diagnostics, "error", "experiment-conflict", "scenes", str(exc))
    return NormalizedLessonSpec(spec, diagnostics)
