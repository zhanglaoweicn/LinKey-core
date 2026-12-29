"""Payload validators for the self-built DiagramRenderer specs.

These renderers already power the homework/lesson diagram kit and are offline
and deterministic: the model emits structured JSON only, the renderer owns the
picture. Registering them as visualizers gives the picture-explainer the same
trusted diagram types instead of falling back to free-hand SVG / GeoGebra.
"""

from __future__ import annotations

import json
import math
from typing import Any

MAX_POINTS = 64
MAX_CHECKS = 24
MAX_STR = 200
ANGLE_TOL = 1.0
FORCE_DIRS = {
    "down",
    "up",
    "left",
    "right",
    "normal",
    "alongDown",
    "alongUp",
    "horizontal",
}
GEO_STROKES = {"solid", "dashed", "aux"}
MAX_COORD = 100_000


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _text(value: Any, label: str, limit: int = MAX_STR, *, required: bool = False) -> str | None:
    if value is None:
        return None if not required else f"{label} is required"
    if not isinstance(value, str) or len(value) > limit:
        return f"{label} must be a string of at most {limit} characters"
    if required and not value.strip():
        return f"{label} must not be empty"
    return None


def _parse(raw: str, kind: str) -> tuple[dict[str, Any] | None, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return None, "payload must be a JSON object"
    if data.get("kind") != kind:
        return None, f'payload.kind must be "{kind}"'
    return data, ""


def _rel_tol(expected: float, tol: Any) -> float:
    try:
        explicit = float(tol)
    except (TypeError, ValueError):
        return max(0.05, abs(float(expected)) * 0.02)
    return explicit if explicit > 0 else max(0.05, abs(float(expected)) * 0.02)


def _vec_sub(a: list[float], b: list[float]) -> list[float]:
    return [a[0] - b[0], a[1] - b[1]]


def _len(v: list[float]) -> float:
    return math.hypot(v[0], v[1])


def _dot(a: list[float], b: list[float]) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _cross(a: list[float], b: list[float]) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _angle_deg(a: list[float], b: list[float]) -> float:
    na, nb = _len(a), _len(b)
    if na == 0 or nb == 0:
        return float("nan")
    c = _dot(a, b) / (na * nb)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _refs(lookup: dict[str, Any], *names: Any) -> bool:
    return all(str(name) in lookup for name in names)


# ── geometry (2D) ──────────────────────────────────────────────────────────


def _verify_geometry_checks(spec: dict[str, Any], lookup: dict[str, list[float]]) -> str:
    def pt(name: Any) -> list[float] | None:
        return lookup.get(str(name))

    for index, check in enumerate(spec.get("checks") or []):
        if not isinstance(check, dict):
            return f"checks[{index}] must be an object"
        kind = check.get("kind")

        def fail(detail: str) -> str:
            return f"check[{index}] ({kind}) failed: {detail}"

        try:
            if kind == "midpoint":
                edge = check.get("edge")
                if not isinstance(edge,list) or len(edge)!=2:
                    return fail("edge must be [from, to]")
                a,b,m = pt(edge[0]),pt(edge[1]),pt(check.get("point"))
                if None in (a,b,m) or a == b:
                    return fail("missing point or collapsed edge")
                center = [(a[0]+b[0])/2,(a[1]+b[1])/2]
                if math.dist(center,m)>1e-5*math.dist(a,b):
                    return fail("point is not at the midpoint")
            elif kind == "length":
                edge = check.get("edge")
                if not isinstance(edge, list) or len(edge) != 2:
                    return fail("edge must be [from, to]")
                a, b = pt(edge[0]), pt(edge[1])
                if a is None or b is None or not _finite(check.get("equals")):
                    return fail("missing point or non-numeric equals")
                actual = _len(_vec_sub(a, b))
                if abs(actual - float(check["equals"])) > _rel_tol(float(check["equals"]), check.get("tol")):
                    return fail(f"|{edge[0]}{edge[1]}| = {actual:.4f}, expected {check['equals']}")
            elif kind == "ratio":
                path, of = check.get("path"), check.get("of")
                if not (isinstance(path, list) and len(path) == 2 and isinstance(of, list) and len(of) == 2):
                    return fail("ratio needs path/of as [from, to] pairs")
                p1, p2, q1, q2 = pt(path[0]), pt(path[1]), pt(of[0]), pt(of[1])
                if None in (p1, p2, q1, q2) or not _finite(check.get("ratio")):
                    return fail("missing point or non-numeric ratio")
                den = _len(_vec_sub(q2, q1))
                if den == 0:
                    return fail("denominator segment has zero length")
                actual = _len(_vec_sub(p2, p1)) / den
                if abs(actual - float(check["ratio"])) > _rel_tol(float(check["ratio"]), check.get("tol")):
                    return fail(f"ratio = {actual:.4f}, expected {check['ratio']}")
            elif kind == "angle":
                v, a, b = pt(check.get("vertex")), pt(check.get("from")), pt(check.get("to"))
                if None in (v, a, b) or not _finite(check.get("deg")):
                    return fail("missing point or non-numeric deg")
                actual = _angle_deg(_vec_sub(a, v), _vec_sub(b, v))
                limit = float(check["tol"]) if _finite(check.get("tol")) and float(check["tol"]) > 0 else ANGLE_TOL
                if math.isnan(actual) or abs(actual - float(check["deg"])) > limit:
                    return fail(f"angle = {actual:.3f}°, expected {check['deg']}°")
            elif kind in ("perpendicular", "parallel"):
                a1, a2 = pt((check.get("a") or [None, None])[0]), pt((check.get("a") or [None, None])[1])
                b1, b2 = pt((check.get("b") or [None, None])[0]), pt((check.get("b") or [None, None])[1])
                if None in (a1, a2, b1, b2):
                    return fail("missing point")
                u, v = _vec_sub(a2, a1), _vec_sub(b2, b1)
                if _len(u) == 0 or _len(v) == 0:
                    return fail("segment has zero length")
                if kind == "perpendicular":
                    actual = _angle_deg(u, v)
                    limit = float(check["tol"]) if _finite(check.get("tol")) and float(check["tol"]) > 0 else ANGLE_TOL
                    if math.isnan(actual) or abs(90.0 - actual) > limit:
                        return fail(f"angle = {actual:.3f}°, expected 90°")
                else:
                    sin_angle = abs(_cross(u, v)) / (_len(u) * _len(v))
                    actual = math.degrees(math.asin(min(1.0, sin_angle)))
                    limit = float(check["tol"]) if _finite(check.get("tol")) and float(check["tol"]) > 0 else ANGLE_TOL
                    if actual > limit:
                        return fail(f"angle = {actual:.3f}°, expected 0°/180°")
            elif kind == "collinear":
                points = check.get("points")
                if not isinstance(points, list) or len(points) != 3:
                    return fail("collinear needs points [A, B, C]")
                a, b, c = (pt(name) for name in points)
                if None in (a, b, c):
                    return fail("missing point")
                u, v = _vec_sub(b, a), _vec_sub(c, a)
                if _len(u) == 0:
                    return fail("first two points coincide")
                actual = abs(_cross(u, v)) / _len(u)
                if actual > _rel_tol(0.0, check.get("tol")):
                    return fail(f"distance from C to line AB = {actual:.4f}, expected 0")
            elif kind == "onCircle":
                p, o, t = pt(check.get("point")), pt(check.get("center")), pt(check.get("through"))
                if None in (p, o, t):
                    return fail("missing point")
                radius = _len(_vec_sub(t, o))
                delta = _len(_vec_sub(p, o)) - radius
                if abs(delta) > _rel_tol(radius, check.get("tol")):
                    return fail(f"radius difference = {delta:.4f}, expected 0")
            else:
                return f"checks[{index}] has unsupported kind: {kind}"
        except (IndexError, TypeError, ValueError, KeyError, ZeroDivisionError) as exc:
            return f"check[{index}] could not be evaluated: {exc}"
    return ""


def validate_geometry_payload(raw: str) -> tuple[bool, Any, str]:
    data, err = _parse(raw, "geometry")
    if data is None:
        return False, None, err
    points = data.get("points")
    if not isinstance(points, list) or not (2 <= len(points) <= MAX_POINTS):
        return False, None, f"points must be an array of 2..{MAX_POINTS} objects"
    lookup: dict[str, list[float]] = {}
    for index, point in enumerate(points):
        if not isinstance(point, dict):
            return False, None, f"points[{index}] must be an object"
        key = str(point.get("id") or point.get("name") or "").strip()
        if not key:
            return False, None, f"points[{index}] needs an id"
        if key in lookup:
            return False, None, f"duplicate point id: {key}"
        at = point.get("at")
        if not (isinstance(at, list) and len(at) == 2 and all(_finite(v) for v in at)):
            return False, None, f"points[{index}].at must be [x, y] numbers (y up)"
        if max(abs(float(v)) for v in at) > MAX_COORD:
            return False, None, f"points[{index}].at is unreasonably large"
        lookup[key] = [float(at[0]), float(at[1])]

    from deeptutor.services.figure_math import align_geometry, complete_rectangles

    construction = [{"id": name, "x": xy[0], "y": xy[1], "label": str(p.get("label") or "")}
                    for (name, xy), p in zip(lookup.items(), points)]
    problems = align_geometry([{"blocks": [{"type": "geometry", "points": construction}]}])
    if problems:
        return False, None, "Coordinates must match the labels, with positive y pointing up and equal axis scales."

    for field, cap in (("segments", 64), ("lines", 32), ("rays", 32), ("circles", 32), ("arcs", 32), ("angles", 32), ("ticks", 64)):
        items = data.get(field)
        if items is None:
            continue
        if not isinstance(items, list) or len(items) > cap:
            return False, None, f"{field} must be an array with at most {cap} items"
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                return False, None, f"{field}[{index}] must be an object"
            style = item.get("style")
            if style is not None and style not in GEO_STROKES:
                return False, None, f"{field}[{index}].style must be solid, dashed or aux"
            if field == "segments":
                if not _refs(lookup, item.get("from"), item.get("to")):
                    return False, None, f"segments[{index}] references a missing point"
            elif field == "lines":
                through = item.get("through")
                if not (isinstance(through, list) and len(through) == 2 and _refs(lookup, *through)):
                    return False, None, f"lines[{index}].through must name two existing points"
            elif field == "rays":
                if not _refs(lookup, item.get("from"), item.get("through")):
                    return False, None, f"rays[{index}] references a missing point"
            elif field == "circles":
                if not _refs(lookup, item.get("center")):
                    return False, None, f"circles[{index}].center is missing"
                if item.get("through") is not None:
                    if not _refs(lookup, item.get("through")):
                        return False, None, f"circles[{index}].through is missing"
                elif not (_finite(item.get("r")) and float(item.get("r")) > 0):
                    return False, None, f"circles[{index}] needs a positive r or through point"
            elif field == "arcs":
                if not _refs(lookup, item.get("center"), item.get("from"), item.get("to")):
                    return False, None, f"arcs[{index}] references a missing point"
            elif field == "angles":
                if not _refs(lookup, item.get("vertex"), item.get("from"), item.get("to")):
                    return False, None, f"angles[{index}] references a missing point"
                if item.get("right") is True:
                    center = lookup[str(item["vertex"])]
                    u = _vec_sub(lookup[str(item["from"])],center)
                    v = _vec_sub(lookup[str(item["to"])],center)
                    if min(_len(u),_len(v))==0 or abs(_angle_deg(u,v)-90)>ANGLE_TOL:
                        return False, None, f"angles[{index}] right-angle marker conflicts with coordinates: sides must be perpendicular and nonzero"
            elif field == "ticks":
                if not _refs(lookup, item.get("from"), item.get("to")):
                    return False, None, f"ticks[{index}] references a missing point"

    checks = data.get("checks")
    if checks is not None:
        if not isinstance(checks, list) or len(checks) > MAX_CHECKS:
            return False, None, f"checks must be an array with at most {MAX_CHECKS} items"
        detail = _verify_geometry_checks(data, lookup)
        if detail:
            return False, None, (
                f"{detail}. Coordinates must satisfy every stated geometric relation; "
                "recompute points from the givens and resubmit, or drop the visual."
            )

    for field in ("title", "caption"):
        problem = _text(data.get(field), field)
        if problem:
            return False, None, problem
    segments = data.get("segments") or []
    for segment in segments:
        if lookup[str(segment["from"])] == lookup[str(segment["to"])]:
            return False, None, "Segment endpoints coincide"
    try:
        title = str(data.get("title") or "")
        caption = str(data.get("caption") or "")
        from deeptutor.services.teaching_checks import check_diagram
        check_diagram(lookup, title+"\n"+caption)
        if complete_rectangles(lookup, segments, title+"\n"+caption, data.get("rectangles")):
            data["segments"] = segments
    except ValueError as exc:
        return False, None, str(exc)
    return True, data, ""


# ── force ──────────────────────────────────────────────────────────────────


def _incline_of(spec: dict[str, Any]) -> float | None:
    surface = spec.get("surface")
    if not isinstance(surface, dict) or surface.get("type") != "incline":
        return None
    raw = surface.get("angle", 30)
    try:
        angle = float(raw)
    except (TypeError, ValueError):
        angle = 30.0
    if not math.isfinite(angle):
        angle = 30.0
    return min(89.0, max(1.0, angle))


def _force_dir(force: dict[str, Any], incline: float | None) -> list[float]:
    deg = force.get("deg")
    if _finite(deg):
        rad = math.radians(float(deg))
        v = [math.cos(rad), math.sin(rad)]
        n = _len(v)
        return [v[0] / n, v[1] / n] if n else [1.0, 0.0]
    direction = str(force.get("dir") or "down")
    t = math.radians(incline if incline is not None else 0.0)
    d = [math.cos(t), math.sin(t)]
    if direction == "down":
        return [0.0, -1.0]
    if direction == "up":
        return [0.0, 1.0]
    if direction == "left":
        return [-1.0, 0.0]
    if direction in ("right", "horizontal"):
        return [1.0, 0.0]
    if direction == "normal":
        return [0.0, 1.0] if incline is None else [-d[1], d[0]]
    if direction == "alongDown":
        return [1.0, 0.0] if incline is None else [-d[0], -d[1]]
    if direction == "alongUp":
        return [-1.0, 0.0] if incline is None else [d[0], d[1]]
    return [0.0, -1.0]


def _force_vector(force: dict[str, Any], incline: float | None) -> list[float]:
    mag = float(force.get("mag")) if _finite(force.get("mag")) and float(force["mag"]) > 0 else 1.0
    d = _force_dir(force, incline)
    return [d[0] * mag, d[1] * mag]


def _verify_force_checks(spec: dict[str, Any], by_id: dict[str, dict[str, Any]], incline: float | None) -> str:
    def fail(index: int, kind: Any, detail: str) -> str:
        return f"check[{index}] ({kind}) failed: {detail}"

    checks = spec.get("checks") or []
    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            return f"checks[{index}] must be an object"
        kind = check.get("kind")
        try:
            if kind == "equilibrium":
                ids = check.get("forces") or list(by_id.keys())
                forces = [by_id[str(fid)] for fid in ids if str(fid) in by_id]
                if not forces:
                    return fail(index, kind, "no forces to sum")
                total = [0.0, 0.0]
                for force in forces:
                    v = _force_vector(force, incline)
                    total = [total[0] + v[0], total[1] + v[1]]
                peak = max(float(f.get("mag")) if _finite(f.get("mag")) and float(f["mag"]) > 0 else 1.0 for f in forces)
                residual = _len(total) / peak
                tol = float(check["tol"]) if _finite(check.get("tol")) and float(check["tol"]) > 0 else 0.02
                if residual > tol:
                    return fail(index, kind, f"resultant residual = {residual:.4f}, expected <= {tol}")
                continue
            fa, fb = by_id.get(str(check.get("a"))), by_id.get(str(check.get("b")))
            if fa is None or fb is None:
                return fail(index, kind, "missing force id")
            va, vb = _force_vector(fa, incline), _force_vector(fb, incline)
            angle = _angle_deg(va, vb)
            if kind == "angle":
                if not _finite(check.get("deg")):
                    return fail(index, kind, "non-numeric deg")
                tol = float(check["tol"]) if _finite(check.get("tol")) and float(check["tol"]) > 0 else 1.0
                if math.isnan(angle) or abs(angle - float(check["deg"])) > tol:
                    return fail(index, kind, f"angle = {angle:.2f}°, expected {check['deg']}°")
            elif kind == "perpendicular":
                tol = float(check["tol"]) if _finite(check.get("tol")) and float(check["tol"]) > 0 else 1.0
                if math.isnan(angle) or abs(angle - 90.0) > tol:
                    return fail(index, kind, f"angle = {angle:.2f}°, expected 90°")
            elif kind == "parallel":
                tol = float(check["tol"]) if _finite(check.get("tol")) and float(check["tol"]) > 0 else 1.0
                delta = min(angle, 180.0 - angle) if not math.isnan(angle) else float("nan")
                if math.isnan(delta) or delta > tol:
                    return fail(index, kind, f"angle = {angle:.2f}°, expected 0°/180°")
            elif kind == "ratio":
                if not _finite(check.get("ratio")):
                    return fail(index, kind, "non-numeric ratio")
                lb = _len(vb)
                if lb == 0:
                    return fail(index, kind, "denominator force has zero magnitude")
                actual = _len(va) / lb
                if abs(actual - float(check["ratio"])) > _rel_tol(float(check["ratio"]), check.get("tol")):
                    return fail(index, kind, f"ratio = {actual:.3f}, expected {check['ratio']}")
            else:
                return f"checks[{index}] has unsupported kind: {kind}"
        except (IndexError, TypeError, ValueError, KeyError, ZeroDivisionError) as exc:
            return f"check[{index}] could not be evaluated: {exc}"
    return ""


def validate_force_payload(raw: str) -> tuple[bool, Any, str]:
    data, err = _parse(raw, "force")
    if data is None:
        return False, None, err
    surface = data.get("surface")
    if surface is not None:
        if not isinstance(surface, dict) or surface.get("type") not in ("none", "horizontal", "incline"):
            return False, None, "surface.type must be none, horizontal or incline"
        if surface.get("type") == "incline" and not _finite(surface.get("angle")):
            return False, None, "incline surface requires numeric angle"
    body = data.get("body")
    if body is not None:
        if not isinstance(body, dict) or body.get("shape", "block") not in ("block", "ball"):
            return False, None, "body.shape must be block or ball"
        problem = _text(body.get("label"), "body.label", 40)
        if problem:
            return False, None, problem
    forces = data.get("forces")
    if not isinstance(forces, list) or not (1 <= len(forces) <= 24):
        return False, None, "forces must be an array of 1..24 objects"
    by_id: dict[str, dict[str, Any]] = {}
    for index, force in enumerate(forces):
        if not isinstance(force, dict):
            return False, None, f"forces[{index}] must be an object"
        fid = str(force.get("id") or "").strip()
        if not fid:
            return False, None, f"forces[{index}] needs an id"
        if fid in by_id:
            return False, None, f"duplicate force id: {fid}"
        if not _finite(force.get("mag")) or float(force["mag"]) <= 0:
            return False, None, f"forces[{index}].mag must be a positive number"
        if force.get("deg") is None and str(force.get("dir") or "") not in FORCE_DIRS:
            return False, None, f"forces[{index}].dir must be one of {sorted(FORCE_DIRS)}"
        if force.get("origin") is not None and force.get("origin") not in ("center", "contact"):
            return False, None, f"forces[{index}].origin must be center or contact"
        if force.get("style") is not None and force.get("style") not in ("solid", "dashed"):
            return False, None, f"forces[{index}].style must be solid or dashed"
        problem = _text(force.get("label"), f"forces[{index}].label", 40)
        if problem:
            return False, None, problem
        by_id[fid] = force
    decompose = data.get("decompose")
    if decompose is not None:
        if not isinstance(decompose, list) or len(decompose) > 8:
            return False, None, "decompose must be an array with at most 8 items"
        for index, item in enumerate(decompose):
            if not isinstance(item, dict) or str(item.get("of") or "") not in by_id:
                return False, None, f"decompose[{index}].of must reference an existing force id"
            if item.get("axes") not in ("along-perp", "h-v"):
                return False, None, f"decompose[{index}].axes must be along-perp or h-v"
    checks = data.get("checks")
    if checks is not None:
        if not isinstance(checks, list) or len(checks) > MAX_CHECKS:
            return False, None, f"checks must be an array with at most {MAX_CHECKS} items"
        detail = _verify_force_checks(data, by_id, _incline_of(data))
        if detail:
            return False, None, (
                f"{detail}. The force diagram contradicts the stated physics; "
                "recompute the magnitudes/directions and resubmit, or drop the visual."
            )
    for field in ("title", "caption"):
        problem = _text(data.get(field), field)
        if problem:
            return False, None, problem
    return True, data, ""


# ── plot / bar / venn ──────────────────────────────────────────────────────


def validate_plot_payload(raw: str) -> tuple[bool, Any, str]:
    from deeptutor.services.math_expr import ExpressionError, sample_curve

    data, err = _parse(raw, "plot")
    if data is None:
        return False, None, err
    x_range = data.get("xRange")
    if not (isinstance(x_range, list) and len(x_range) == 2 and all(_finite(v) for v in x_range)):
        return False, None, "xRange must be [min, max] numbers"
    if float(x_range[0]) >= float(x_range[1]):
        return False, None, "xRange min must be smaller than max"
    y_range = data.get("yRange")
    if y_range is not None:
        if not (isinstance(y_range, list) and len(y_range) == 2 and all(_finite(v) for v in y_range)):
            return False, None, "yRange must be [min, max] numbers"
        if float(y_range[0]) >= float(y_range[1]):
            return False, None, "yRange min must be smaller than max"
    series = data.get("series")
    if not isinstance(series, list) or not (1 <= len(series) <= 8):
        return False, None, "series must be an array of 1..8 objects"
    expanded: list[dict[str, Any]] = []
    for si, item in enumerate(series):
        if not isinstance(item, dict):
            return False, None, f"series[{si}] must be an object"
        problem = _text(item.get("label"), f"series[{si}].label", 40, required=True)
        if problem:
            return False, None, problem
        if item.get("dashed") is not None and not isinstance(item.get("dashed"), bool):
            return False, None, f"series[{si}].dashed must be boolean"
        expression = item.get("expression") or item.get("expr")
        if isinstance(expression, str) and expression.strip():
            try:
                segments = sample_curve(
                    expression.strip(),
                    float(x_range[0]),
                    float(x_range[1]),
                    samples=81,
                )
            except ExpressionError as exc:
                return False, None, f"series[{si}].expression is invalid: {exc}"
            if not segments:
                return False, None, (
                    f"series[{si}].expression has no real values over xRange; "
                    "check the domain or widen xRange"
                )
            for segment in segments:
                entry: dict[str, Any] = {
                    "label": str(item["label"]),
                    "points": segment,
                    "expression": expression.strip(),
                }
                if isinstance(item.get("dashed"), bool):
                    entry["dashed"] = item["dashed"]
                expanded.append(entry)
            continue
        points = item.get("points")
        if not isinstance(points, list) or not (2 <= len(points) <= 400):
            return False, None, f"series[{si}].points must contain 2..400 [x, y] pairs"
        for pi, point in enumerate(points):
            if not (isinstance(point, list) and len(point) == 2 and all(_finite(v) for v in point)):
                return False, None, f"series[{si}].points[{pi}] must be [x, y] numbers"
        entry = {"label": str(item["label"]), "points": points}
        if isinstance(item.get("dashed"), bool):
            entry["dashed"] = item["dashed"]
        expanded.append(entry)
    if len(expanded) > 8:
        return False, None, "expanded plot series exceed the 8-curve limit"
    from deeptutor.services.figure_math import fit_intersections

    data = {**data, "series": expanded}
    data.pop("crossings", None)
    data.pop("chordLineIndex", None)
    problem = fit_intersections(data)
    if problem:
        return False, None, problem
    for field in ("title", "caption", "xLabel", "yLabel"):
        problem = _text(data.get(field), field, 80)
        if problem:
            return False, None, problem
    return True, data, ""


def validate_bar_payload(raw: str) -> tuple[bool, Any, str]:
    data, err = _parse(raw, "bar")
    if data is None:
        return False, None, err
    rows = data.get("rows")
    if not isinstance(rows, list) or not (1 <= len(rows) <= 8):
        return False, None, "rows must be an array of 1..8 objects"
    for ri, row in enumerate(rows):
        if not isinstance(row, dict):
            return False, None, f"rows[{ri}] must be an object"
        problem = _text(row.get("label"), f"rows[{ri}].label", 40, required=True)
        if problem:
            return False, None, problem
        segments = row.get("segments")
        if not isinstance(segments, list) or not (1 <= len(segments) <= 8):
            return False, None, f"rows[{ri}].segments must be an array of 1..8 objects"
        for si, seg in enumerate(segments):
            if not isinstance(seg, dict):
                return False, None, f"rows[{ri}].segments[{si}] must be an object"
            if seg.get("count") is not None and not (_finite(seg.get("count")) and float(seg["count"]) > 0):
                return False, None, f"rows[{ri}].segments[{si}].count must be a positive number"
            if seg.get("weight") is not None and not (_finite(seg.get("weight")) and float(seg["weight"]) > 0):
                return False, None, f"rows[{ri}].segments[{si}].weight must be a positive number"
            if seg.get("count") is None and seg.get("weight") is None and not seg.get("unknown"):
                return False, None, f"rows[{ri}].segments[{si}] needs count, weight or unknown:true"
            problem = _text(seg.get("label"), f"rows[{ri}].segments[{si}].label", 40)
            if problem:
                return False, None, problem
        ticks = row.get("ticks")
        if ticks is not None:
            if not isinstance(ticks, list) or len(ticks) != len(segments) + 1:
                return False, None, f"rows[{ri}].ticks needs one more entry than segments"
            if any(not isinstance(t, str) or len(t) > 20 for t in ticks):
                return False, None, f"rows[{ri}].ticks must be short strings"
        problem = _text(row.get("total"), f"rows[{ri}].total", 40)
        if problem:
            return False, None, problem
    braces = data.get("braces")
    if braces is not None:
        if not isinstance(braces, list) or len(braces) > 8:
            return False, None, "braces must be an array with at most 8 items"
        for bi, brace in enumerate(braces):
            if not isinstance(brace, dict):
                return False, None, f"braces[{bi}] must be an object"
            if not isinstance(brace.get("from"), int) or not isinstance(brace.get("to"), int):
                return False, None, f"braces[{bi}] needs integer from/to row indices"
            if not (0 <= brace["from"] < len(rows) and 0 <= brace["to"] < len(rows)):
                return False, None, f"braces[{bi}] references a row that does not exist"
            problem = _text(brace.get("label"), f"braces[{bi}].label", 30, required=True)
            if problem:
                return False, None, problem
    for field in ("title", "caption"):
        problem = _text(data.get(field), field)
        if problem:
            return False, None, problem
    return True, data, ""


def validate_venn_payload(raw: str) -> tuple[bool, Any, str]:
    data, err = _parse(raw, "venn")
    if data is None:
        return False, None, err
    circles = data.get("circles")
    if not (isinstance(circles, list) and 2 <= len(circles) <= 3):
        return False, None, "circles must be an array of 2..3 strings"
    if any(not isinstance(c, str) or not c.strip() or len(c) > 20 for c in circles):
        return False, None, "circles entries must be short non-empty strings"
    regions = data.get("regions")
    if not isinstance(regions, dict):
        return False, None, "regions must be an object"
    allowed = {"a", "b", "ab"} if len(circles) == 2 else {"a", "b", "c", "ab", "ac", "bc", "abc"}
    for key, value in regions.items():
        if key not in allowed:
            return False, None, f"regions.{key} is not a valid region key for {len(circles)} circles"
        problem = _text(value, f"regions.{key}", 40)
        if problem:
            return False, None, problem
    for field in ("title", "caption"):
        problem = _text(data.get(field), field)
        if problem:
            return False, None, problem
    return True, data, ""


def validate_table_payload(raw: str) -> tuple[bool, Any, str]:
    """Truth table / logic grid / comparison matrix.

    Rows and columns are strictly rectangular so the deterministic <table>
    renderer never has to invent cells; labels stay short.
    """
    data, err = _parse(raw, "table")
    if data is None:
        return False, None, err
    headers = data.get("headers")
    if not isinstance(headers, list) or not (1 <= len(headers) <= 8):
        return False, None, "headers must be an array of 1..8 strings"
    if any(not isinstance(h, str) or not h.strip() or len(h) > 40 for h in headers):
        return False, None, "headers entries must be short non-empty strings"
    rows = data.get("rows")
    if not isinstance(rows, list) or not (1 <= len(rows) <= 16):
        return False, None, "rows must be an array of 1..16 rows"
    for ri, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != len(headers):
            return False, None, f"rows[{ri}] must have exactly {len(headers)} cells (one per header)"
        for ci, cell in enumerate(row):
            problem = _text(cell, f"rows[{ri}][{ci}]", 160)
            if problem:
                return False, None, problem
    highlight = data.get("highlightCol")
    if highlight is not None:
        if not isinstance(highlight, int) or isinstance(highlight, bool) or not (0 <= highlight < len(headers)):
            return False, None, "highlightCol must be a valid 0-based header index"
    for field in ("title", "caption"):
        problem = _text(data.get(field), field, 160)
        if problem:
            return False, None, problem
    return True, data, ""


__all__ = [
    "validate_geometry_payload",
    "validate_force_payload",
    "validate_plot_payload",
    "validate_bar_payload",
    "validate_table_payload",
    "validate_venn_payload",
]
