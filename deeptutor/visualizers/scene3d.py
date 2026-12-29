"""scene3d visualizer payload validation — the geometry trust gate.

Port of the LinKey/k12 ``verify.ts`` Scene3D contract (relTol 2% / 0.05,
angle tol 1°). Iron rule: a spec whose own ``checks`` do not hold is not a
picture, it is a confidently wrong picture — fail closed and let the model
repair the coordinates, exactly like the GeoGebra validator next door.
"""

from __future__ import annotations

import json
import math
from typing import Any

MAX_POINTS = 64
MAX_EDGES = 128
MAX_FACES = 32
MAX_TARGETS = 8
MAX_CHECKS = 24
MAX_STEPS = 8
MAX_STR = 200

ANGLE_TOL = 1.0


def _rel_tol(expected: float, tol: Any) -> float:
    """LLM coordinates are rounded to ~3 decimals; sandbox-grade 1e-6 would
    reject correct figures. max(0.05, 2%) sits below visual discrimination
    and above rounding noise (see k12 verify.ts for the field-tested rationale)."""
    try:
        explicit = float(tol)
    except (TypeError, ValueError):
        return max(0.05, abs(float(expected)) * 0.02)
    return explicit if explicit > 0 else max(0.05, abs(float(expected)) * 0.02)


def _vec_sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _norm(v) -> float:
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _angle_deg(a, b) -> float:
    na, nb = _norm(a), _norm(b)
    if na == 0 or nb == 0:
        return float("nan")
    c = _dot(a, b) / (na * nb)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _cross(a, b):
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _point_lookup(spec: dict) -> dict[str, list[float]]:
    lookup: dict[str, list[float]] = {}
    for point in spec.get("points") or []:
        if not isinstance(point, dict):
            continue
        key = str(point.get("id") or point.get("name") or "")
        if key and key not in lookup:
            lookup[key] = point.get("at")
    return lookup


