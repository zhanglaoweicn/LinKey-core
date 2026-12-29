"""Deterministic visual-annotation templates for the math animator.

The 2026-12-08 template turned a plan into a formula slide-show (headline /
formula / note). Geometry, function graphs and limit processes still looked
like text cards. These templates keep the same contract — the model plans
steps, the backend computes the mathematics and emits a fixed Manim scene —
but draw the actual object:

* ``function_curve``: axes + exact curve sampled from the expression by
  ``services.math_expr``, with quadratic vertex/zeros (completing the square,
  extrema, roots) highlighted across beats;
* ``tangent_secant``: curve + a moving secant line whose slope readout
  approaches the tangent line's slope (derivative / instantaneous rate).

Routing is deterministic keyword + expression detection (no extra model call).
If no expression can be parsed or the request is not one of these visual
processes, the caller keeps the existing formula template.
"""

from __future__ import annotations

import math
import re
from typing import Any

from deeptutor.services.math_expr import (
    ExpressionError,
    compile_expression,
    evaluate_expression,
    expression_to_python_source,
    sample_curve,
)

__all__ = [
    "build_visual_template_code",
    "detect_visual_template",
    "extract_expression",
]

_CIRCLE_AREA_KEYWORDS = (
    "圆面积", "圆的面积", "割补", "拼成三角形", "拼成长方形", "拼成近似", "扇形拼",
    "circle area", "area of a circle", "dissect", "rearrange the sectors", "sectors into",
)
_MOTION_KEYWORDS = (
    "匀速运动", "匀速直线", "匀加速", "匀减速", "位移", "速度时间图像", "位移时间图像",
    "v-t图", "s-t图", "v-t 图", "s-t 图", "constant velocity", "uniform acceleration",
    "displacement-time", "velocity-time",
)
_COMPLETE_SQUARE_KEYWORDS = (
    "配方", "配方法", "完全平方", "complete the square", "completing the square",
)
_V_RE = re.compile(r"(?:v(?:0|₀)?|初速度)\s*=\s*(-?\d+(?:\.\d+)?)")
_A_RE = re.compile(r"(?:a|加速度)\s*=\s*(-?\d+(?:\.\d+)?)")
_T_RE = re.compile(r"(?:t|时间)\s*=\s*(\d+(?:\.\d+)?)")

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_Y_EQ_RE = re.compile(r"y\s*=\s*([0-9A-Za-z\^\+\-\*/().\s]+)")
_FUNC_CHUNK_RE = re.compile(r"[0-9A-Za-z\^\+\-\*/().\s]+")
_X_POINT_RE = re.compile(r"(?:在\s*)?x\s*=\s*(-?\d+(?:\.\d+)?)", re.I)

_TANGENT_KEYWORDS = (
    "切线", "导数", "割线", "瞬时变化率", "瞬时速度",
    "tangent", "derivative", "secant",
)
_CURVE_KEYWORDS = (
    "函数图像", "图像", "抛物线", "二次函数", "配方", "最值", "顶点",
    "反比例", "一次函数", "单调", "零点",
    "graph", "parabola", "quadratic", "function", "vertex",
)


def _py(value: Any) -> str:
    return repr(str(value))


def _is_zh(*texts: str) -> bool:
    return any(_CJK_RE.search(str(t or "")) for t in texts)


def _valid_expression(candidate: str) -> bool:
    if "x" not in candidate:
        return False
    try:
        compile_expression(candidate)
        return True
    except ExpressionError:
        return False


def extract_expression(texts: list[str]) -> str | None:
    """Find a single-variable formula ``y = f(x)`` in the request/plan text."""
    cleaned = [str(t or "") for t in texts if str(t or "").strip()]
    for text in cleaned:
        for match in _Y_EQ_RE.finditer(text):
            candidate = match.group(1).strip().rstrip(".,;，。； ")
            if _valid_expression(candidate):
                return candidate
    for text in cleaned:
        for match in _FUNC_CHUNK_RE.finditer(text):
            candidate = match.group(0).strip().strip(" +-*/^")
            if len(candidate) < 3 or "x" not in candidate:
                continue
            if not any(ch in candidate for ch in "+-*/^"):
                continue
            if _valid_expression(candidate):
                return candidate
    return None


def _steps_of(design, analysis, defaults: list[tuple[str, str, str]] | None = None) -> list[tuple[str, str, str]]:
    """Collect (headline, formula, note) beats from the plan, falling back to
    the analysis narrative; always returns at least two beats."""
    rows: list[tuple[str, str, str]] = []
    for item in list(getattr(design, "steps", None) or [])[:4]:
        if isinstance(item, dict):
            headline = str(item.get("headline") or "").strip()
            formula = str(item.get("formula") or "").strip()
            note = str(item.get("note") or "").strip()
        else:
            headline = str(getattr(item, "headline", "") or "").strip()
            formula = str(getattr(item, "formula", "") or "").strip()
            note = str(getattr(item, "note", "") or "").strip()
        if headline or formula or note:
            rows.append((headline, formula, note))
    if not rows:
        for line in list(getattr(analysis, "narrative_steps", None) or [])[:4]:
            text = str(line).strip()
            if text:
                rows.append((text[:24], "", ""))
    if not rows:
        rows = list(defaults) if defaults else [("观察函数图像", "", ""), ("看清变化趋势与关键点", "", "")]
    if len(rows) == 1:
        rows.append(("再来一步看清楚", "", ""))
    return rows[:4]


def _step_tuples(rows: list[tuple[str, str, str]]) -> str:
    lines = ["STEPS = ["]
    for headline, formula, note in rows:
        lines.append(f"    ({_py(headline)}, {_py(formula)}, {_py(note)}),")
    lines.append("]")
    return "\n".join(lines)


def _nice_step(span: float, target: int = 6) -> float:
    span = abs(float(span))
    if span <= 0:
        return 1.0
    raw = span / max(2, target)
    magnitude = 10 ** math.floor(math.log10(raw))
    norm = raw / magnitude
    nice = 1 if norm <= 1 else 2 if norm <= 2 else 2.5 if norm <= 2.5 else 5 if norm <= 5 else 10
    return round(nice * magnitude, 6)


