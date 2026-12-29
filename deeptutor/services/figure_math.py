"""Deterministic checks shared by the chat plot and lesson compiler."""
from __future__ import annotations

import ast
import math
import re

from deeptutor.services.math_expr import ExpressionError, sample_curve

_NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
_PAIR = re.compile(rf"[A-Za-z]?\s*[(（]\s*({_NUMBER})\s*[,，]\s*({_NUMBER})\s*[)）]")



def complete_rectangles(lookup, segments, text, declared=None):
    """Check ordered vertices and add only the proven missing perimeter edges."""
    shapes = []
    if declared is not None:
        if not isinstance(declared, list) or len(declared) > 8:
            raise ValueError("rectangles must contain at most eight ordered vertex lists")
        for ring in declared:
            if not isinstance(ring, list) or len(ring) != 4 or not all(isinstance(x, str) for x in ring):
                raise ValueError("rectangle requires four vertex IDs in perimeter order")
            shapes.append((ring, False))
    # Only affirmative construction instructions, never a conjecture or proof target.
    for sentence in re.split(r"[。！!；;\n]", text):
        if re.search(r"[?？]|是否|假设|不能|不是|并非|如果|若|能否|证明|不必|不要|未|尝试", sentence):
            continue
        for kind, ids in re.findall(r"(?:补成|补全|构造|画出)\s*(矩形|长方形|正方形)\s*([A-Z]{4})(?![A-Za-z0-9])", sentence):
            shapes.append((list(ids), kind == "正方形"))
    existing = {frozenset((s["from"],s["to"])) for s in segments}
    extra = []
    for ring, square in shapes:
        if len(set(ring)) != 4 or any(k not in lookup for k in ring):
            raise ValueError("Rectangle needs four distinct existing vertices")
        corners = [lookup[k] for k in ring]
        lengths = []
        for j, (x,y) in enumerate(corners):
            a,b = corners[j-1]
            c,d = corners[(j+1)%4]
            u,v = math.hypot(a-x,b-y), math.hypot(c-x,d-y)
            if min(u,v) < 1e-8 or abs((a-x)*(c-x)+(b-y)*(d-y)) > 1e-5*u*v:
                raise ValueError("Rectangle coordinates or vertex order disagree with right angles")
            lengths.append(v)
        if square and not math.isclose(max(lengths),min(lengths),rel_tol=1e-5):
            raise ValueError("Square side lengths disagree")
        for a,b in zip(ring,ring[1:]+ring[:1]):
            edge = frozenset((a,b))
            if edge not in existing:
                existing.add(edge)
                extra.append({"from":a,"to":b,"style":"aux"})
    if len(segments)+len(extra)>64:
        raise ValueError("Too many segments after completing rectangle")
    segments.extend(extra)
    return len(extra)

def align_geometry(scenes: list[dict]) -> list[tuple[int, str, str]]:
    """Reconcile labelled Cartesian points with the y-up geometry renderer.

    Reflect a whole construction only when the same affine scale fits every
    labelled point. Carry that correction to identical unlabelled copies.
    """
    copies = []
    flips = []
    issues = []
    for i, scene in enumerate(scenes):
        for block in scene.get("blocks", []):
            if block.get("type") != "geometry":
                continue
            pts = block["points"]
            if "segments" in block and not block.get("motion"):
                try:
                    from deeptutor.services.teaching_checks import check_diagram
                    check_diagram({p["id"]:(p["x"],p["y"]) for p in pts},
                        str(scene.get("heading",""))+"\n"+str(block.get("caption","")))
                    n = complete_rectangles({p["id"]:(p["x"],p["y"]) for p in pts},
                        block["segments"], str(scene.get("heading",""))+"\n"+str(block.get("caption","")))
                    if n:
                        issues.append((i,"info",f"Completed {n} verified rectangle edges."))
                except ValueError as exc:
                    issues.append((i,"error",str(exc)))
            signature = tuple(sorted((p["id"], p["x"], p["y"]) for p in pts))

            pairs = []
            for p in pts:
                match = _PAIR.fullmatch(p.get("label", "").replace("−", "-").strip())
                if match:
                    pairs.append((p["x"], p["y"], *map(float, match.groups())))
            copies.append((signature, pts, i, len(pairs)))
            if len(pairs) < 2:
                continue
            directions = []
            for axis in (0, 1):
                ordered = sorted(pairs, key=lambda row: row[axis + 2])
                first, last = ordered[0], ordered[-1]
                delta = last[axis + 2] - first[axis + 2]
                scale = (last[axis] - first[axis]) / delta if delta else 0
                if (delta and not scale) or any(
                    abs(row[axis] - first[axis] - scale * (row[axis + 2] - first[axis + 2])) > 1
                    for row in pairs
                ):
                    issues.append((i, "error", "Point labels disagree with coordinates. Use a consistent Cartesian scale."))
                    break
                directions.append(scale)
            else:
                dx, dy = directions
                if dx < 0 or (dx and dy and not math.isclose(dx, abs(dy), rel_tol=.02)):
                    issues.append((i, "error", "Use the same positive scale on both Cartesian axes."))
                elif dy < 0:
                    flips.append((set(signature), i))
    for signature, pts, i, labelled in copies:
        if any((signature and set(signature) == reference and i == origin)
               or (labelled < 2 and abs(origin-i) == 1 and set(signature) <= reference)
               for reference, origin in flips):
            for p in pts:
                p["y"] = 480 - p["y"]
            issues.append((i, "info", "Converted screen y to Cartesian y for the entire construction."))
    return issues