def _run_checks(spec: dict) -> tuple[bool, str]:
    """Return (ok, first_failure_detail). Mirrors verifyScene3D in verify.ts."""
    lookup = _point_lookup(spec)

    def pt(name: Any):
        return lookup.get(str(name))

    for index, check in enumerate(spec.get("checks") or []):
        if not isinstance(check, dict):
            return False, f"checks[{index}] must be an object"
        kind = check.get("kind")
        tol = check.get("tol")

        def fail(detail: str) -> tuple[bool, str]:
            return False, f"check[{index}] ({kind}) failed: {detail}"

        try:
            if kind == "length":
                edge = check.get("edge")
                if not isinstance(edge, list) or len(edge) != 2:
                    return fail("edge must be [from, to]")
                a, b = pt(edge[0]), pt(edge[1])
                if a is None or b is None or not _finite(check.get("equals")):
                    return fail("missing point or non-numeric equals")
                actual = _norm(_vec_sub(a, b))
                if abs(actual - float(check["equals"])) > _rel_tol(float(check["equals"]), tol):
                    return fail(f"|{edge[0]}{edge[1]}| = {actual:.4f}, expected {check['equals']}")
            elif kind == "ratio":
                path, of = check.get("path"), check.get("of")
                if not (isinstance(path, list) and len(path) == 2 and isinstance(of, list) and len(of) == 2):
                    return fail("ratio needs path/of as [from, to] pairs")
                p1, p2, q1, q2 = pt(path[0]), pt(path[1]), pt(of[0]), pt(of[1])
                if None in (p1, p2, q1, q2) or not _finite(check.get("ratio")):
                    return fail("missing point or non-numeric ratio")
                den = _norm(_vec_sub(q2, q1))
                if den == 0:
                    return fail("denominator segment has zero length")
                actual = _norm(_vec_sub(p2, p1)) / den
                if abs(actual - float(check["ratio"])) > _rel_tol(float(check["ratio"]), tol):
                    return fail(f"ratio = {actual:.4f}, expected {check['ratio']}")
            elif kind == "angle":
                v, a, b = pt(check.get("vertex")), pt(check.get("from")), pt(check.get("to"))
                if None in (v, a, b) or not _finite(check.get("deg")):
                    return fail("missing point or non-numeric deg")
                actual = _angle_deg(_vec_sub(a, v), _vec_sub(b, v))
                limit = float(tol) if _finite(tol) and float(tol) > 0 else ANGLE_TOL
                if math.isnan(actual) or abs(actual - float(check["deg"])) > limit:
                    return fail(f"angle = {actual:.3f}°, expected {check['deg']}°")
            elif kind == "dot":
                a1, a2 = pt((check.get("a") or [None, None])[0]), pt((check.get("a") or [None, None])[1])
                b1, b2 = pt((check.get("b") or [None, None])[0]), pt((check.get("b") or [None, None])[1])
                if None in (a1, a2, b1, b2) or not _finite(check.get("equals")):
                    return fail("missing point or non-numeric equals")
                actual = _dot(_vec_sub(a2, a1), _vec_sub(b2, b1))
                if abs(actual - float(check["equals"])) > _rel_tol(float(check["equals"]), tol):
                    return fail(f"dot = {actual:.4f}, expected {check['equals']}")
            elif kind in ("parallel", "perpendicular"):
                a_pair, b_pair = check.get("a"), check.get("b")
                if not (isinstance(a_pair, list) and len(a_pair) == 2 and isinstance(b_pair, list) and len(b_pair) == 2):
                    return fail(f"{kind} needs a/b as [from, to] pairs")
                a1, a2, b1, b2 = pt(a_pair[0]), pt(a_pair[1]), pt(b_pair[0]), pt(b_pair[1])
                if None in (a1, a2, b1, b2):
                    return fail("missing point")
                va, vb = _vec_sub(a2, a1), _vec_sub(b2, b1)
                if _norm(va) == 0 or _norm(vb) == 0:
                    return fail("segment has zero length")
                actual = _angle_deg(va, vb)
                limit = float(tol) if _finite(tol) and float(tol) > 0 else ANGLE_TOL
                if kind == "parallel":
                    deviation = min(actual, abs(180.0 - actual))
                    if math.isnan(actual) or deviation > limit:
                        return fail(
                            f"angle {actual:.3f}° between {a_pair[0]}{a_pair[1]} and "
                            f"{b_pair[0]}{b_pair[1]}, expected parallel (±{limit}°)"
                        )
                else:
                    if math.isnan(actual) or abs(actual - 90.0) > limit:
                        return fail(
                            f"angle {actual:.3f}° between {a_pair[0]}{a_pair[1]} and "
                            f"{b_pair[0]}{b_pair[1]}, expected perpendicular (±{limit}°)"
                        )
            elif kind == "coplanar":
                names = check.get("points")
                if not isinstance(names, list) or len(names) != 4:
                    return fail("coplanar needs points as [a, b, c, d]")
                pts = [pt(name) for name in names]
                if any(p is None for p in pts):
                    return fail("missing point")
                a, b, c, d = pts
                u, v, w = _vec_sub(b, a), _vec_sub(c, a), _vec_sub(d, a)
                normal = _cross(u, v)
                normal_len = _norm(normal)
                if normal_len == 0:
                    return fail("first three points are collinear; cannot define a plane")
                distance = abs(_dot(w, normal)) / normal_len
                span = max(_norm(u), _norm(v), _norm(w), 1.0)
                limit = float(tol) if _finite(tol) and float(tol) > 0 else 0.02
                if distance > limit * span:
                    return fail(
                        f"distance {distance:.4f} of {names[3]} from plane "
                        f"{names[0]}{names[1]}{names[2]}, expected coplanar"
                    )
            elif kind in ("midpoint", "on_segment"):
                edge = check.get("edge")
                if not isinstance(edge, list) or len(edge) != 2:
                    return fail(f"{kind} needs edge as [from, to]")
                point_name = str(check.get("point") or "")
                m = pt(point_name)
                a, b = pt(edge[0]), pt(edge[1])
                if m is None or a is None or b is None:
                    return fail("missing point")
                ab = _vec_sub(b, a)
                ab_len = _norm(ab)
                if ab_len == 0:
                    return fail("edge has zero length")
                if kind == "midpoint":
                    ratio = 0.5
                else:
                    if not _finite(check.get("ratio")):
                        return fail("on_segment needs a numeric ratio")
                    ratio = float(check["ratio"])
                    if not (0.0 <= ratio <= 1.0):
                        return fail("ratio must be between 0 and 1")
                expected_point = [a[i] + ab[i] * ratio for i in range(3)]
                distance = _norm(_vec_sub(m, expected_point))
                limit = float(tol) if _finite(tol) and float(tol) > 0 else max(0.05, ab_len * 0.02)
                if distance > limit:
                    return fail(
                        f"{point_name} is {distance:.4f} from the point at ratio {ratio:.3f} "
                        f"on {edge[0]}{edge[1]} (tol {limit:.3f})"
                    )
            else:
                return False, f"checks[{index}] has unsupported kind: {kind}"
        except (TypeError, ValueError, KeyError) as exc:
            return False, f"check[{index}] could not be evaluated: {exc}"
    return True, ""