def _quadratic_coefficients(expression: str) -> tuple[float, float, float] | None:
    try:
        f0 = evaluate_expression(expression, 0.0)
        f1 = evaluate_expression(expression, 1.0)
        fm = evaluate_expression(expression, -1.0)
        f2 = evaluate_expression(expression, 2.0)
    except ExpressionError:
        return None
    a = (f1 + fm - 2 * f0) / 2.0
    b = f1 - f0 - a
    c = f0
    if abs(f2 - (4 * a + 2 * b + c)) > 1e-6 * max(1.0, abs(f2)):
        return None
    if abs(a) < 1e-9:
        return None
    return a, b, c


def _robust_y_range(all_points: list[list[float]]) -> tuple[float, float]:
    ys = [p[1] for p in all_points if math.isfinite(p[1])]
    if not ys:
        return -5.0, 5.0
    lo, hi = min(ys), max(ys)
    magnitudes = sorted(abs(v) for v in ys if v != 0)
    if magnitudes and max(abs(lo), abs(hi)) > 10.0:
        p90 = magnitudes[min(len(magnitudes) - 1, int(len(magnitudes) * 0.9))]
        limit = max(1.0, p90 * 1.6)
        if max(abs(lo), abs(hi)) > limit * 2:
            lo, hi = max(lo, -limit), min(hi, limit)
    lo, hi = min(lo, 0.0), max(hi, 0.0)
    if hi - lo < 1.0:
        lo -= 0.5
        hi += 0.5
    pad = (hi - lo) * 0.12
    return round(lo - pad, 3), round(hi + pad, 3)


def _shared_preamble() -> str:
    return """from manim import *
import math
import numpy as np


def _mobj(tex, plain, size, color=None):
    if tex:
        try:
            mob = MathTex(tex, font_size=size)
        except Exception:
            mob = None
        if mob is not None:
            if color is not None:
                mob.set_color(color)
            return mob
    mob = Text(plain or tex or "", font_size=size * 0.62)
    if color is not None:
        mob.set_color(color)
    return mob


def _fit(mob, max_width):
    if mob.width > max_width:
        mob.scale_to_fit_width(max_width)
    return mob


def _header(scene, title_text):
    title = Text(title_text, font_size=32, weight=BOLD).to_edge(UP, buff=0.35)
    _fit(title, 12.4)
    rule = Line(LEFT * 5.4, RIGHT * 5.4, stroke_width=2, color=BLUE)
    rule.next_to(title, DOWN, buff=0.15)
    scene.play(FadeIn(title, shift=DOWN * 0.2), Create(rule), run_time=0.7)
    return rule
"""


def _curve_template_code(
    *,
    title: str,
    steps: list[tuple[str, str, str]],
    expression: str,
    x_range: tuple[float, float],
    y_range: tuple[float, float],
    segments: list[list[list[float]]],
    key_points: list[tuple[float, float, str]],
) -> str:
    x_min, x_max = x_range
    y_min, y_max = y_range
    x_step = _nice_step(x_max - x_min, 7)
    y_step = _nice_step(y_max - y_min, 5)
    seg_literal = "[" + ", ".join(
        "[" + ", ".join(f"[{p[0]}, {p[1]}]" for p in segment) + "]"
        for segment in segments
    ) + "]"
    key_literal = "[" + ", ".join(
        f"[{x}, {y}, {_py(label)}]" for x, y, label in key_points
    ) + "]"
    return "\n".join([
        _shared_preamble(),
        f"TITLE = {_py(title or '函数图像')}",
        _step_tuples(steps),
        f"X_RANGE = [{x_min}, {x_max}, {x_step}]",
        f"Y_RANGE = [{y_min}, {y_max}, {y_step}]",
        f"SEGMENTS = {seg_literal}",
        f"KEY_POINTS = {key_literal}",
        "",
        "",
        "class Lesson(Scene):",
        "    def construct(self):",
        "        rule = _header(self, TITLE)",
        "",
        "        axes = Axes(",
        "            x_range=X_RANGE,",
        "            y_range=Y_RANGE,",
        "            x_length=9.2,",
        "            y_length=3.9,",
        "            tips=False,",
        "            axis_config={\"include_numbers\": True, \"font_size\": 18, \"stroke_width\": 2},",
        "        )",
        "        axes.move_to(DOWN * 0.35)",
        "        self.play(Create(axes), run_time=0.8)",
        "",
        "        curves = VGroup()",
        "        for segment in SEGMENTS:",
        "            curve = VMobject(stroke_width=4, color=YELLOW)",
        "            curve.set_points_as_corners([axes.c2p(x, y) for x, y in segment])",
        "            curves.add(curve)",
        "        self.play(Create(curves), run_time=1.5)",
        "",
        "        head = None",
        "        formula_mob = None",
        "        note_mob = None",
        "        dots = VGroup()",
        "",
        "        for index, (headline, formula, note) in enumerate(STEPS):",
        "            if head is not None:",
        "                self.play(FadeOut(head), run_time=0.15)",
        "            if formula_mob is not None:",
        "                self.play(FadeOut(formula_mob), run_time=0.12)",
        "            if note_mob is not None:",
        "                self.play(FadeOut(note_mob), run_time=0.12)",
        "",
        "            new_head = Text(headline or TITLE, font_size=26, color=BLUE)",
        "            new_head.next_to(rule, DOWN, buff=0.25)",
        "            _fit(new_head, 11.4)",
        "            self.play(FadeIn(new_head, shift=DOWN * 0.12), run_time=0.5)",
        "            head = new_head",
        "",
        "            if formula:",
        "                formula_mob = _mobj('', formula, 30)",
        "                formula_mob.move_to(DOWN * 3.12)",
        "                _fit(formula_mob, 10.4)",
        "                self.play(FadeIn(formula_mob, shift=UP * 0.08), run_time=0.35)",
        "            if note:",
        "                note_mob = Text(note, font_size=18, color=GRAY)",
        "                note_mob.move_to(DOWN * 3.66)",
        "                _fit(note_mob, 10.4)",
        "                self.play(FadeIn(note_mob, shift=UP * 0.08), run_time=0.3)",
        "",
        "            point_index = index - 1",
        "            if 0 <= point_index < len(KEY_POINTS):",
        "                px, py, _label = KEY_POINTS[point_index]",
        "                dot = Dot(axes.c2p(px, py), color=RED, radius=0.07)",
        "                dots.add(dot)",
        "                self.play(FadeIn(dot), Indicate(dot, color=RED, scale_factor=1.4), run_time=0.7)",
        "            self.wait(1.3)",
        "",
        "        self.wait(1.4)",
        "",
    ])


