"""Utility helpers for the visualize pipeline."""

from __future__ import annotations

import json
import math
import re
import unicodedata

import defusedxml.ElementTree as ET

from deeptutor.agents._shared.json_output import extract_json_object

_MERMAID_KEYWORDS = (
    "graph",
    "flowchart",
    "sequenceDiagram",
    "classDiagram",
    "stateDiagram-v2",
    "stateDiagram",
    "erDiagram",
    "gantt",
    "mindmap",
    "pie",
    "journey",
    "gitGraph",
    "timeline",
    "quadrantChart",
    "requirementDiagram",
    "sankey-beta",
    "xychart-beta",
    "block-beta",
    "C4Context",
)


def extract_code_block(text: str, language: str = "") -> str:
    """Extract a fenced code block from LLM output.

    If *language* is given the block must start with that tag;
    otherwise any triple-backtick fence is accepted.
    """
    # Closing fence may sit on the same line as the last content line.
    if language:
        pattern = rf"```{re.escape(language)}\s*\n([\s\S]*?)\n?```"
    else:
        pattern = r"```[A-Za-z]*\s*\n([\s\S]*?)\n?```"
    match = re.search(pattern, text or "", re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return (text or "").strip()


def is_valid_html_document(html: str) -> bool:
    """Heuristic check that *html* looks like a renderable HTML fragment."""
    if not html:
        return False
    lowered = html.lower()
    return "<html" in lowered or "<!doctype" in lowered or "<body" in lowered or "<div" in lowered


def build_fallback_html(*, title: str, summary: str = "", note: str = "") -> str:
    """Build a minimal, self-contained fallback HTML page.

    Used when the model fails to produce a renderable HTML document, so the
    user still gets *something* shown in the iframe instead of a blank panel.
    """
    safe_title = (title or "Visualization").strip() or "Visualization"
    safe_summary = (summary or "").replace("\n", "<br>") or (
        "The model did not return a renderable HTML document."
    )
    safe_note = (note or "").replace("\n", "<br>")

    note_block = (
        f'<div class="note"><strong>Note:</strong><br>{safe_note}</div>' if safe_note else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{safe_title}</title>
<style>
  *{{margin:0;padding:0;box-sizing:border-box;}}
  body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;
       background:linear-gradient(135deg,#F8FAFC 0%,#EFF6FF 100%);
       min-height:100vh;padding:2rem;color:#1E293B;}}
  .card{{max-width:760px;margin:0 auto;background:#fff;border-radius:16px;
        padding:1.75rem 2rem;box-shadow:0 4px 6px -1px rgba(0,0,0,.08);}}
  h1{{color:#1E40AF;font-size:1.4rem;margin-bottom:1rem;}}
  .summary{{line-height:1.7;color:#475569;}}
  .note{{margin-top:1rem;padding:0.9rem 1rem;background:#FEF3C7;
        border-left:4px solid #F59E0B;border-radius:0 8px 8px 0;color:#92400E;}}
</style>
</head>
<body>
  <div class="card">
    <h1>{safe_title}</h1>
    <div class="summary">{safe_summary}</div>
    {note_block}
  </div>
</body>
</html>"""


def _strip_outer_fence(text: str) -> str:
    """Drop a single wrapping triple-backtick fence, if present."""
    stripped = (text or "").strip()
    match = re.match(r"^```[A-Za-z]*\s*\n?([\s\S]*?)\n?```$", stripped)
    return match.group(1).strip() if match else stripped


# --- Math-content checks -------------------------------------------------
#
# These catch the two failure modes that make a K12 figure useless even though
# it parses, renders, and passes every structural check:
#
# 1. A whole English sentence dropped inside `$...$`. KaTeX math mode discards
#    every space, so "is symmetric about 0" arrives on screen as
#    "issymmetricabout0". The figure looks broken and the sentence is gone.
# 2. A `function-graph` figure drawn by hand. Manually placed SVG paths (or, in
#    the worst case, an `<circle>` used as a stand-in for a curve) cannot
#    follow f(x); a `\ln|x|` branch gets closed into a fake ellipse because the
#    x→0 asymptote joins the two ends. Only a sampled canvas gets this right.

_MATH_SPAN_RE = re.compile(r"(?<!\\)\$\$?([^$\n<>]{1,600}?)(?<!\\)\$\$?")
_TEXT_WRAPPER_RE = re.compile(r"\\text(?:rm|bf|it|sf|tt)?\s*\{[^{}]*\}")
# Two-letter-or-longer words run together: one or two may legitimately be
# variable names ("sin x"), three is prose.
_PROSE_RUN_RE = re.compile(r"[A-Za-z]{2,}(?:\s+[A-Za-z]{2,}){2,}")
_CANVAS_RE = re.compile(r"<canvas\b", re.IGNORECASE)
_CANVAS_2D_RE = re.compile(r"getContext\s*\(\s*['\"]2d['\"]\s*\)")
# Genre-less function-graph sniffing. The chat pipeline never runs the
# analysis step that tags a figure as ``function-graph``, so a continuous
# y=f(x) curve drawn by hand used to slip past every gate: the asymptote
# check below only fires on tan/log. Require both a hand-drawn curve
# primitive and a function/axis clue before applying the canvas rule, so a
# plain illustration with a decorative <path> stays untouched.
_HAND_DRAWN_CURVE_RE = re.compile(
    r"<(?:path|polyline|ellipse|circle)\b", re.IGNORECASE
)
_FUNCTION_HINT_RE = re.compile(
    r"Math\.(?:pow|sin|cos|tan|log|log2|log10|exp|sqrt|abs|atan|asin|acos)\s*\("
    r"|\bf\s*\(\s*x\s*\)"
    r"|\by\s*=(?!\s*['\"])\s*"
    r"|ln\s*\|?\s*x\s*\|?"
    r"|坐标轴|坐标系|函数图像|[xy]\s*轴"
    r"|\baxis\b|\baxes\b|\bplot\b|\bcurve\b|曲线",
    re.IGNORECASE,
)
# Functions with a break in their domain: tan/log are undefined somewhere in
# every real window a K12 figure uses, so a continuous stroke always bridges a
# gap that should stay open. Checked without a genre: the chat pipeline never
# runs the analysis step that would otherwise tag the figure.
_ASYMPTOTE_FN_RE = re.compile(r"Math\.(?:tan|log|log2|log10)\b")
_FINITE_GUARD_RE = re.compile(r"(?:Number\.)?isFinite\s*\(")


def _math_prose_error(code: str) -> str | None:
    for match in _MATH_SPAN_RE.finditer(code):
        body = _TEXT_WRAPPER_RE.sub(" ", match.group(1))
        run = _PROSE_RUN_RE.search(body)
        if run:
            snippet = " ".join(match.group(0).split())[:80]
            return (
                "Math mode contains prose: "
                f"`{snippet}` — KaTeX drops every space inside $...$, so this "
                f'renders as "{run.group(0).replace(" ", "")}". Move the words '
                "outside $...$ or wrap them in \\text{...}."
            )
    return None


def _looks_like_function_graph(code: str) -> bool:
    """True when a genre-less HTML payload is probably a hand-drawn y=f(x) graph.

    The chat pipeline submits HTML through the generic html visualizer and
    never carries a ``visual_genre``. A properly sampled canvas (2d context
    plus Math.* evaluation) is left alone, and so is an ordinary illustration
    with a decorative <path> but no function/axis clue. False positives cost
    one targeted repair pass, false negatives cost a broken plot, so we require
    a curve primitive *and* a function clue. An empty decorative <canvas> does
    not count as sampled.
    """
    if not _HAND_DRAWN_CURVE_RE.search(code) and not _CANVAS_RE.search(code):
        return False
    if not _FUNCTION_HINT_RE.search(code):
        return False
    if _CANVAS_2D_RE.search(code) and "Math." in code:
        return False
    return True


def _function_graph_error(code: str) -> str | None:
    if not _CANVAS_RE.search(code):
        return (
            "A function-graph figure must draw on a <canvas> and evaluate f(x) "
            "over a sample loop. Hand-placed SVG paths and <circle>/<ellipse> "
            "approximations of a curve are not allowed — they cannot follow "
            "f(x) and turn asymptotes into fake closed shapes."
        )
    if not _CANVAS_2D_RE.search(code):
        return "The function-graph canvas never calls getContext('2d')."
    if "Math." not in code:
        return (
            "The function-graph figure never evaluates f(x) (no Math.* call), so "
            "the curve is not sampled from the function."
        )
    return None


def _canvas_curve_error(code: str) -> str | None:
    """Catch a discontinuous f(x) drawn as a single continuous stroke.

    The chat pipeline submits HTML through the generic html visualizer, so it
    never carries a ``visual_genre``. This check does not need one: ``tan`` and
    ``log`` always have a break in the domain, and a renderer that never asks
    whether the sample is finite will join both branches across it.
    """
    if not _ASYMPTOTE_FN_RE.search(code):
        return None
    if _FINITE_GUARD_RE.search(code):
        return None
    if _CANVAS_RE.search(code):
        return (
            "This graph evaluates Math.tan/Math.log, which has a break in its "
            "domain, but the canvas never tests Number.isFinite before lineTo, "
            "so the two branches get joined by a line across the asymptote. "
            "Sample f(x) in a loop, and lift the pen (moveTo) whenever the "
            "value is not finite or jumps by more than half the y-window."
        )
    if "<svg" in code.lower():
        return (
            "This graph evaluates Math.tan/Math.log with hand-placed SVG paths. "
            "A path cannot follow f(x) and closes across the asymptote. Draw it "
            "on a <canvas> with a sample loop, and lift the pen at every "
            "non-finite or jumping value."
        )
    return None


_SVG_SKIP_TAGS = {
    "defs", "marker", "clippath", "mask", "pattern", "symbol", "title",
    "desc", "style", "script", "metadata",
}
_SVG_DRAWABLE_TAGS = {
    "text", "rect", "circle", "ellipse", "line", "polyline", "polygon",
    "path", "use", "image",
}
_SVG_NUMBER_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)(?:px)?\s*$")


def _svg_local_tag(tag: object) -> str:
    return str(tag).split("}")[-1].lower()


def _svg_number(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    match = _SVG_NUMBER_RE.match(value)
    return float(match.group(1)) if match else None


def _svg_style_prop(style: str, name: str) -> str:
    for part in style.split(";"):
        if ":" not in part:
            continue
        key, value = part.split(":", 1)
        if key.strip().lower() == name:
            return value.strip()
    return ""


def _approx_svg_text_width(text: str, size: float) -> float:
    """Conservative glyph-width estimate for K12 labels (CJK ≈ 1em, Latin ≈ .58em)."""
    units = 0.0
    for char in text:
        if char.isspace():
            units += 0.33
        elif ord(char) >= 0x2E80 or unicodedata.east_asian_width(char) in ("W", "F"):
            units += 1.0
        else:
            units += 0.58
    return units * size


def _svg_layout_error(root: ET.Element) -> str | None:
    """Cheap static layout audit for generated SVG figures.

    This follows the deterministic screenshot/layout gates of Visualize, Anatomy
    and Whiteboard AI Tutor, but stays pure-Python and failure-open: only
    untransformed or simply translated text boxes are measured, so a transform-heavy or
    unusual SVG is never rejected on a guess. It catches the two failures that
    make an otherwise valid diagram unreadable: labels clipped by the viewBox
    and labels drawn on top of each other.
    """
    view_box_raw = str(root.attrib.get("viewBox") or "").replace(",", " ").split()
    if len(view_box_raw) != 4:
        return None
    try:
        vb_x, vb_y, vb_w, vb_h = (float(value) for value in view_box_raw)
    except ValueError:
        return None
    if vb_w <= 0 or vb_h <= 0:
        return None

    drawable = False
    boxes: list[tuple[float, float, float, float, str, bool]] = []

    def walk(element: ET.Element, *, dx: float = 0, dy: float = 0) -> None:
        nonlocal drawable
        tag = _svg_local_tag(element.tag)
        if tag in _SVG_SKIP_TAGS:
            return
        if tag in _SVG_DRAWABLE_TAGS:
            drawable = True
        transform = element.get("transform", "").strip()
        # Only pure translations preserve text metrics and axis alignment.
        if transform and (match := re.fullmatch(
            r"translate\(\s*([+-]?(?:\d+\.?\d*|\.\d+))(?:(?:\s*,\s*|\s+)([+-]?(?:\d+\.?\d*|\.\d+)))?\s*\)",
            transform,
        )):
            dx += float(match[1])
            dy += float(match[2] or 0)
            if math.isfinite(dx) and math.isfinite(dy):
                transform = ""
        if transform or "transform" in str(
            element.attrib.get("style") or ""
        ).lower():
            for descendant in element.iter():
                if isinstance(descendant.tag, str) and _svg_local_tag(descendant.tag) in _SVG_DRAWABLE_TAGS:
                    drawable = True
                    break
            return
        if tag == "text":
            # Positioned tspans/textPath use per-span coordinates; skip them
            # instead of guessing a box that may not match the browser.
            children = [child for child in list(element) if isinstance(child.tag, str)]
            if children:
                return
            text = " ".join("".join(element.itertext()).split())
            if not text:
                return
            x = _svg_number(element.attrib.get("x"))
            y = _svg_number(element.attrib.get("y"))
            if x is None or y is None:
                return
            x += dx
            y += dy
            if not math.isfinite(x) or not math.isfinite(y):
                return
            style = str(element.attrib.get("style") or "")
            size = _svg_number(element.attrib.get("font-size"))
            if size is None:
                style_size = _svg_style_prop(style, "font-size")
                size = _svg_number(style_size) if style_size else None
            if size is None:
                classes = set(str(element.attrib.get("class") or "").split())
                size = 12.0 if "ts" in classes else 14.0
            if not (4.0 <= size <= 200.0):
                return
            anchor = (
                str(element.attrib.get("text-anchor") or "").strip().lower()
                or _svg_style_prop(style, "text-anchor").lower()
                or "start"
            )
            width = _approx_svg_text_width(text, size)
            height = size * 1.15
            if anchor == "middle":
                left = x - width / 2.0
            elif anchor == "end":
                left = x - width
            else:
                left = x
            # The host centers SVG text vertically on y (dominant-baseline:
            # central); use the same convention for the approximate box.
            top = y - height / 2.0
            margin = max(4.0, size * 0.4)
            clipped = (
                left < vb_x - margin
                or left + width > vb_x + vb_w + margin
                or top < vb_y - margin
                or top + height > vb_y + vb_h + margin
            )
            boxes.append((left, top, left + width, top + height, text[:24], clipped))
            return
        for child in list(element):
            if isinstance(child.tag, str):
                walk(child, dx=dx, dy=dy)

    walk(root)
    if not drawable:
        return "SVG contains no visible shapes or text."

    issues: list[str] = []
    for left, top, right, bottom, label, clipped in boxes:
        if clipped:
            issues.append(
                f'text "{label}" at ({round(left)}, {round(top)})-'
                f"({round(right)}, {round(bottom)}) falls outside viewBox "
                f"({vb_x:g} {vb_y:g} {vb_w:g} {vb_h:g}); move it inside or enlarge the viewBox."
            )
    for index, a in enumerate(boxes):
        for b in boxes[index + 1:]:
            width = min(a[2], b[2]) - max(a[0], b[0])
            height = min(a[3], b[3]) - max(a[1], b[1])
            if width <= 4 or height <= 4:
                continue
            overlap = width * height
            smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
            if overlap >= smaller * 0.45:
                issues.append(
                    f'labels "{a[4]}" and "{b[4]}" overlap by '
                    f"{round(width)}x{round(height)}px; move one label or shorten the text."
                )
    if not issues:
        return None
    return "SVG layout check failed: " + " ".join(issues[:2])


def validate_visualization(
    code: str,
    render_type: str,
    visual_genre: str = "",
) -> tuple[bool, str]:
    """Cheap, deterministic, local render-ability check.

    Returns ``(ok, error)``. When ``ok`` is False, ``error`` is a short,
    LLM-actionable message used to drive a single repair pass — none of these
    failures need an LLM call to *discover*. This replaces the generic LLM
    review for the text render types: only when local validation fails do we
    spend a model call (a targeted repair, not an open-ended review).
    """
    text = (code or "").strip()
    if not text:
        return False, "Generated code is empty."

    if render_type == "svg":
        if "<svg" not in text.lower():
            return False, "SVG must contain a root <svg> element."
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            return False, f"SVG is not well-formed XML: {exc}"
        tag = root.tag.split("}")[-1].lower()
        if tag != "svg":
            return False, f"Root element must be <svg>, found <{tag}>."
        # Case-sensitive: SVG only honors the camelCase ``viewBox``; a
        # lowercase ``viewbox`` is ignored by the browser and collapses the
        # figure, so it must NOT pass validation.
        if "viewBox" not in root.attrib:
            return False, (
                "SVG root is missing a viewBox attribute (must be camelCase "
                "`viewBox`, required for responsive scaling)."
            )
        # Exact Cartesian conics need computed points. Free SVG can pass layout
        # checks even when the "curve" is flat or a chord misses its midpoint.
        words = "".join(root.itertext()).replace(" ", "")
        if re.search(r"抛物线|parabola", words, re.I) and re.search(
            r"[xy](?:²|\^2)=|[xy]=[^=]{0,20}[xy](?:²|\^2)|焦点|准线|弦|directrix|chord", words, re.I
        ):
            return False, (
                "Analytic parabola diagrams require computed coordinates. "
                "Retry with plot using expression for each curve and line, "
                "or geogebra for implicit curves. Include both intersections."
            )
        layout_error = _svg_layout_error(root)
        if layout_error:
            return False, layout_error
        return True, ""

    if render_type == "chartjs":
        candidate = _strip_outer_fence(text)
        try:
            config = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            return False, (
                "Chart.js config must be strict JSON: double-quoted keys, no "
                "function callbacks, no comments, no trailing commas."
            )
        if not isinstance(config, dict):
            return False, "Chart.js config must be a JSON object."
        missing = [field for field in ("type", "data") if field not in config]
        if missing:
            return False, f"Chart.js config is missing required field(s): {', '.join(missing)}."
        from deeptutor.services.chart_alignment import chart_problem
        problem = chart_problem(config)
        return not problem, problem

    if render_type == "mermaid":
        first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        # `---` front-matter and `%%{init}` directives are valid lead-ins.
        if (
            first_line.startswith(_MERMAID_KEYWORDS)
            or first_line.startswith("%%")
            or first_line.startswith("---")
        ):
            return True, ""
        return False, (
            "Mermaid code must start with a valid diagram keyword (graph, "
            "flowchart, sequenceDiagram, classDiagram, stateDiagram-v2, "
            "erDiagram, gantt, mindmap, ...)."
        )

    if render_type == "mindmap":
        if text.startswith("```"):
            return False, "Mermaid mindmap output must be raw DSL without a Markdown fence."
        lines = [
            (line, len(line) - len(line.lstrip()))
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("%%")
        ]
        if not lines or lines[0][0].strip() != "mindmap":
            return False, "Mermaid mindmap output must start with the `mindmap` keyword."
        if len(lines) < 2:
            return False, "Mermaid mindmap output must contain exactly one non-empty root node."
        root_indent = lines[1][1]
        if any(indent <= root_indent for _, indent in lines[2:]):
            return False, "Mermaid mindmap output must contain exactly one non-empty root node."
        if not any(indent > root_indent for _, indent in lines[2:]):
            return False, "Mermaid mindmap output needs at least one child branch."
        return True, ""

    if render_type == "html":
        if not is_valid_html_document(text):
            return False, "Output does not look like a renderable HTML document."
        prose_error = _math_prose_error(text)
        if prose_error:
            return False, prose_error
        if visual_genre == "function-graph":
            graph_error = _function_graph_error(text)
            if graph_error:
                return False, graph_error
        # Genre-less callers (chat web / html visualizer) still get the
        # asymptote gate: it is a property of the function, not of the route.
        curve_error = _canvas_curve_error(text)
        if curve_error:
            return False, curve_error
        # A continuous function drawn by hand (y = 2^x, y = x^2, ...) is not
        # caught by the asymptote gate, and the chat pipeline never tags it
        # with ``visual_genre``. Sniff the payload and apply the same canvas
        # requirement the book pipeline gets from an explicit genre.
        if _looks_like_function_graph(text):
            graph_error = _function_graph_error(text)
            if graph_error:
                return False, graph_error
        return True, ""

    # Unknown render types are not gated.
    return True, ""


__all__ = [
    "build_fallback_html",
    "extract_code_block",
    "extract_json_object",
    "is_valid_html_document",
    "validate_visualization",
]
