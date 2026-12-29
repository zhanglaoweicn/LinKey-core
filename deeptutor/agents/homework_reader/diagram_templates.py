"""参数化几何模板库（WP9-13，2026-11-09）。

背景：读题模型此前直接"目测"每个点的 xyz 坐标，同一道题两次读题会得到
两份不同的图（棱长比例、视角、哪几条棱虚线全凭当次采样），用户看到的就是
"3D 图每次都不一样"。坐标不是题目的语义，它只是"把标准形体摆出来"的
实现细节——这类实现细节不该由模型负责。

纪律（与 DiagramRenderer 同源）：**LLM 只抽参数**（AB=4、AD=3、AA₁=2、
∠BAA₁=60°、M 在 OA 上且 OM:MA=2），坐标由本模块用固定算法构造：

- 同一份参数 → 逐字节相同的 spec（确定性，可快照测试）；
- checks 由构造器内置（构造即验证），图可信闸门必然全过；
- 模型给不出参数（非标准形体）时返回 None，读题侧退回原来的手写坐标路径，
  宁可不画，也不塞一张"大概像"的图。

模板覆盖面（中学立体几何高频形体）：
``cuboid``（正方体/长方体）、``parallelepiped``（平行六面体）、
``tetrahedron``（三棱锥/四面体）、``quadrilateral3d``（空间四边形 O-A-B-C）、
``prism``（直棱柱）、``pyramid``（正棱锥）。
圆锥/圆球/台体等曲面体渲染器（scene3d 线框）尚不支持，仍由模型手写兜底。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

#: 渲染器默认初始视角（与 web/components/kid/DiagramRenderer/scene3d.tsx
#: DEFAULT_VIEW 保持一致）——隐藏棱的判定必须用同一个相机口径。
_DEFAULT_VIEW = {"yaw": -32.0, "pitch": 18.0}

#: 支持的模板名（读题 prompt 与文档引用这一份清单）
TEMPLATE_KINDS = (
    "cuboid",
    "parallelepiped",
    "tetrahedron",
    "quadrilateral3d",
    "prism",
    "pyramid",
)

_SUBSCRIPTS = "₁₂₃₄₅₆₇₈₉"


# ==================== 小工具 ====================


def _as_float(value: Any) -> float | None:
    """容忍模型把数字写成 "4" / "4.0" / "60°" 的形态。"""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        out = float(value)
    elif isinstance(value, str):
        try:
            out = float(value.strip().rstrip("°").strip())
        except ValueError:
            return None
    else:
        return None
    return out if math.isfinite(out) else None


def _num(
    params: Mapping[str, Any],
    *keys: str,
    default: float,
    lo: float = 0.25,
    hi: float = 60.0,
) -> float:
    for key in keys:
        value = _as_float(params.get(key))
        if value is not None:
            return max(lo, min(hi, value))
    return default


def _angle(params: Mapping[str, Any], *keys: str, default: float) -> float | None:
    """角度参数：约定 1° < deg < 179°，超出即视为模型抽错（返回 None 让模板作废）。"""
    for key in keys:
        value = _as_float(params.get(key))
        if value is not None:
            if not (1.0 < value < 179.0):
                return None
            return value
    return default


def _r(value: float) -> float:
    # 5 位小数：既是浮点噪声的清洗，也让同一份参数序列化后逐字节一致
    return round(float(value), 5)


def _depth(at: tuple[float, float, float], view: Mapping[str, float]) -> float:
    """与 scene3d.tsx projectPoint 完全相同的深度口径（越大越靠近相机）。"""
    yaw = math.radians(float(view.get("yaw", _DEFAULT_VIEW["yaw"])))
    pitch = math.radians(float(view.get("pitch", _DEFAULT_VIEW["pitch"])))
    x, y, z = at
    x1 = x * math.cos(yaw) - y * math.sin(yaw)
    y1 = x * math.sin(yaw) + y * math.cos(yaw)
    return y1 * math.cos(pitch) - z * math.sin(pitch)


def _hidden_base_vertex(
    pts: Mapping[str, tuple[float, float, float]],
    base_ids: list[str],
) -> str | None:
    """背面遮挡角 = 默认视角下深度最小的**底面**顶点。

    只看底面顶点（而不是全体）：长方体的"隐藏棱"是底部远端的 3 条棱；
    顶面远端的棱在轮廓上仍然可见，若按全体最小深度会把它们误画成虚线。
    """
    if not base_ids:
        return None
    depths = {pid: _depth(pts[pid], _DEFAULT_VIEW) for pid in base_ids if pid in pts}
    if not depths:
        return None
    return min(depths, key=lambda pid: depths[pid])


def _dash_incident(
    edges: list[dict[str, Any]],
    vertex: str | None,
    *,
    only: list[tuple[str, str]] | None = None,
) -> None:
    """把与隐藏顶点相连的棱标为虚线（only 限定只处理某类棱，如棱锥的底棱）。"""
    if not vertex:
        return
    allowed = None
    if only is not None:
        allowed = {frozenset(pair) for pair in only}
    for edge in edges:
        if allowed is not None and frozenset((edge["from"], edge["to"])) not in allowed:
            continue
        if vertex in (edge["from"], edge["to"]):
            edge["style"] = "dashed"


def _ring(ids: list[str], edges: list[dict[str, Any]]) -> None:
    for i, pid in enumerate(ids):
        edges.append({"from": pid, "to": ids[(i + 1) % len(ids)]})


def _names(params: Mapping[str, Any], defaults: list[str]) -> list[str]:
    """无下标的基础顶点名（允许模型按题面命名，如题面用 M/N 代替 A/B）。"""
    raw = params.get("vertices") or params.get("names")
    if isinstance(raw, list) and len(raw) == len(defaults):
        cleaned = [str(x).strip()[:3] for x in raw]
        if all(cleaned) and len(set(cleaned)) == len(cleaned):
            return cleaned
    return defaults


def _apply_axes(params: Mapping[str, Any], spec: dict[str, Any], ids: set[str]) -> None:
    axes = params.get("axes")
    if not isinstance(axes, Mapping):
        return
    origin = str(axes.get("origin") or "").strip()
    if origin not in ids:
        return
    length = _num(axes, "length", default=5.0, lo=0.5, hi=40.0)
    ticks_raw = _as_float(axes.get("ticks"))
    ticks = max(0, min(20, int(ticks_raw))) if ticks_raw is not None else 0
    spec["axes"] = {"origin": origin, "length": _r(length), "ticks": ticks}


def _apply_extras(
    params: Mapping[str, Any],
    points: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    checks: list[dict[str, Any]],
) -> None:
    """比例点/中点：模板参数化的核心之一（OM=2MA、N 为 BC 中点）。

    只接受"点在已知线段上"的两种定义——``on`` + ``ratio``（|首→新| : |新→尾|
    = ratio，即 OM=2MA 写 ratio:2）或 ``mid``（中点）。不接受自由坐标：
    自由坐标又回到"模型目测"，确定性就没了。
    """
    extras = params.get("extra_points")
    if not isinstance(extras, list):
        return
    by_id = {str(p["id"]): p for p in points}
    for item in extras[:8]:
        if not isinstance(item, Mapping):
            continue
        pid = str(item.get("id") or "").strip()[:4]
        if not pid or pid in by_id:
            continue
        pair = item.get("on")
        if not (isinstance(pair, list) and len(pair) == 2):
            pair = None
        if pair is not None:
            first, second = str(pair[0]).strip(), str(pair[1]).strip()
            if first not in by_id or second not in by_id or first == second:
                continue
            a, b = by_id[first]["at"], by_id[second]["at"]
            ratio_raw = _as_float(item.get("ratio"))
            frac_raw = _as_float(item.get("frac"))
            if ratio_raw is not None and ratio_raw > 0:
                t = ratio_raw / (1.0 + ratio_raw)
                ratio_check = _r(ratio_raw)
            elif frac_raw is not None and 0 < frac_raw < 1:
                t = frac_raw
                ratio_check = _r(frac_raw / (1.0 - frac_raw))
            else:
                continue
            at = tuple(_r(a[i] + (b[i] - a[i]) * t) for i in range(3))
            points.append({"id": pid, "at": list(at), "label": pid})
            by_id[pid] = {"id": pid, "at": at}
            checks.append({
                "kind": "ratio",
                "path": [first, pid],
                "of": [pid, second],
                "ratio": ratio_check,
            })
            continue
        mid = item.get("mid")
        if isinstance(mid, list) and len(mid) == 2:
            first, second = str(mid[0]).strip(), str(mid[1]).strip()
            if first not in by_id or second not in by_id or first == second:
                continue
            a, b = by_id[first]["at"], by_id[second]["at"]
            at = tuple(_r((a[i] + b[i]) / 2.0) for i in range(3))
            points.append({"id": pid, "at": list(at), "label": pid})
            by_id[pid] = {"id": pid, "at": at}
            checks.append({"kind": "ratio", "path": [first, pid], "of": [pid, second], "ratio": 1})

    # 题目要求连的辅助线段（如"求 MN"）：画出来，但不写进 checks——
    # 长度不是题给条件，长度值由解答负责，图只负责"能看见这条线"。
    segs = params.get("segments")
    if isinstance(segs, list):
        for seg in segs[:8]:
            if isinstance(seg, (list, tuple)) and len(seg) == 2:
                start, end = str(seg[0]).strip(), str(seg[1]).strip()
                style = None
            elif isinstance(seg, Mapping):
                start = str(seg.get("from") or "").strip()
                end = str(seg.get("to") or "").strip()
                style = seg.get("style")
            else:
                continue
            if start not in by_id or end not in by_id or start == end:
                continue
            if any(e["from"] == start and e["to"] == end or e["from"] == end and e["to"] == start
                   for e in edges):
                continue
            edge: dict[str, Any] = {"from": start, "to": end}
            if style in ("solid", "dashed"):
                edge["style"] = style
            edges.append(edge)


def _apply_targets_and_labels(
    params: Mapping[str, Any],
    points: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    spec: dict[str, Any],
) -> None:
    """题给棱长 → 棱 label；题目所求线段 → 金色目标虚线（WP9-13 扩展）。

    上游解题界面的图之所以"强"，一半在于**标注**：3/4/3 标在棱上、所求的
    AC′ 画成虚线并挂着 "AC′ = ?"。这两样都是题面事实，可以参数化确定性
    生成——edge_labels 是 {"AB": "4"}（键为两端点连写，方向无关），
    target 是 {"from":"A","to":"C1"}（端点必须存在，否则整条丢弃）。
    """
    labels_in = params.get("edge_labels")
    if isinstance(labels_in, Mapping):
        for key, val in labels_in.items():
            norm = re.sub(r"[^A-Za-z0-9]", "", str(key)).upper()
            text = str(val).strip()[:8]
            if not norm or not text:
                continue
            for edge in edges:
                pair = (str(edge["from"]) + str(edge["to"])).upper()
                if pair == norm or pair[::-1] == norm:
                    edge["label"] = text

    raw = params.get("target")
    if isinstance(raw, Mapping):
        raw = [raw.get("from"), raw.get("to"), raw.get("label")]
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        ids = {str(p["id"]) for p in points}
        start, end = str(raw[0]).strip(), str(raw[1]).strip()
        text = str(raw[2]).strip() if len(raw) > 2 and raw[2] else ""
        if start in ids and end in ids and start != end:
            spec["targets"] = [{
                "from": start,
                "to": end,
                "label": (text or f"{start}{end} = ?")[:16],
            }]


def _finish(
    params: Mapping[str, Any],
    points: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    faces: list[dict[str, Any]],
    checks: list[dict[str, Any]],
    view: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "kind": "scene3d",
        "view": dict(view or _DEFAULT_VIEW),
        "points": points,
        "edges": edges,
        "faces": faces,
        "checks": checks,
    }
    for key in ("title", "caption"):
        text = params.get(key)
        if isinstance(text, str) and text.strip():
            spec[key] = text.strip()[:40]
    _apply_targets_and_labels(params, points, edges, spec)
    _apply_axes(params, spec, {str(p["id"]) for p in points})
    return spec


# ==================== 具体模板 ====================


def _build_cuboid(params: Mapping[str, Any]) -> dict[str, Any]:
    """长方体 / 正方体：ABCD-A₁B₁C₁D₁，A 在底面原点，z 向上。

    题给 a,b,c 时按真实尺寸；只给 a（正方体）时 b=c=a。题目没给尺寸时
    prompt 要求按题图目测比例（模型抽的是"比例参数"，仍是语义而非坐标）。
    """
    a = _num(params, "a", "length", "l", default=4.0)
    b = _num(params, "b", "width", "w", default=a)
    c = _num(params, "c", "height", "h", default=a)
    prime = str(params.get("top_suffix") or "1") == "prime"
    names = _names(params, ["A", "B", "C", "D"])
    labels = {name: name for name in names}
    custom = params.get("names")
    if isinstance(custom, Mapping):
        for key, value in custom.items():
            if str(key) in labels and str(value).strip():
                labels[str(key)] = str(value).strip()[:4]

    ids = names + [f"{name}1" for name in names]
    coords = [
        (0.0, 0.0, 0.0),
        (a, 0.0, 0.0),
        (a, b, 0.0),
        (0.0, b, 0.0),
        (0.0, 0.0, c),
        (a, 0.0, c),
        (a, b, c),
        (0.0, b, c),
    ]
    points = []
    for i, (pid, at) in enumerate(zip(ids, coords)):
        label = labels.get(pid)
        if label is None and i >= 4:
            base_label = labels.get(pid[:-1], pid[:-1])
            label = base_label + ("′" if prime else _SUBSCRIPTS[0])
        points.append({"id": pid, "at": [_r(v) for v in at], "label": label or pid})

    base, top = ids[:4], ids[4:]
    edges: list[dict[str, Any]] = []
    _ring(base, edges)
    _ring(top, edges)
    for i in range(4):
        edges.append({"from": base[i], "to": top[i]})
    faces = [
        {"ids": list(base)},
        {"ids": list(top)},
        {"ids": [base[0], base[1], top[1], top[0]]},
        {"ids": [base[1], base[2], top[2], top[1]]},
        {"ids": [base[2], base[3], top[3], top[2]]},
        {"ids": [base[3], base[0], top[0], top[3]]},
    ]
    pts = {pid: coords[i] for i, pid in enumerate(ids)}
    _dash_incident(edges, _hidden_base_vertex(pts, base))

    checks: list[dict[str, Any]] = [
        {"kind": "length", "edge": [ids[0], ids[1]], "equals": _r(a)},
        {"kind": "length", "edge": [ids[0], ids[3]], "equals": _r(b)},
        {"kind": "length", "edge": [ids[0], ids[4]], "equals": _r(c)},
        {"kind": "dot", "a": [ids[0], ids[1]], "b": [ids[0], ids[3]], "equals": 0},
        {"kind": "dot", "a": [ids[0], ids[1]], "b": [ids[0], ids[4]], "equals": 0},
        {"kind": "dot", "a": [ids[0], ids[3]], "b": [ids[0], ids[4]], "equals": 0},
    ]
    return _finish(params, points, edges, faces, checks)


def _build_parallelepiped(params: Mapping[str, Any]) -> dict[str, Any]:
    """平行六面体：题给 AB=a、AD=b、AA₁=c 与 ∠BAD / ∠BAA₁ / ∠DAA₁。

    底面按 ∠BAD 构造，A₁ 由三个角联立解出（|AA₁|=c 对 AB、AD 的夹角给定）。
    三个角在几何上无解时返回 ValueError → 整张模板作废，退回模型路径。
    """
    a = _num(params, "a", "AB", default=4.0)
    b = _num(params, "b", "AD", default=3.0)
    c = _num(params, "c", "AA1", "AA_1", default=2.5)
    bad = _angle(params, "bad", "angle_bad", default=90.0)
    baa = _angle(params, "baa", "angle_baa", default=60.0)
    daa = _angle(params, "daa", "angle_daa", default=60.0)
    if bad is None or baa is None or daa is None:
        raise ValueError("angle out of range")

    theta = math.radians(bad)
    ca, cb = math.cos(math.radians(baa)), math.cos(math.radians(daa))
    ct = math.cos(theta)
    den = 1.0 - ct * ct
    if den < 1e-6:  # ∠BAD ≈ 0°/180°：底面退化，不是平行六面体
        raise ValueError("degenerate base angle")
    u = (ca - ct * cb) / den
    v = (cb - ct * ca) / den
    w2 = 1.0 - u * u - v * v
    if w2 < -1e-6:
        raise ValueError("angles inconsistent with edge lengths")
    w = math.sqrt(max(0.0, w2))
    if w < 0.02:  # A₁ 落在底面内：四条侧棱共面，体不存在
        raise ValueError("degenerate (coplanar) parallelepiped")

    A = (0.0, 0.0, 0.0)
    B = (a, 0.0, 0.0)
    D = (b * ct, b * math.sin(theta), 0.0)
    C = (B[0] + D[0], B[1] + D[1], B[2] + D[2])
    A1 = (c * (u + v * ct), c * v * math.sin(theta), c * w)
    B1 = (B[0] + A1[0], B[1] + A1[1], B[2] + A1[2])
    D1 = (D[0] + A1[0], D[1] + A1[1], D[2] + A1[2])
    C1 = (C[0] + A1[0], C[1] + A1[1], C[2] + A1[2])

    suffix_raw = str(params.get("top_suffix") or "1")
    base_names = _names(params, ["A", "B", "C", "D"])
    ids = base_names + [f"{name}1" for name in base_names]
    coords = [A, B, C, D, A1, B1, C1, D1]
    points = []
    for i, (pid, at) in enumerate(zip(ids, coords)):
        label = pid
        if i >= 4:
            base_label = base_names[i - 4]
            label = base_label + ("′" if suffix_raw == "prime" else _SUBSCRIPTS[0])
        points.append({"id": pid, "at": [_r(x) for x in at], "label": label})

    base, top = ids[:4], ids[4:]
    edges: list[dict[str, Any]] = []
    _ring(base, edges)
    _ring(top, edges)
    for i in range(4):
        edges.append({"from": base[i], "to": top[i]})
    faces = [
        {"ids": list(base)},
        {"ids": list(top)},
        {"ids": [base[0], base[1], top[1], top[0]]},
        {"ids": [base[1], base[2], top[2], top[1]]},
        {"ids": [base[2], base[3], top[3], top[2]]},
        {"ids": [base[3], base[0], top[0], top[3]]},
    ]
    pts = {pid: coords[i] for i, pid in enumerate(ids)}
    _dash_incident(edges, _hidden_base_vertex(pts, base))

    checks: list[dict[str, Any]] = [
        {"kind": "length", "edge": [ids[0], ids[1]], "equals": _r(a)},
        {"kind": "length", "edge": [ids[0], ids[3]], "equals": _r(b)},
        {"kind": "length", "edge": [ids[0], ids[4]], "equals": _r(c)},
        {"kind": "angle", "vertex": ids[0], "from": ids[1], "to": ids[3], "deg": _r(bad)},
        {"kind": "angle", "vertex": ids[0], "from": ids[1], "to": ids[4], "deg": _r(baa)},
        {"kind": "angle", "vertex": ids[0], "from": ids[3], "to": ids[4], "deg": _r(daa)},
    ]
    return _finish(params, points, edges, faces, checks)


def _build_quadrilateral3d(params: Mapping[str, Any]) -> dict[str, Any]:
    """空间四边形 O-A-B-C：四点依次连成闭合四边形（不是四面体，无面）。

    题4 这类"空间四边形 OABC + M、N 分别在 OA、BC 上"的题由 extra_points
    参数化（见 _apply_extras），坐标固定，比例点由构造器精确求。
    """
    names = _names(params, ["O", "A", "B", "C"])
    # 默认坐标按**默认视角下的屏幕位置**反推（教科书图式）：O 顶在上、
    # A 右、B 底、C 左——此前随手给的四点在投影里互相交叉，画出来一团乱麻
    # （真机 2026-11-10 用户截图）。投影公式见 scene3d.tsx projectPoint
    # （yaw=-32, pitch=18）。extra_points（M 在 OA、N 在 BC）随环自动落位。
    defaults = [
        (0.0, 0.0, 2.6),
        (2.6, 0.0, 0.4),
        (2.32, -3.15, 0.0),
        (-2.05, -1.28, 0.0),
    ]
    points = [{"id": pid, "at": [_r(x) for x in at], "label": pid}
              for pid, at in zip(names, defaults)]
    edges: list[dict[str, Any]] = []
    _ring(names, edges)
    checks: list[dict[str, Any]] = []
    _apply_extras(params, points, edges, checks)
    return _finish(params, points, edges, [], checks)


def _build_tetrahedron(params: Mapping[str, Any]) -> dict[str, Any]:
    """三棱锥 / 四面体：底面正三角形 + 顶点（默认 O，可用 vertices 改序）。

    只抽 side / height 两个比例参数；正四面体传 regular:true 时高按
    side·√(2/3) 算（与真实正四面体比例一致）。
    """
    side = _num(params, "side", "base_side", "a", default=4.0)
    regular = bool(params.get("regular"))
    height = _num(params, "height", "h", default=side * (math.sqrt(2.0 / 3.0) if regular else 0.9))
    names = _names(params, ["O", "A", "B", "C"])
    apex, A, B, C = names
    R = side / math.sqrt(3.0)
    base_at = [
        (R, 0.0, 0.0),
        (-R / 2.0, R * math.sqrt(3.0) / 2.0, 0.0),
        (-R / 2.0, -R * math.sqrt(3.0) / 2.0, 0.0),
    ]
    points = [{"id": apex, "at": [0.0, 0.0, _r(height)], "label": apex}]
    points += [{"id": pid, "at": [_r(x) for x in at], "label": pid}
               for pid, at in zip([A, B, C], base_at)]
    edges: list[dict[str, Any]] = []
    base_ids = [A, B, C]
    _ring(base_ids, edges)
    for pid in base_ids:
        edges.append({"from": apex, "to": pid})
    faces = [
        {"ids": list(base_ids)},
        {"ids": [apex, A, B]},
        {"ids": [apex, B, C]},
        {"ids": [apex, C, A]},
    ]
    pts = {apex: (0.0, 0.0, height)}
    pts.update({pid: at for pid, at in zip(base_ids, base_at)})
    base_edges = []
    for i, pid in enumerate(base_ids):
        base_edges.append((pid, base_ids[(i + 1) % 3]))
    _dash_incident(edges, _hidden_base_vertex(pts, base_ids), only=base_edges)

    checks: list[dict[str, Any]] = [
        {"kind": "length", "edge": [A, B], "equals": _r(side)},
        {"kind": "length", "edge": [B, C], "equals": _r(side)},
        {"kind": "length", "edge": [C, A], "equals": _r(side)},
    ]
    _apply_extras(params, points, edges, checks)
    return _finish(params, points, edges, faces, checks)


def _sides(params: Mapping[str, Any], default: int) -> int:
    raw = _as_float(params.get("sides") if params.get("sides") is not None else params.get("n"))
    if raw is None:
        return default
    return max(3, min(8, int(raw)))


def _polygon_base(n: int, radius: float, height: float = 0.0) -> list[tuple[float, float, float]]:
    """正 n 边形，首点朝上（-z 投影下像教科书摆放），逆时针。"""
    out = []
    for i in range(n):
        angle = math.pi / 2.0 + 2.0 * math.pi * i / n
        out.append((radius * math.cos(angle), radius * math.sin(angle), height))
    return out


def _letter_names(n: int) -> list[str]:
    letters = "ABCDEFGH"
    return [letters[i] for i in range(n)]


def _build_prism(params: Mapping[str, Any]) -> dict[str, Any]:
    """直棱柱 ABC-A₁B₁C₁：正 n 边形底面 + 竖直侧棱。"""
    n = _sides(params, 3)
    side = _num(params, "side", "base_side", "a", default=4.0)
    height = _num(params, "height", "h", default=5.0)
    radius = side / (2.0 * math.sin(math.pi / n))
    suffix_raw = str(params.get("top_suffix") or "1")
    base_names = _names(params, _letter_names(n))
    top_names = [f"{name}1" for name in base_names]
    base_at = _polygon_base(n, radius)
    top_at = _polygon_base(n, radius, height)
    points = []
    for pid, at in zip(base_names, base_at):
        points.append({"id": pid, "at": [_r(x) for x in at], "label": pid})
    for i, (pid, at) in enumerate(zip(top_names, top_at)):
        base_label = base_names[i] + ("′" if suffix_raw == "prime" else _SUBSCRIPTS[0])
        points.append({"id": pid, "at": [_r(x) for x in at], "label": base_label})

    edges: list[dict[str, Any]] = []
    _ring(base_names, edges)
    _ring(top_names, edges)
    for i in range(n):
        edges.append({"from": base_names[i], "to": top_names[i]})
    faces = [{"ids": list(base_names)}, {"ids": list(top_names)}]
    for i in range(n):
        faces.append({"ids": [
            base_names[i], base_names[(i + 1) % n],
            top_names[(i + 1) % n], top_names[i],
        ]})
    pts = {pid: at for pid, at in zip(base_names + top_names, base_at + top_at)}
    _dash_incident(edges, _hidden_base_vertex(pts, base_names))

    checks: list[dict[str, Any]] = [
        {"kind": "length", "edge": [base_names[0], base_names[1]], "equals": _r(side)},
        {"kind": "length", "edge": [base_names[1], base_names[2]], "equals": _r(side)},
        {"kind": "length", "edge": [base_names[0], top_names[0]], "equals": _r(height)},
    ]
    return _finish(params, points, edges, faces, checks)


def _build_pyramid(params: Mapping[str, Any]) -> dict[str, Any]:
    """正棱锥 P-ABCD…：正 n 边形底面 + 顶点（默认 P，题面常用 P-ABCD）。"""
    n = _sides(params, 4)
    side = _num(params, "side", "base_side", "a", default=4.0)
    height = _num(params, "height", "h", default=4.5)
    apex = str(params.get("apex") or "P").strip()[:3] or "P"
    base_names = _names(params, _letter_names(n))
    if apex in base_names:
        raise ValueError("apex name collides with base")
    radius = side / (2.0 * math.sin(math.pi / n))
    base_at = _polygon_base(n, radius)
    points = [{"id": apex, "at": [0.0, 0.0, _r(height)], "label": apex}]
    points += [{"id": pid, "at": [_r(x) for x in at], "label": pid}
               for pid, at in zip(base_names, base_at)]

    edges: list[dict[str, Any]] = []
    base_edges: list[tuple[str, str]] = []
    for i, pid in enumerate(base_names):
        nxt = base_names[(i + 1) % n]
        base_edges.append((pid, nxt))
    for start, end in base_edges:
        edges.append({"from": start, "to": end})
    for pid in base_names:
        edges.append({"from": apex, "to": pid})
    faces = [{"ids": list(base_names)}]
    for i, pid in enumerate(base_names):
        faces.append({"ids": [apex, pid, base_names[(i + 1) % n]]})

    pts = {apex: (0.0, 0.0, height)}
    pts.update({pid: at for pid, at in zip(base_names, base_at)})
    # 棱锥只把"背面底棱"画虚线；侧棱在轮廓之上，教科书里是实线
    _dash_incident(edges, _hidden_base_vertex(pts, base_names), only=base_edges)

    checks: list[dict[str, Any]] = [
        {"kind": "length", "edge": [base_names[0], base_names[1]], "equals": _r(side)},
        {"kind": "length", "edge": [base_names[1], base_names[2]], "equals": _r(side)},
    ]
    _apply_extras(params, points, edges, checks)
    return _finish(params, points, edges, faces, checks)


_BUILDERS = {
    "cuboid": _build_cuboid,
    "parallelepiped": _build_parallelepiped,
    "tetrahedron": _build_tetrahedron,
    "quadrilateral3d": _build_quadrilateral3d,
    "prism": _build_prism,
    "pyramid": _build_pyramid,
}


def build_template_scene3d(template: Any) -> dict[str, Any] | None:
    """``{"kind":"cuboid","params":{...}}`` → 完整 scene3d spec。

    None = 该模板不可用（未知模板名 / 参数几何上无解 / 模型输出畸形）。
    调用方此时应退回手写坐标路径或干脆不画——绝不用半成品硬凑。
    """
    if isinstance(template, str):
        template = {"kind": template}
    if not isinstance(template, Mapping):
        return None
    kind = str(template.get("kind") or "").strip().lower()
    builder = _BUILDERS.get(kind)
    if builder is None:
        return None
    params = template.get("params")
    if not isinstance(params, Mapping):
        params = {}
    try:
        spec = builder(params)
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None
    if not spec or len(spec.get("points") or []) < 3 or not spec.get("edges"):
        return None
    return spec