def _build_curve(
    *,
    title: str,
    steps: list[tuple[str, str, str]],
    expression: str,
    zh: bool,
) -> tuple[str, str]:
    coeffs = _quadratic_coefficients(expression)
    key_points: list[tuple[float, float, str]] = []
    if coeffs is not None:
        a, b, c = coeffs
        vx = -b / (2 * a)
        vy = a * vx * vx + b * vx + c
        label_v = "顶点" if zh else "Vertex"
        key_points.append((round(vx, 4), round(vy, 4), f"{label_v}({vx:.2f}, {vy:.2f})"))
        span = 3.5
        disc = b * b - 4 * a * c
        if disc >= 0:
            sqrt_d = math.sqrt(disc)
            roots = sorted({(-b - sqrt_d) / (2 * a), (-b + sqrt_d) / (2 * a)})
            for root in roots:
                if abs(root - vx) < 1e-6:
                    continue
                span = max(span, abs(root - vx) + 1.2)
                label_z = "零点" if zh else "Zero"
                key_points.append((round(root, 4), 0.0, f"{label_z}({root:.2f}, 0)"))
        x_range = (round(vx - span, 3), round(vx + span, 3))
    else:
        x_range = (-6.0, 6.0)
    try:
        segments = sample_curve(expression, x_range[0], x_range[1], samples=121)
    except ExpressionError:
        segments = []
    all_points = [p for segment in segments for p in segment]
    if not all_points:
        raise ExpressionError(f"expression has no real values: {expression}")
    y_range = _robust_y_range(all_points)
    # Keep the highlighted points inside the plotted window.
    if key_points:
        ys = [p[1] for p in all_points] + [p[1] for p in key_points]
        lo = min(min(ys), 0.0)
        hi = max(max(ys), 0.0)
        pad = (hi - lo) * 0.1 or 1.0
        y_range = (round(lo - pad, 3), round(hi + pad, 3))
    code = _curve_template_code(
        title=title,
        steps=steps,
        expression=expression,
        x_range=x_range,
        y_range=y_range,
        segments=segments,
        key_points=key_points,
    )
    return code, f"function-curve template ({expression})"