def validate_scene3d_payload(raw: str) -> tuple[bool, Any, str]:
    """PayloadValidator signature: (raw) -> (ok, parsed, error)."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "scene3d":
        return False, None, 'payload.kind must be "scene3d"'

    points = data.get("points")
    if not isinstance(points, list) or not (2 <= len(points) <= MAX_POINTS):
        return False, None, f"points must be an array of 2..{MAX_POINTS} objects"
    lookup: dict[str, list[float]] = {}
    for index, point in enumerate(points):
        if not isinstance(point, dict):
            return False, None, f"points[{index}] must be an object"
        key = str(point.get("id") or point.get("name") or "").strip()
        if not key:
            return False, None, f"points[{index}] needs an id (or name)"
        if key in lookup:
            return False, None, f"duplicate point id: {key}"
        at = point.get("at")
        if not (isinstance(at, list) and len(at) == 3 and all(_finite(v) for v in at)):
            return False, None, f"points[{index}].at must be [x, y, z] numbers (z up)"
        if max(abs(float(v)) for v in at) > 100_000:
            return False, None, f"points[{index}].at is unreasonably large"
        lookup[key] = [float(v) for v in at]
    if len(lookup) < 2:
        return False, None, "at least two distinct points are required"

    edges = data.get("edges")
    if not isinstance(edges, list) or len(edges) > MAX_EDGES:
        return False, None, f"edges must be an array with at most {MAX_EDGES} items"
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            return False, None, f"edges[{index}] must be an object"
        src, dst = str(edge.get("from") or ""), str(edge.get("to") or "")
        if src not in lookup or dst not in lookup:
            return False, None, f"edges[{index}] references a point that does not exist"
        style = edge.get("style", "solid")
        if style not in ("solid", "dashed"):
            return False, None, f"edges[{index}].style must be solid or dashed"

    for field, limit in (("faces", MAX_FACES), ("targets", MAX_TARGETS)):
        items = data.get(field)
        if items is None:
            continue
        if not isinstance(items, list) or len(items) > limit:
            return False, None, f"{field} must be an array with at most {limit} items"
    for index, face in enumerate(data.get("faces") or []):
        ids = face.get("ids") if isinstance(face, dict) else None
        if not isinstance(ids, list) or len(ids) < 3 or any(str(i) not in lookup for i in ids):
            return False, None, f"faces[{index}].ids needs at least 3 existing point ids"
        opacity = face.get("opacity", 0.16)
        if not _finite(opacity) or not 0 < float(opacity) <= 1:
            return False, None, f"faces[{index}].opacity must be in (0, 1]"
    for index, target in enumerate(data.get("targets") or []):
        if not isinstance(target, dict) or str(target.get("from") or "") not in lookup or str(target.get("to") or "") not in lookup:
            return False, None, f"targets[{index}] needs from/to pointing at existing points"

    # 教学脚手架：引导问题 + 步骤路径（2026-11-24，参考 3D 互动课的"一个问题 +
    # 一条观察路径"结构）。只校验形状；不要求所有 spec 都带。
    question = data.get("question")
    if question is not None:
        if not isinstance(question, str) or not question.strip() or len(question) > MAX_STR:
            return False, None, f"question must be a non-empty string of at most {MAX_STR} characters"
    steps = data.get("steps")
    if steps is not None:
        if not isinstance(steps, list) or len(steps) > MAX_STEPS:
            return False, None, f"steps must be an array with at most {MAX_STEPS} items"
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                return False, None, f"steps[{index}] must be an object"
            claim = step.get("claim")
            if not isinstance(claim, str) or not claim.strip() or len(claim) > MAX_STR:
                return False, None, f"steps[{index}].claim must be a short non-empty string"
            step_question = step.get("question")
            if step_question is not None:
                if not isinstance(step_question, str) or len(step_question) > MAX_STR:
                    return False, None, f"steps[{index}].question must be a string of at most {MAX_STR} characters"
            view = step.get("view")
            if (
                not isinstance(view, dict)
                or not _finite(view.get("yaw"))
                or not _finite(view.get("pitch"))
            ):
                return False, None, f"steps[{index}].view needs numeric yaw and pitch"
            if "zoom" in view and not _finite(view.get("zoom")):
                return False, None, f"steps[{index}].view.zoom must be numeric"
            focus = step.get("focus")
            if focus is not None:
                if not isinstance(focus, list) or any(str(name) not in lookup for name in focus):
                    return False, None, f"steps[{index}].focus must reference existing point ids"
    def _check_param(block: Any, label: str) -> tuple[bool, str]:
        if not isinstance(block, dict):
            return False, f"{label} must be an object"
        if str(block.get("point") or "") not in lookup:
            return False, f"{label}.point must reference an existing point id"
        for key in ("from", "to"):
            value = block.get(key)
            if not (isinstance(value, list) and len(value) == 3 and all(_finite(v) for v in value)):
                return False, f"{label}.{key} must be [x, y, z] numbers"
        for key in ("min", "max", "value"):
            if key in block and not _finite(block.get(key)):
                return False, f"{label}.{key} must be numeric"
        if _finite(block.get("min")) and _finite(block.get("max")):
            if float(block["min"]) > float(block["max"]):
                return False, f"{label}.min must not exceed {label}.max"
        for key in ("label", "unit"):
            value = block.get(key)
            if value is not None and (not isinstance(value, str) or len(value) > 60):
                return False, f"{label}.{key} must be a string of at most 60 characters"
        return True, ""

    if data.get("param") is not None:
        ok, detail = _check_param(data.get("param"), "param")
        if not ok:
            return False, None, detail
    if data.get("params") is not None:
        params = data.get("params")
        if not isinstance(params, list) or not (1 <= len(params) <= 3):
            return False, None, "params must be an array of 1..3 slider objects"
        for index, block in enumerate(params):
            ok, detail = _check_param(block, f"params[{index}]")
            if not ok:
                return False, None, detail

    view = data.get("view")
    if view is not None:
        if not isinstance(view, dict):
            return False, None, "view must be an object"
        for key in ("yaw", "pitch", "zoom"):
            if key in view and not _finite(view[key]):
                return False, None, f"view.{key} must be numeric"
    axes = data.get("axes")
    if axes is not None:
        if not isinstance(axes, dict) or str(axes.get("origin") or "") not in lookup:
            return False, None, "axes.origin must point at an existing point"
        if not _finite(axes.get("length")) or float(axes["length"]) <= 0:
            return False, None, "axes.length must be a positive number"

    constraints = data.get("constraints")
    if constraints is not None:
        if not isinstance(constraints, list) or any(not isinstance(c, str) for c in constraints):
            return False, None, "constraints must be an array of strings"

    checks = data.get("checks") or []
    if not isinstance(checks, list) or len(checks) > MAX_CHECKS:
        return False, None, f"checks must be an array with at most {MAX_CHECKS} items"
    ok, detail = _run_checks(data)
    if not ok:
        return False, None, (
            f"{detail}. The coordinates do not satisfy the stated geometry — "
            "recompute every point from the givens and resubmit, or drop the "
            "visual if exact coordinates cannot be derived."
        )

    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"

    cross_section = data.get("crossSection")
    if cross_section is not None:
        if not isinstance(cross_section, dict):
            return False, None, "crossSection must be an object"
        plane = cross_section.get("plane")
        if not isinstance(plane, list) or len(plane) != 3:
            return False, None, "crossSection.plane must be the 3 point ids defining the plane"
        plane_ids = [str(name) for name in plane]
        if len(set(plane_ids)) != 3 or any(name not in lookup for name in plane_ids):
            return False, None, "crossSection.plane must reference 3 distinct existing point ids"
        p0, p1, p2 = (lookup[name] for name in plane_ids)
        if _norm(_cross(_vec_sub(p1, p0), _vec_sub(p2, p0))) <= 1e-9:
            return False, None, "crossSection.plane points must not be collinear"
        label = cross_section.get("label")
        if label is not None and (not isinstance(label, str) or len(label) > MAX_STR):
            return False, None, f"crossSection.label must be a string of at most {MAX_STR} characters"
    return True, data, ""


__all__ = ["validate_scene3d_payload"]