def _poly(expr: str):
    """Return coefficients in ascending order for polynomials of degree <= 2."""
    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) in (float, int):
            return float(node.value), 0., 0.
        if isinstance(node, ast.Name) and node.id == "x":
            return 0., 1., 0.
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return tuple(-x for x in visit(node.operand))
        if isinstance(node, ast.BinOp):
            a, b, c = visit(node.left)
            d, e, f = visit(node.right)
            if isinstance(node.op, ast.Add):
                return a+d, b+e, c+f
            if isinstance(node.op, ast.Sub):
                return a-d, b-e, c-f
            if isinstance(node.op, ast.Div) and not (e or f):
                return a/d, b/d, c/d
            if isinstance(node.op, ast.Pow) and (d, e, f) == (2, 0, 0) and not c:
                return a*a, 2*a*b, b*b
            if isinstance(node.op, ast.Mult) and not (c*f or c*e or b*f):
                return a*d, a*e+b*d, a*f+b*e+c*d
        raise ValueError
    try:
        if not expr or len(expr) > 160:
            return None
        values = visit(ast.parse(expr.replace("^", "**"), mode="eval").body)
        return values if all(math.isfinite(v) and abs(v) < 1e8 for v in values) else None
    except (ValueError, ArithmeticError, SyntaxError, RecursionError):
        return None


def fit_intersections(block: dict) -> str | None:
    """Fit both intersections for a unique quadratic and non-constant line."""
    series = block["series"]
    # Mark only a unique visible intersection of two explicit affine functions.
    if len(series) == 2:
        first, second = [_poly(item.get("expression", "")) for item in series]
        if first and second and first[2] == second[2] == 0:
            b, m, _ = first
            c, n, _ = second
            if not math.isclose(m, n, rel_tol=1e-12, abs_tol=1e-14):
                x = (c - b) / (m - n)
                y = m * x + b
                if (block["xRange"][0] <= x <= block["xRange"][1]
                        and block["yRange"][0] <= y <= block["yRange"][1]
                        and math.isclose(y, n*x+c, abs_tol=1e-8)
                        and all(item["points"] and item["points"][0][0] <= x <= item["points"][-1][0]
                                for item in series)):
                    block["crossings"] = [[x, y]]
            return None
    curves, lines = [], []
    for idx, item in enumerate(series):
        coefficients = _poly(item.get("expression", ""))
        label = re.sub(r"\s+", "", item["label"]).replace("−", "-")
        match = re.fullmatch(rf"x(?:²|\^2)=({_NUMBER})y", label)
        if match and float(match[1]):
            factor = float(match[1])
            if any(not math.isclose(x*x, factor*y, abs_tol=.005, rel_tol=.002)
                   for x, y in item["points"]):
                return "Curve samples contradict the parabola label. Supply expression x^2 divided by the labelled coefficient."
        if coefficients:
            if coefficients[2]:
                curves.append(coefficients)
            elif coefficients[1] or re.search("弦|直线|chord", label, re.I):
                lines.append((idx, coefficients))
    if len(curves) != 1 or len(lines) != 1:
        return None
    c, b, a = curves[0]
    line_index, (k, m, _) = lines[0]
    disc = (b-m)**2 - 4*a*(c-k)
    if disc <= 0 or abs(a) < 1e-10:
        return None
    roots = sorted((m-b+sign*math.sqrt(disc))/(2*a) for sign in (-1, 1))
    lo, hi = map(float, block["xRange"])
    span = hi-lo
    if roots[0] < lo-span or roots[1] > hi+span:
        return None  # Do not zoom out a deliberately local view.
    margin = .08*(roots[1]-roots[0])
    bounds = [min(lo, roots[0]-margin), max(hi, roots[1]+margin)]
    if bounds != [lo, hi]:
        if not all(_poly(s.get("expression", "")) for s in series):
            return "A crossing is clipped. Widen xRange and provide expressions for every curve."
        try:
            sampled = [sample_curve(s["expression"], *bounds, samples=101) for s in series]
        except (ExpressionError, ArithmeticError, ValueError):
            return "Cannot resample enlarged plot. Check the curve expressions."
        if any(len(parts) != 1 for parts in sampled):
            return "Cannot display both crossings on a continuous plot."
        for item, segments in zip(series, sampled):
            item["points"] = segments[0]
        block["xRange"] = bounds
    ys = [k+m*x for x in roots]
    if block.get("yRange"):
        bottom, top = map(float, block["yRange"])
        pad = max(.12*abs(ys[1]-ys[0]), .25)
        block["yRange"] = [min(bottom, min(ys)-pad), max(top, max(ys)+pad)]
    block["chordLineIndex"] = line_index
    block["crossings"] = list(map(list, zip(roots, ys)))
    return None