def _build_tangent(
    *,
    title: str,
    steps: list[tuple[str, str, str]],
    expression: str,
    x0: float,
    zh: bool,
) -> tuple[str, str]:
    x_min, x_max = round(x0 - 2.5, 3), round(x0 + 2.5, 3)
    segments = sample_curve(expression, x_min, x_max, samples=121)
    all_points = [p for segment in segments for p in segment]
    if not all_points:
        raise ExpressionError(f"expression has no real values: {expression}")
    y0 = evaluate_expression(expression, x0)
    h_eps = 1e-4
    slope = (
        evaluate_expression(expression, x0 + h_eps)
        - evaluate_expression(expression, x0 - h_eps)
    ) / (2 * h_eps)
    h_start = 0.9
    y_secant = evaluate_expression(expression, x0 + h_start)
    ys = [p[1] for p in all_points] + [y0, y_secant]
    lo, hi = min(ys), max(ys)
    # Tangent line values at the domain edges, clipped to the vertical window.
    y_tan_a = y0 + slope * (x_min - x0)
    y_tan_b = y0 + slope * (x_max - x0)
    for value in (y_tan_a, y_tan_b):
        if math.isfinite(value):
            lo, hi = min(lo, value), max(hi, value)
    if hi - lo < 1.0:
        lo -= 0.5
        hi += 0.5
    pad = (hi - lo) * 0.12
    y_min, y_max = round(lo - pad, 3), round(hi + pad, 3)
    x_step = _nice_step(x_max - x_min, 7)
    y_step = _nice_step(y_max - y_min, 5)
    seg_literal = "[" + ", ".join(
        "[" + ", ".join(f"[{p[0]}, {p[1]}]" for p in segment) + "]"
        for segment in segments
    ) + "]"
    python_expr = expression_to_python_source(expression)
    slope_label = "割线斜率" if zh else "Secant slope"
    tangent_label = "切线" if zh else "Tangent"
    return "\n".join([
        _shared_preamble(),
        f"TITLE = {_py(title or ('导数与切线' if zh else 'Derivative and tangent'))}",
        _step_tuples(steps),
        f"X_RANGE = [{x_min}, {x_max}, {x_step}]",
        f"Y_RANGE = [{y_min}, {y_max}, {y_step}]",
        f"SEGMENTS = {seg_literal}",
        f"X0 = {round(x0, 4)}",
        f"Y0 = {round(y0, 4)}",
        f"H_START = {h_start}",
        f"H_END = 0.02",
        f"TANGENT_SLOPE = {round(slope, 6)}",
        f"TAN_A = [{x_min}, {round(y_tan_a, 4)}]",
        f"TAN_B = [{x_max}, {round(y_tan_b, 4)}]",
        f"SLOPE_LABEL = {_py(slope_label)}",
        f"TANGENT_LABEL = {_py(tangent_label)}",
        "",
        "",
        f"def _f(x):",
        f"    return {python_expr}",
        "",
        "",
        "class Lesson(Scene):",
        "    def construct(self):",
        "        rule = _header(self, TITLE)",
        "",
        "        axes = Axes(",
        "            x_range=X_RANGE,",
        "            y_range=Y_RANGE,",
        "            x_length=9.2,",
        "            y_length=3.9,",
        "            tips=False,",
        "            axis_config={\"include_numbers\": True, \"font_size\": 18, \"stroke_width\": 2},",
        "        )",
        "        axes.move_to(DOWN * 0.35)",
        "        self.play(Create(axes), run_time=0.8)",
        "",
        "        curves = VGroup()",
        "        for segment in SEGMENTS:",
        "            curve = VMobject(stroke_width=4, color=YELLOW)",
        "            curve.set_points_as_corners([axes.c2p(x, y) for x, y in segment])",
        "            curves.add(curve)",
        "        self.play(Create(curves), run_time=1.4)",
        "",
        "        h = ValueTracker(H_START)",
        "        secant = always_redraw(lambda: Line(",
        "            axes.c2p(X0, Y0),",
        "            axes.c2p(X0 + h.get_value(), _f(X0 + h.get_value())),",
        "            color=BLUE, stroke_width=3,",
        "        ))",
        "        self.add(secant)",
        "",
        "        label = Text(SLOPE_LABEL, font_size=22, color=BLUE)",
        "        label.move_to(DOWN * 3.18 + LEFT * 2.4)",
        "        slope_num = always_redraw(lambda: DecimalNumber(",
        "            (_f(X0 + h.get_value()) - Y0) / max(h.get_value(), 1e-6),",
        "            num_decimal_places=2, font_size=30, color=BLUE,",
        "        ).next_to(label, RIGHT, buff=0.3))",
        "        self.add(label, slope_num)",
        "",
        "        head = None",
        "        for index, (headline, formula, note) in enumerate(STEPS):",
        "            if head is not None:",
        "                self.play(FadeOut(head), run_time=0.15)",
        "            new_head = Text(headline or TITLE, font_size=26, color=BLUE)",
        "            new_head.next_to(rule, DOWN, buff=0.25)",
        "            _fit(new_head, 11.4)",
        "            self.play(FadeIn(new_head, shift=DOWN * 0.12), run_time=0.45)",
        "            head = new_head",
        "            if index == 0:",
        "                self.wait(1.0)",
        "            elif index == len(STEPS) - 1:",
        "                self.play(h.animate.set_value(H_END), run_time=2.4)",
        "                self.wait(0.8)",
        "            else:",
        "                self.play(h.animate.set_value(H_START * 0.45), run_time=1.6)",
        "                self.wait(0.6)",
        "",
        "        tangent = Line(",
        "            axes.c2p(TAN_A[0], TAN_A[1]),",
        "            axes.c2p(TAN_B[0], TAN_B[1]),",
        "            color=RED, stroke_width=4,",
        "        )",
        "        tangent_label = Text(TANGENT_LABEL, font_size=22, color=RED)",
        "        tangent_label.move_to(DOWN * 3.66)",
        "        self.play(Create(tangent), FadeIn(tangent_label), run_time=0.9)",
        "        self.wait(1.5)",
        "",
    ]), f"tangent-secant template ({expression} at x={x0:g})"


def _candidate_texts(user_input: str, analysis: Any, design: Any) -> list[str]:
    step_formulas = []
    for item in list(getattr(design, "steps", None) or [])[:4]:
        if isinstance(item, dict):
            step_formulas.append(str(item.get("formula") or ""))
        else:
            step_formulas.append(str(getattr(item, "formula", "") or ""))
    return [
        str(user_input or ""),
        str(getattr(analysis, "learning_goal", "") or ""),
        *step_formulas,
        " ".join(str(x) for x in (getattr(analysis, "narrative_steps", None) or [])),
        str(getattr(design, "title", "") or ""),
        str(getattr(design, "visual_style", "") or ""),
    ]


def _build_circle_area(
    *,
    title: str,
    steps: list[tuple[str, str, str]],
    zh: bool,
) -> tuple[str, str]:
    """Circle cut into sectors and rearranged into an approximate rectangle.

    The sector geometry is computed here (N=16, radius R, arc length S=R*TAU/N)
    so the interlaced strip is exact and every wedge keeps its area.
    """
    n = 16
    radius = 1.8
    theta = 2 * math.pi / n
    arc = radius * theta
    height = radius * math.cos(theta / 2)
    bottom_y = -1.55
    m = n // 2
    offset_x = -((m * arc) - arc / 2) / 2
    base_label = "长 ≈ πr" if zh else "length ≈ πr"
    height_label = "宽 ≈ r" if zh else "height ≈ r"
    return "\n".join([
        _shared_preamble(),
        f"TITLE = {_py(title or ('圆面积公式' if zh else 'Area of a circle'))}",
        _step_tuples(steps),
        f"N = {n}",
        f"M = {m}",
        f"R = {radius}",
        f"THETA = TAU / N",
        f"S = R * THETA",
        f"H = {round(height, 6)}",
        f"BOTTOM_Y = {bottom_y}",
        f"OFFSET_X = {round(offset_x, 6)}",
        f"BASE_LABEL = {_py(base_label)}",
        f"HEIGHT_LABEL = {_py(height_label)}",
        "",
        "",
        "class Lesson(Scene):",
        "    def construct(self):",
        "        rule = _header(self, TITLE)",
        "",
        "        circle_center = DOWN * 0.35",
        "        wedges = VGroup()",
        "        targets = VGroup()",
        "        for i in range(N):",
        "            is_up = (i % 2 == 0)",
        "            color = BLUE if is_up else GREEN",
        "            local_start = (PI / 2 - THETA / 2) if is_up else (-PI / 2 - THETA / 2)",
        "            shape = Sector(",
        "                radius=R, angle=THETA, start_angle=local_start,",
        "                fill_color=color, fill_opacity=0.62,",
        "                stroke_color=WHITE, stroke_width=1.5,",
        "            )",
        "            start = shape.copy().rotate(i * THETA - local_start).shift(circle_center)",
        "            wedges.add(start)",
        "            if is_up:",
        "                tx = OFFSET_X + (i // 2) * S",
        "                ty = BOTTOM_Y",
        "            else:",
        "                tx = OFFSET_X + (i // 2 + 0.5) * S",
        "                ty = BOTTOM_Y + H",
        "            target = shape.copy().shift(np.array([tx, ty, 0.0]))",
        "            targets.add(target)",
        "",
        "        head = None",
        "        formula_mob = None",
        "        note_mob = None",
        "        dims = VGroup()",
        "",
        "        for index, (headline, formula, note) in enumerate(STEPS):",
        "            if head is not None:",
        "                self.play(FadeOut(head), run_time=0.15)",
        "            if formula_mob is not None:",
        "                self.play(FadeOut(formula_mob), run_time=0.12)",
        "            if note_mob is not None:",
        "                self.play(FadeOut(note_mob), run_time=0.12)",
        "",
        "            new_head = Text(headline or TITLE, font_size=26, color=BLUE)",
        "            new_head.next_to(rule, DOWN, buff=0.25)",
        "            _fit(new_head, 11.4)",
        "            self.play(FadeIn(new_head, shift=DOWN * 0.12), run_time=0.45)",
        "            head = new_head",
        "",
        "            if formula:",
        "                formula_mob = _mobj('', formula, 30)",
        "                formula_mob.move_to(DOWN * 3.12)",
        "                _fit(formula_mob, 10.4)",
        "                self.play(FadeIn(formula_mob, shift=UP * 0.08), run_time=0.35)",
        "            if note:",
        "                note_mob = Text(note, font_size=18, color=GRAY)",
        "                note_mob.move_to(DOWN * 3.66)",
        "                _fit(note_mob, 10.4)",
        "                self.play(FadeIn(note_mob, shift=UP * 0.08), run_time=0.3)",
        "",
        "            if index == 0:",
        "                self.play(FadeIn(wedges), run_time=1.0)",
        "            elif index == 1:",
        "                self.play(*[Transform(a, b) for a, b in zip(wedges, targets)], run_time=2.4)",
        "                self.wait(0.6)",
        "            if index == len(STEPS) - 1 and index >= 1:",
        "                base_text = Text(BASE_LABEL, font_size=22, color=GRAY)",
        "                base_text.move_to(np.array([OFFSET_X + M * S / 2, BOTTOM_Y - 0.48, 0.0]))",
        "                height_text = Text(HEIGHT_LABEL, font_size=22, color=GRAY)",
        "                height_text.move_to(np.array([4.9, BOTTOM_Y + H / 2, 0.0]))",
        "                dims.add(base_text, height_text)",
        "                self.play(FadeIn(base_text), FadeIn(height_text), run_time=0.5)",
        "                if not formula:",
        "                    result = _mobj('', 'S = πr²', 32)",
        "                    result.move_to(DOWN * 3.12)",
        "                    self.play(FadeIn(result, shift=UP * 0.08), run_time=0.4)",
        "            self.wait(1.3)",
        "",
        "        self.wait(1.4)",
        "",
    ]), "circle-area dissection template"


def _parse_motion_params(texts: list[str]) -> tuple[float, float, float]:
    joined = " ".join(texts)
    v_match = _V_RE.search(joined)
    a_match = _A_RE.search(joined)
    t_match = _T_RE.search(joined)
    v = float(v_match.group(1)) if v_match else 2.0
    a = float(a_match.group(1)) if a_match else 0.0
    duration = float(t_match.group(1)) if t_match else 4.0
    v = max(-50.0, min(50.0, v))
    a = max(-30.0, min(30.0, a))
    duration = max(1.0, min(15.0, duration))
    return v, a, duration


def _build_motion(
    *,
    title: str,
    steps: list[tuple[str, str, str]],
    v: float,
    a: float,
    duration: float,
    zh: bool,
) -> tuple[str, str]:
    """Uniform-motion / uniform-acceleration track + synchronized s-t graph."""
    def s_of(t: float) -> float:
        return v * t + 0.5 * a * t * t

    samples = []
    steps_n = 40
    for index in range(steps_n + 1):
        t = duration * index / steps_n
        samples.append([round(t, 4), round(s_of(t), 4)])
    values = [p[1] for p in samples]
    lo, hi = min(values), max(values)
    if hi - lo < 1.0:
        lo -= 0.5
        hi += 0.5
    s_lo = min(0.0, min(values))
    s_hi = max(0.0, max(values))
    if s_hi - s_lo < 1e-6:
        s_lo, s_hi = -0.5, 0.5
    pad = (s_hi - s_lo) * 0.12
    s_min, s_max = round(s_lo - pad, 3), round(s_hi + pad, 3)
    t_step = _nice_step(duration, 6)
    s_step = _nice_step(s_max - s_min, 5)
    points_literal = "[" + ", ".join(f"[{p[0]}, {p[1]}]" for p in samples) + "]"
    formula_text = "s = vt" if abs(a) < 1e-9 else ("s = v₀t + ½at²" if zh else "s = v0 t + 1/2 a t^2")
    t_label = "t =" if zh else "t ="
    s_label = "s =" if zh else "s ="
    return "\n".join([
        _shared_preamble(),
        f"TITLE = {_py(title or ('运动图像' if zh else 'Motion graphs'))}",
        _step_tuples(steps),
        f"V0 = {round(v, 4)}",
        f"ACC = {round(a, 4)}",
        f"DURATION = {round(duration, 4)}",
        f"SAMPLES = {points_literal}",
        f"T_RANGE = [0, {round(duration, 4)}, {t_step}]",
        f"S_RANGE = [{s_min}, {s_max}, {s_step}]",
        f"S_LO = {round(s_lo, 4)}",
        f"S_HI = {round(s_hi, 4)}",
        f"FORMULA_TEXT = {_py(formula_text)}",
        f"T_LABEL = {_py(t_label)}",
        f"S_LABEL = {_py(s_label)}",
        "",
        "",
        "def _s(t):",
        "    return V0 * t + 0.5 * ACC * t * t",
        "",
        "",
        "class Lesson(Scene):",
        "    def construct(self):",
        "        rule = _header(self, TITLE)",
        "",
        "        TRACK_Y = 1.45",
        "        TRACK_LEFT = -4.6",
        "        TRACK_RIGHT = 4.6",
        "        track = Line(np.array([TRACK_LEFT, TRACK_Y, 0.0]), np.array([TRACK_RIGHT, TRACK_Y, 0.0]),",
        "                      stroke_width=5, color=GRAY)",
        "        self.play(Create(track), run_time=0.6)",
        "",
        "        clock = ValueTracker(0.0)",
        "",
        "        def _ball():",
        "            frac = (_s(clock.get_value()) - S_LO) / max(S_HI - S_LO, 1e-6)",
        "            frac = max(0.0, min(1.0, frac))",
        "            xpos = TRACK_LEFT + frac * (TRACK_RIGHT - TRACK_LEFT)",
        "            return Circle(radius=0.17, fill_color=BLUE, fill_opacity=1, stroke_width=0).move_to(",
        "                np.array([xpos, TRACK_Y + 0.2, 0.0]))",
        "",
        "        ball = always_redraw(_ball)",
        "        self.add(ball)",
        "",
        "        axes = Axes(",
        "            x_range=T_RANGE,",
        "            y_range=S_RANGE,",
        "            x_length=8.6,",
        "            y_length=2.5,",
        "            tips=False,",
        "            axis_config={\"include_numbers\": True, \"font_size\": 18, \"stroke_width\": 2},",
        "        )",
        "        axes.move_to(np.array([0.0, -1.25, 0.0]))",
        "        curve = VMobject(stroke_width=4, color=YELLOW)",
        "        curve.set_points_as_corners([axes.c2p(t, s) for t, s in SAMPLES])",
        "        self.play(Create(axes), run_time=0.6)",
        "        self.play(Create(curve), run_time=1.2)",
        "",
        "        marker = always_redraw(lambda: Dot(",
        "            axes.c2p(clock.get_value(), _s(clock.get_value())), color=RED, radius=0.07))",
        "        self.add(marker)",
        "",
        "        t_text = Text(T_LABEL, font_size=22, color=BLUE).move_to(np.array([-3.2, 0.72, 0.0]))",
        "        t_num = always_redraw(lambda: DecimalNumber(",
        "            clock.get_value(), num_decimal_places=1, font_size=28, color=BLUE,",
        "        ).next_to(t_text, RIGHT, buff=0.18))",
        "        s_text = Text(S_LABEL, font_size=22, color=BLUE).move_to(np.array([0.6, 0.72, 0.0]))",
        "        s_num = always_redraw(lambda: DecimalNumber(",
        "            _s(clock.get_value()), num_decimal_places=1, font_size=28, color=BLUE,",
        "        ).next_to(s_text, RIGHT, buff=0.18))",
        "        self.add(t_text, t_num, s_text, s_num)",
        "",
        "        head = None",
        "        formula_mob = None",
        "        note_mob = None",
        "        last_index = len(STEPS) - 1",
        "        for index, (headline, formula, note) in enumerate(STEPS):",
        "            if head is not None:",
        "                self.play(FadeOut(head), run_time=0.15)",
        "            if formula_mob is not None:",
        "                self.play(FadeOut(formula_mob), run_time=0.12)",
        "            if note_mob is not None:",
        "                self.play(FadeOut(note_mob), run_time=0.12)",
        "            new_head = Text(headline or TITLE, font_size=26, color=BLUE)",
        "            new_head.next_to(rule, DOWN, buff=0.25)",
        "            _fit(new_head, 11.4)",
        "            self.play(FadeIn(new_head, shift=DOWN * 0.12), run_time=0.45)",
        "            head = new_head",
        "            if formula:",
        "                formula_mob = _mobj('', formula, 30)",
        "                formula_mob.move_to(DOWN * 3.12)",
        "                _fit(formula_mob, 10.4)",
        "                self.play(FadeIn(formula_mob, shift=UP * 0.08), run_time=0.3)",
        "            elif index == 0:",
        "                formula_mob = Text(FORMULA_TEXT, font_size=26, color=GRAY)",
        "                formula_mob.move_to(DOWN * 3.12)",
        "                self.play(FadeIn(formula_mob, shift=UP * 0.08), run_time=0.3)",
        "            if note:",
        "                note_mob = Text(note, font_size=18, color=GRAY)",
        "                note_mob.move_to(DOWN * 3.66)",
        "                _fit(note_mob, 10.4)",
        "                self.play(FadeIn(note_mob, shift=UP * 0.08), run_time=0.25)",
        "            if index > 0:",
        "                target_t = DURATION * index / max(1, last_index)",
        "                self.play(clock.animate.set_value(target_t), run_time=1.6)",
        "            self.wait(0.9)",
        "",
        "        self.wait(1.4)",
        "",
    ]), f"motion template (v={v:g}, a={a:g}, t={duration:g})"


def _fmt_x_term(value: float) -> str:
    sign = "+" if value >= 0 else "-"
    return f"{sign} {abs(value):g}x"


def _fmt_paren(value: float) -> str:
    sign = "+" if value >= 0 else "-"
    return f"(x {sign} {abs(value):g})"


def _build_complete_square(
    *,
    title: str,
    steps: list[tuple[str, str, str]],
    a: float,
    b: float,
    c: float,
    zh: bool,
) -> tuple[str, str]:
    """Area model for x^2 + bx + c -> (x + b/2)^2 + (c - b^2/4)."""
    p = b / 2.0
    p_abs = abs(p)
    p_sq = p * p
    q = c - p_sq
    big_side = 2.2 + 1.1
    x0 = -big_side / 2.0
    y0 = -0.25 - big_side / 2.0
    completed = f"{_fmt_paren(p)}²" + (
        f" {'+' if q >= 0 else '-'} {abs(q):g}" if abs(q) > 1e-9 else ""
    )
    c_term = f"+ {c:g}" if c >= 0 else f"- {abs(c):g}"
    default_formula = f"x² {_fmt_x_term(b)} + {p_sq:g} = {_fmt_paren(p)}²"
    if abs(q) > 1e-9:
        default_formula = f"x² {_fmt_x_term(b)} {c_term} = {completed}"
    left_label = "x²"
    rect_label = f"{p_abs:g}x"
    small_label = f"{p_sq:g}"
    big_label = f"{_fmt_paren(p)}²"
    head_defaults = (
        [("摆出 x² 与两块矩形", "x² + bx", "把一次项拆成两块"),
         ("两块矩形围在正方形右侧和上方", "", "长都是 x"),
         ("补上角上的小正方形", "", "边长是 b/2"),
         ("得到完全平方式", default_formula, "多补的要减去")]
        if zh
        else [("Lay out x² and two rectangles", "x² + bx", "split the linear term"),
              ("Wrap them on the right and top", "", "both have length x"),
              ("Add the corner square", "", "side b/2"),
              ("Read the completed square", default_formula, "subtract what was added")]
    )
    return "\n".join([
        _shared_preamble(),
        f"TITLE = {_py(title or ('配方法面积模型' if zh else 'Completing the square'))}",
        _step_tuples(steps),
        f"L = 2.2",
        f"PW = 1.1",
        f"X0 = {round(x0, 4)}",
        f"Y0 = {round(y0, 4)}",
        f"LEFT_LABEL = {_py(left_label)}",
        f"RECT_LABEL = {_py(rect_label)}",
        f"SMALL_LABEL = {_py(small_label)}",
        f"BIG_LABEL = {_py(big_label)}",
        f"DEFAULT_FORMULA = {_py(default_formula)}",
        "",
        "",
        "def _rect(w, h, cx, cy, color, opacity):",
        "    return Rectangle(width=w, height=h, stroke_color=WHITE, stroke_width=2.5,",
        "                     fill_color=color, fill_opacity=opacity).move_to(np.array([cx, cy, 0.0]))",
        "",
        "",
        "class Lesson(Scene):",
        "    def construct(self):",
        "        rule = _header(self, TITLE)",
        "",
        "        square = _rect(L, L, X0 + L / 2, Y0 + L / 2, BLUE, 0.38)",
        "        right_rect = _rect(PW, L, X0 + L + PW / 2, Y0 + L / 2, GREEN, 0.38)",
        "        top_rect = _rect(L, PW, X0 + L / 2, Y0 + L + PW / 2, GREEN, 0.38)",
        "        small = _rect(PW, PW, X0 + L + PW / 2, Y0 + L + PW / 2, YELLOW, 0.5)",
        "        big_outline = Rectangle(width=L + PW, height=L + PW, stroke_color=YELLOW,",
        "                                stroke_width=3, fill_opacity=0)",
        "        big_outline.move_to(np.array([X0 + (L + PW) / 2, Y0 + (L + PW) / 2, 0.0]))",
        "",
        "        l_square = Text(LEFT_LABEL, font_size=28, color=WHITE)",
        "        l_square.move_to(square.get_center())",
        "        l_right = Text(RECT_LABEL, font_size=24, color=WHITE)",
        "        l_right.move_to(right_rect.get_center())",
        "        l_top = Text(RECT_LABEL, font_size=24, color=WHITE)",
        "        l_top.move_to(top_rect.get_center())",
        "        l_small = Text(SMALL_LABEL, font_size=22, color=BLACK)",
        "        l_small.move_to(small.get_center())",
        "        l_big = Text(BIG_LABEL, font_size=28, color=YELLOW)",
        "        l_big.move_to(np.array([X0 + (L + PW) / 2, Y0 + (L + PW) / 2, 0.0]))",
        "",
        "        head = None",
        "        formula_mob = None",
        "        note_mob = None",
        "        small_shown = False",
        "        last_index = len(STEPS) - 1",
        "",
        "        for index, (headline, formula, note) in enumerate(STEPS):",
        "            if head is not None:",
        "                self.play(FadeOut(head), run_time=0.15)",
        "            if formula_mob is not None:",
        "                self.play(FadeOut(formula_mob), run_time=0.12)",
        "            if note_mob is not None:",
        "                self.play(FadeOut(note_mob), run_time=0.12)",
        "            new_head = Text(headline or TITLE, font_size=26, color=BLUE)",
        "            new_head.next_to(rule, DOWN, buff=0.25)",
        "            _fit(new_head, 11.4)",
        "            self.play(FadeIn(new_head, shift=DOWN * 0.12), run_time=0.45)",
        "            head = new_head",
        "",
        "            if formula:",
        "                formula_mob = _mobj('', formula, 30)",
        "                formula_mob.move_to(DOWN * 3.12)",
        "                _fit(formula_mob, 10.4)",
        "                self.play(FadeIn(formula_mob, shift=UP * 0.08), run_time=0.35)",
        "            elif index == last_index:",
        "                formula_mob = Text(DEFAULT_FORMULA, font_size=26, color=GRAY)",
        "                formula_mob.move_to(DOWN * 3.12)",
        "                _fit(formula_mob, 10.4)",
        "                self.play(FadeIn(formula_mob, shift=UP * 0.08), run_time=0.35)",
        "            if note:",
        "                note_mob = Text(note, font_size=18, color=GRAY)",
        "                note_mob.move_to(DOWN * 3.66)",
        "                _fit(note_mob, 10.4)",
        "                self.play(FadeIn(note_mob, shift=UP * 0.08), run_time=0.25)",
        "",
        "            if index == 0:",
        "                self.play(FadeIn(square), FadeIn(right_rect), FadeIn(top_rect), run_time=0.8)",
        "                self.play(FadeIn(l_square), FadeIn(l_right), FadeIn(l_top), run_time=0.5)",
        "            elif index == 1 and last_index >= 3:",
        "                self.play(Indicate(right_rect, color=GREEN, scale_factor=1.04),",
        "                          Indicate(top_rect, color=GREEN, scale_factor=1.04), run_time=0.9)",
        "            if index >= 1 and not small_shown and (index >= 2 or last_index <= 2):",
        "                self.play(FadeIn(small), FadeIn(l_small), Create(big_outline),",
        "                          FadeIn(l_big), run_time=0.9)",
        "                small_shown = True",
        "            self.wait(1.2)",
        "",
        "        if not small_shown:",
        "            self.play(FadeIn(small), FadeIn(l_small), Create(big_outline),",
        "                      FadeIn(l_big), run_time=0.9)",
        "        self.wait(1.4)",
        "",
    ]), f"complete-square template (a={a:g}, b={b:g}, c={c:g})"


def detect_visual_template(
    *,
    user_input: str,
    analysis: Any = None,
    design: Any = None,
) -> str | None:
    """Return ``"tangent_secant"`` / ``"function_curve"`` /
    ``"circle_area"`` / ``"motion"`` / ``"complete_square"`` / ``None``."""
    texts = _candidate_texts(user_input, analysis, design)
    lowered = " ".join(texts).lower()
    if any(keyword in lowered for keyword in _CIRCLE_AREA_KEYWORDS):
        return "circle_area"
    if any(keyword in lowered for keyword in _MOTION_KEYWORDS):
        return "motion"
    if any(keyword in lowered for keyword in _COMPLETE_SQUARE_KEYWORDS):
        expression = extract_expression(texts)
        coeffs = _quadratic_coefficients(expression) if expression else None
        if coeffs is not None:
            a, b, _c = coeffs
            if abs(a - 1.0) <= 1e-6 and abs(b) > 1e-6:
                return "complete_square"
    expression = extract_expression(texts)
    if not expression:
        return None
    if any(keyword in lowered for keyword in _TANGENT_KEYWORDS):
        return "tangent_secant"
    if any(keyword in lowered for keyword in _CURVE_KEYWORDS):
        return "function_curve"
    return None


def build_visual_template_code(
    *,
    user_input: str,
    analysis: Any = None,
    design: Any = None,
) -> tuple[str, str] | None:
    """Return ``(manim_code, rationale)`` for a detected visual process."""
    kind = detect_visual_template(user_input=user_input, analysis=analysis, design=design)
    if kind is None:
        return None
    texts = _candidate_texts(user_input, analysis, design)
    title = str(getattr(design, "title", "") or "").strip() or str(user_input or "").strip()[:30]
    if kind == "circle_area":
        default_rows = (
            [("把圆分成若干等份", "", "扇形越多，越接近直线"),
             ("交错拼成近似长方形", "", "面积没有增减"),
             ("长≈πr，宽≈r，得 S=πr²", "S = πr²", "所以圆面积是 πr²")]
            if _is_zh(user_input, title)
            else [("Cut the circle into equal sectors", "", "more sectors, straighter edges"),
                  ("Interlace them into a rectangle", "", "area is unchanged"),
                  ("length ≈ πr, height ≈ r, so S=πr²", "S = πr²", "area of a circle")]
        )
        try:
            return _build_circle_area(
                title=title,
                steps=_steps_of(design, analysis, default_rows),
                zh=_is_zh(user_input, title),
            )
        except ExpressionError:
            return None
    if kind == "complete_square":
        expression = extract_expression(texts)
        coeffs = _quadratic_coefficients(expression) if expression else None
        if coeffs is None:
            return None
        a, b, c = coeffs
        default_rows = (
            [("摆出 x² 与两块矩形", "x² + bx", "把一次项拆成两块"),
             ("两块矩形围在正方形右侧和上方", "", "长都是 x"),
             ("补上角上的小正方形", "", "边长是 b/2"),
             ("得到完全平方式", "", "多补的要减去")]
            if _is_zh(user_input, title)
            else [("Lay out x² and two rectangles", "x² + bx", "split the linear term"),
                  ("Wrap them on the right and top", "", "both have length x"),
                  ("Add the corner square", "", "side b/2"),
                  ("Read the completed square", "", "subtract what was added")]
        )
        try:
            return _build_complete_square(
                title=title,
                steps=_steps_of(design, analysis, default_rows),
                a=a,
                b=b,
                c=c,
                zh=_is_zh(user_input, title),
            )
        except ExpressionError:
            return None
    if kind == "motion":
        default_rows = (
            [("看清运动过程", "", "物体沿直线运动"),
             ("读出位移与时间", "s = vt", "位移随时间均匀增加"),
             ("对照 s-t 图像", "", "图像的斜率表示速度")]
            if _is_zh(user_input, title)
            else [("Watch the motion", "", "the object moves along a line"),
                  ("Read displacement and time", "s = v t", "displacement grows evenly"),
                  ("Compare with the s-t graph", "", "the slope is the velocity")]
        )
        v, a, duration = _parse_motion_params(texts)
        try:
            return _build_motion(
                title=title,
                steps=_steps_of(design, analysis, default_rows),
                v=v,
                a=a,
                duration=duration,
                zh=_is_zh(user_input, title),
            )
        except ExpressionError:
            return None
    expression = extract_expression(texts)
    if not expression:
        return None
    steps = _steps_of(design, analysis)
    zh = _is_zh(user_input, title, *[row[0] for row in steps])
    try:
        if kind == "tangent_secant":
            # Prefer the request/title (where the point is stated) over step
            # formulas (which may list roots like "x=-1, 3").
            point_texts = [
                str(user_input or ""),
                str(getattr(analysis, "learning_goal", "") or ""),
                str(getattr(design, "title", "") or ""),
            ]
            match = None
            for candidate_text in point_texts:
                match = _X_POINT_RE.search(candidate_text)
                if match:
                    break
            x0 = float(match.group(1)) if match else 1.0
            return _build_tangent(
                title=title,
                steps=steps,
                expression=expression,
                x0=x0,
                zh=zh,
            )
        return _build_curve(
            title=title,
            steps=steps,
            expression=expression,
            zh=zh,
        )
    except ExpressionError:
        return None
