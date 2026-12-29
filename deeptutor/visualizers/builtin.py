"""Built-in and bundled visualizer type declarations."""

from __future__ import annotations

import json
import re
from typing import Any

from deeptutor.tools.vision.ggb_validator import validate_ggbscript

from .chemeq import validate_chemeq_payload
from .circuit import validate_circuit_payload
from deeptutor.services.fraction_bars import validate_fraction_bars
from .column_arithmetic import validate_column_arithmetic_payload
from .diagrams import (
    validate_bar_payload,
    validate_force_payload,
    validate_geometry_payload,
    validate_plot_payload,
    validate_table_payload,
    validate_venn_payload,
)
from .formula import validate_formula_payload
from .function_lab import validate_function_lab_payload
from .geomap import validate_geomap_payload
from .magnetism import validate_magnetism_payload
from .mechanics import validate_mechanics_payload
from .molecule import validate_molecule_payload
from .timeline import validate_timeline_payload
from .labeled import validate_labeled_payload
from .numberline import validate_numberline_payload
from .optics import validate_optics_payload
from .policy import latex_visualizers_enabled
from .particle import validate_particle_payload
from .pedigree import validate_pedigree_payload
from .protocol import VisualizerManifest, VisualizerPlugin
from .scene3d import validate_scene3d_payload
from .tree import validate_tree_payload
from .views3d import validate_views3d_payload

_GENERAL = """
Generate the visualization itself, not an essay about it. Keep labels concise,
use a coherent visual hierarchy, and include only elements that help the stated
learning goal. The payload must be complete and directly renderable. Do not put
Markdown fences around the payload passed to submit_visualization.
Never present two different final values for the same quantity. If a calculation
cannot be checked, omit it rather than showing uncertain or contradictory numbers.
""".strip()


def _text_validator(render_type: str):
    def validate(raw: str) -> tuple[bool, Any, str]:
        from deeptutor.agents.visualize.utils import validate_visualization

        ok, error = validate_visualization(raw, render_type)
        if not ok:
            return False, None, error
        if render_type == "svg":
            lowered = raw.lower()
            if "<title" not in lowered or "<desc" not in lowered:
                return (
                    False,
                    None,
                    "SVG must include direct <title> and <desc> accessibility elements",
                )
        if render_type == "html":
            lowered = raw.lower()
            required = ("<!doctype", "<html", "<body", "<script")
            missing = [token for token in required if token not in lowered]
            if missing:
                return (
                    False,
                    None,
                    "Interactive HTML must be a complete document with doctype, html, "
                    f"body and script; missing: {', '.join(missing)}",
                )
            if 'name="viewport"' not in lowered and "name='viewport'" not in lowered:
                return False, None, "Interactive HTML must include a viewport meta tag"
            has_control = any(token in lowered for token in ("<button", "<input", "<select"))
            if not has_control:
                return False, None, "Interactive HTML must include a learner control"
            if "reset" not in lowered:
                return False, None, "Interactive HTML must include a reset control"
            if "aria-label" not in lowered and "<label" not in lowered:
                return False, None, "Interactive controls need labels or aria-labels"
        return True, raw, ""

    return validate


def _json_visualization_validator(render_type: str):
    def validate(raw: str) -> tuple[bool, Any, str]:
        from deeptutor.agents.visualize.utils import validate_visualization

        ok, error = validate_visualization(raw, render_type)
        if not ok:
            return False, None, error
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:  # defensive; validator is strict JSON
            return False, None, str(exc)
        if render_type == "chartjs":
            supported = {
                "bar",
                "bubble",
                "doughnut",
                "line",
                "pie",
                "polarArea",
                "radar",
                "scatter",
            }
            chart_type = data.get("type") if isinstance(data, dict) else None
            if not isinstance(chart_type, str) or chart_type not in supported:
                return False, None, f"unsupported Chart.js type: {chart_type}"
            chart_data = data.get("data")
            if not isinstance(chart_data, dict):
                return False, None, "Chart.js data must be an object"
            datasets = chart_data.get("datasets")
            if not isinstance(datasets, list) or not datasets:
                return False, None, "Chart.js data.datasets must be a non-empty array"
            for index, dataset in enumerate(datasets):
                if not isinstance(dataset, dict):
                    return False, None, f"Chart.js dataset {index} must be an object"
                if not str(dataset.get("label") or "").strip():
                    return False, None, f"Chart.js dataset {index} needs a label"
                if not isinstance(dataset.get("data"), list) or not dataset["data"]:
                    return False, None, f"Chart.js dataset {index} needs non-empty data"
            from deeptutor.services.chart_alignment import chart_problem
            problem = chart_problem(data)
            if problem:
                return False, None, problem
            if "options" in data and not isinstance(data["options"], dict):
                return False, None, "Chart.js options must be an object"
        return True, data, ""

    return validate


_GGB_POINT_DEF_RE = re.compile(
    r"^([A-Za-z][A-Za-z0-9_']*)\s*=\s*\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)\s*$"
)
_GGB_TEXT_ANCHOR_RE = re.compile(
    r'^(?:[A-Za-z][A-Za-z0-9_\']*\s*=\s*)?Text\s*\[\s*"([^"]*)"\s*,\s*'
    r"\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)"
)


def _drop_duplicate_geogebra_point_labels(
    commands: list[str],
) -> tuple[list[str], list[str]]:
    """Drop one-character Text labels that repeat GeoGebra's own point label.

    GeoGebra always draws the point name next to a defined point. A second
    Text["甲", ...] or Text["P", ...] anchored next to that point stacks two
    labels on top of each other; the validator removes only nearby
    single-character labels (Latin labels must equal the point name, CJK
    labels are treated as the same point's name) and keeps every other Text.
    """
    points: dict[str, tuple[float, float]] = {}
    for line in commands:
        match = _GGB_POINT_DEF_RE.match(line)
        if match:
            points[match.group(1)] = (float(match.group(2)), float(match.group(3)))
    if not points:
        return commands, []

    kept: list[str] = []
    removed: list[str] = []
    for line in commands:
        match = _GGB_TEXT_ANCHOR_RE.match(line)
        if match:
            label = match.group(1).strip()
            if len(label) == 1:
                x, y = float(match.group(2)), float(match.group(3))
                duplicate = any(
                    (x - px) ** 2 + (y - py) ** 2 <= 0.95**2
                    and (label == point_name or not label.isascii())
                    for point_name, (px, py) in points.items()
                )
                if duplicate:
                    removed.append(f'Removed duplicate point label {line}')
                    continue
        kept.append(line)
    return kept, removed


def _geogebra_validator(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"GeoGebra payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "GeoGebra payload must be a JSON object"
    commands = data.get("commands")
    if not isinstance(commands, list):
        return False, None, "GeoGebra payload.commands must be an array"
    clean_commands = [str(item).strip() for item in commands if str(item).strip()]
    if len(clean_commands) < 2:
        return False, None, "GeoGebra construction needs at least two commands"
    if len(clean_commands) > 100:
        return False, None, "GeoGebra construction exceeds the 100-command limit"
    fixed, warnings, errors = validate_ggbscript("\n".join(clean_commands))
    fixed_commands = [line.strip() for line in fixed.splitlines() if line.strip()]
    fixed_commands, label_warnings = _drop_duplicate_geogebra_point_labels(fixed_commands)
    warnings = [*warnings, *label_warnings]
    if errors or len(fixed_commands) < 2:
        return False, None, "; ".join(errors) or "no usable GeoGebra commands"
    app_name = str(data.get("app_name") or "geometry").strip().lower()
    if app_name not in {"geometry", "graphing", "3d", "classic"}:
        return False, None, f"unsupported GeoGebra app_name: {app_name}"
    view = data.get("view") if isinstance(data.get("view"), dict) else {}
    if not view:
        return False, None, "GeoGebra payload.view with coordinate bounds is required"
    normalized_view: dict[str, float] = {}
    for key in ("x_min", "x_max", "y_min", "y_max"):
        value = view.get(key)
        if value is None:
            continue
        try:
            normalized_view[key] = float(value)
        except (TypeError, ValueError):
            return False, None, f"GeoGebra view.{key} must be numeric"
    required_bounds = {"x_min", "x_max", "y_min", "y_max"}
    if set(normalized_view) != required_bounds:
        return False, None, "GeoGebra view must contain all four coordinate bounds"
    if normalized_view["x_min"] >= normalized_view["x_max"]:
        return False, None, "GeoGebra x_min must be smaller than x_max"
    if normalized_view["y_min"] >= normalized_view["y_max"]:
        return False, None, "GeoGebra y_min must be smaller than y_max"
    result: dict[str, Any] = {
        "app_name": app_name,
        "commands": fixed_commands,
    }
    result["view"] = normalized_view
    for key in ("show_axes", "show_grid"):
        if isinstance(data.get(key), bool):
            result[key] = data[key]
    if warnings:
        result["validation_warnings"] = warnings
    return True, result, ""


def core_visualizers() -> tuple[VisualizerPlugin, ...]:
    return (
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="svg",
                display_name="SVG",
                description="Precise explanatory illustrations and custom diagrams.",
                subjects=["general"],
                intents=["explain", "illustrate", "compare"],
                native_renderer="svg",
                payload_format="image/svg+xml",
                language_tag="svg",
                core=True,
                priority=10,
                prompt=_GENERAL
                + """

Return one well-formed raw <svg> element with xmlns and camel-case viewBox.
Use a transparent background and the host classes t/th/ts, box, arr, leader,
and c-gray/c-blue/c-teal/c-coral/c-purple/c-green/c-amber/c-red. Do not hardcode
text colors. Include <title> and <desc>. Calculate positions before drawing;
no labels, boxes or arrows may overlap or leave the viewBox.
""",
            ),
            origin="core",
            validator=_text_validator("svg"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="views3d",
                display_name="三视图（单位正方体）",
                description=(
                    "Deterministic unit-cube three-view solver: transcribe the top "
                    "and left views, then compute min/max cubes, front view and "
                    "surface area."
                ),
                subjects=["mathematics"],
                intents=["solve", "illustrate"],
                native_renderer="svg",
                payload_format="image/svg+xml",
                payload_kind="text",
                language_tag="svg",
                core=True,
                priority=9,
                prompt=_GENERAL
                + """

你是三视图题的结构化读数器。只输出一个 JSON 对象，不要 SVG、不要解释：
{"top":[[1,0,1],[1,1,1],[0,0,1]],"left":[2,3,1],"edge":1,"unit":"cm"}

规则：
- top：俯视图占位矩阵。1=该位置有小正方体，0=空。行**从上到下 = 从后到前**；
  列**从左到右**。矩阵必须 1–6 行、1–6 列，每行至少有 1 个 1。
- left：左视图每一列的高度（层数），顺序与 top 的行一致（后→前）。
  left 的长度必须等于 top 的行数，每项 1–6。
  左视图的每一列 = 俯视图同一行里最高的那一摞。
- edge：小正方体棱长（默认 1）；unit：单位（默认 cm）。
- **不要自己算**最少/最多/主视图/表面积——系统会用程序算，并画成图。
- 读数不确定就输出 {}，系统会拒绝并让你重读；绝不要编造格子或层数。
- 只输出 JSON，不要 Markdown 代码围栏。
""",
            ),
            origin="core",
            validator=validate_views3d_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="mermaid",
                display_name="Mermaid",
                description="Structured flows, sequences, states, classes, ERDs and timelines.",
                subjects=["general", "computer_science"],
                intents=["structure", "flow", "sequence"],
                native_renderer="mermaid",
                payload_format="text/vnd.mermaid",
                language_tag="mermaid",
                core=True,
                priority=20,
                prompt=_GENERAL
                + """

Return valid Mermaid DSL only. Pick the semantically correct diagram keyword.
Use stable ASCII node IDs, short labels, and avoid reserved words as IDs. Prefer
top-to-bottom layout for explanations and left-to-right for short processes.
""",
            ),
            origin="core",
            validator=_text_validator("mermaid"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="mindmap",
                display_name="Mind map",
                description="Hierarchical topics and relationships rendered by Mermaid.",
                subjects=["general"],
                intents=["structure", "outline", "explain"],
                native_renderer="mermaid",
                payload_format="text/vnd.mermaid",
                language_tag="mermaid",
                core=True,
                priority=25,
                prompt=_GENERAL
                + """

Return valid Mermaid mindmap DSL only. The first non-empty line must be
`mindmap`, followed by exactly one root node and at least one child branch.
Indent each hierarchy level consistently, keep labels short, and do not use
Markdown fences, arrows, or flowchart node syntax.
""",
            ),
            origin="core",
            validator=_text_validator("mindmap"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="chartjs",
                display_name="Chart.js",
                description="Standard quantitative charts rendered from strict JSON.",
                subjects=["statistics", "general"],
                intents=["compare", "trend", "distribution"],
                native_renderer="chartjs",
                payload_format="application/vnd.chartjs+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=30,
                prompt=_GENERAL
                + """

Return one strict JSON Chart.js configuration with type, data and options.
Never include functions, comments, undefined, single-quoted strings or trailing
commas. Choose a chart type that matches the comparison and label every series.
""",
            ),
            origin="core",
            validator=_json_visualization_validator("chartjs"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="geometry",
                display_name="Plane geometry",
                description=(
                    "Verified plane-geometry figure from exact coordinates: "
                    "segments, circles, angles, right-angle marks and auxiliary lines."
                ),
                subjects=["mathematics"],
                intents=["illustrate", "construct", "prove"],
                native_renderer="geometry",
                payload_format="application/vnd.linkey.geometry+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=25,
                prompt=_GENERAL
                + """

Return one strict JSON object with this shape:
{"kind":"geometry","title":"...","points":[{"id":"A","at":[0,0]},{"id":"B","at":[4,0]}],
 "segments":[{"from":"A","to":"B"}],
 "angles":[{"vertex":"B","from":"A","to":"C","right":true}],
 "ticks":[{"from":"A","to":"B","count":1}],
 "checks":[{"kind":"perpendicular","a":["A","B"],"b":["B","C"]}],
 "caption":"..."}

Use it for planar geometry figures: triangles, quadrilaterals, circles, angle
and parallel/perpendicular facts, auxiliary constructions, coordinate geometry.
Rules:
- Keep named vertices distinct. Use one scale for all lengths. Explicitly check
  each midpoint by averaging both coordinates, including auxiliary points.
- points[].at is [x, y] with the y axis pointing UP. Compute every coordinate
  from the problem's givens so stated right angles, midpoints, equal lengths
  and ratios are exact; keep coordinates reasonably small (roughly -20..20).
- When drawing or completing a rectangle, also provide "rectangles":[["A","B","E","C"]]
  with the actual four point IDs in perimeter order. Do not declare conjectures.
- Draw the figure's edges as `segments`; use style "dashed" for hidden or
  extended lines and "aux" for teacher auxiliary lines. Circles use `center`
  plus `through` (a point on the circle) instead of computing a radius.
  Lines use `through:[p1,p2]`, rays `from`+`through`, arcs `center`+`from`+`to`.
  Right angles are `angles:[{vertex,from,to,right:true}]`; equal-length marks
  are `ticks:[{from,to,count}]` with count 1..3.
- Whenever the problem gives a measurable fact, encode it in `checks`
  (kinds: length, ratio, angle, perpendicular, parallel, collinear, onCircle, midpoint).
  For a given midpoint include {"kind":"midpoint","point":"D","edge":["B","C"]} using the actual IDs.
  Every check is re-computed from the coordinates and a wrong one is rejected.
  Never invent a check that the problem does not imply.
- Labels stay symbolic (A, B, AB = 5, ?); do not put the computed final answer
  in a label. If exact coordinates cannot be derived from the givens, do not
  submit geometry — use another visualizer or an explanatory diagram.
""",
            ),
            origin="core",
            validator=validate_geometry_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="force",
                display_name="Force diagram",
                description=(
                    "Physics force diagram driven by semantic directions and real "
                    "magnitudes: gravity, normal force, friction, tension, decomposition."
                ),
                subjects=["physics"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="force",
                payload_format="application/vnd.linkey.force+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=26,
                prompt=_GENERAL
                + """

Return one strict JSON object with this shape:
{"kind":"force","title":"...",
 "surface":{"type":"incline","angle":30},
 "body":{"shape":"block","label":"m"},
 "forces":[
   {"id":"G","dir":"down","mag":10},
   {"id":"N","dir":"normal","mag":8.66,"origin":"contact"},
   {"id":"f","dir":"alongUp","mag":5}],
 "decompose":[{"of":"G","axes":"along-perp"}],
 "checks":[{"kind":"equilibrium"},
           {"kind":"angle","a":"N","b":"f","deg":90}],
 "caption":"..."}

Use it for mechanics force-analysis problems (including incline, horizontal
surface, pulley, lever, balance and orthogonal decomposition). Rules:
- Never write coordinates or rotated pixel angles. Give each force a semantic
  `dir`: down / up / left / right / normal / alongDown / alongUp / horizontal
  (normal/along directions follow the incline surface automatically); only use
  an absolute `deg` if the problem explicitly gives an angle from +x.
- `mag` is the real physical magnitude (N or a consistent relative unit); all
  forces in one figure must use the same unit so lengths are comparable. Use
  `origin:"contact"` for a surface reaction force (normal force, friction).
- `surface.type` is "incline" (requires `angle`), "horizontal", or "none"
  (suspended). `body.shape` is "block" or "ball".
- When the problem resolves a force along axes, add
  `decompose:[{"of":"G","axes":"along-perp"}]` (or "h-v").
- `checks` must contain {"kind":"equilibrium"} when the object is at rest or
  moving at constant velocity, plus angle/perpendicular/ratio checks that the
  problem implies. Every check is recomputed from `mag` and `dir`; a wrong one
  is rejected. If magnitudes cannot be determined, submit a qualitative
  diagram with the forces you know and no invented numeric checks.
- Labels are short symbols (G, N, f, F=3 N); never print the answer value in
  a label or caption unless the protocol asks for the conclusion sentence.
""",
            ),
            origin="core",
            validator=validate_force_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="plot",
                display_name="Function graph",
                description=(
                    "Deterministic function/relation graph from sampled [x,y] points: "
                    "axes, grid, multiple curves, labels and key features."
                ),
                subjects=["mathematics", "physics", "general"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="plot",
                payload_format="application/vnd.linkey.plot+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=24,
                prompt=_GENERAL
                + """

Return one strict JSON object with this shape:
{"kind":"plot","title":"...","xRange":[-5,5],"yRange":[-2,8],
 "xLabel":"x","yLabel":"y",
 "series":[{"label":"y=x²-2x-3","expression":"x^2-2x-3"}],
 "caption":"..."}

Use it for functions, equations' graphs, physical motion/relationship graphs
and any coordinate plot (function graphs, parabolas, lines, inverse
proportional graphs, graph-reading questions).
Rules:
- Prefer `expression` (a single-variable formula in x, using + - * / ^,
  parentheses and sin/cos/tan/sqrt/abs/ln/log/exp/pi/e). The backend samples
  the curve deterministically over xRange and splits undefined points and
  jumps automatically, so the drawn curve is exact. Do not hand-write
  `points` when you can state the expression; `points` is still accepted for
  data measured from a problem (numeric [x, y] pairs sorted by x).
- If a series gives both `expression` and `points`, the expression wins.
- Pick xRange to show the relevant domain and yRange to show key features;
  yRange is optional when auto-fitting is fine. Label axes with short units
  (x / t / s, y / v / F) when the problem uses symbols or units.
- Multiple series (e.g., two functions, before/after) are allowed; keep
  labels short. Mark known key coordinates in the caption, not in labels.
- Use chartjs instead for statistical charts (bar/pie/line of data); use
  geogebra only when interactive drag/construction is requested.
""",
            ),
            origin="core",
            validator=validate_plot_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="bar",
                display_name="Bar / tape diagram",
                description=(
                    "Tape diagram for multiples, sum/difference, fraction and travel "
                    "word problems: rows, segments and braces."
                ),
                subjects=["mathematics"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="bar",
                payload_format="application/vnd.linkey.bar+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=27,
                prompt=_GENERAL
                + """

Return one strict JSON object with this shape:
{"kind":"bar","title":"...","rows":[
  {"label":"小明","segments":[{"count":1}]},
  {"label":"小刚","segments":[{"count":3}],"total":"?"}],
 "braces":[{"from":0,"to":1,"label":"3 倍"}],
 "caption":"..."}

Use it for primary/junior word problems about multiples, sum/difference/ratio,
fractions and travel segments (和倍/差倍/和差/行程/分数应用题) where a tape
diagram makes the relationship visible.
Rules:
- Each row is one quantity; segments use `count` (number of equal units, for
  multiples/sum-difference) or `weight` (relative length, for travel legs).
  Mark the asked quantity with `unknown`: true (do not fill in its numeric
  answer); put short labels on segments or row totals (at most 10 chars).
- `braces` connect two rows with a relation label (e.g. "3 倍", "多 2 个");
  row indices are 0-based. For travel rows, add `ticks` with one station name
  per boundary (segments.length + 1 ticks).
- Keep numbers exactly as given; never invent a total that the problem does
  not give. If the arrangement is not a bar-model problem, use another type.
""",
            ),
            origin="core",
            validator=validate_bar_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="venn",
                display_name="Venn diagram",
                description=(
                    "Two- or three-circle Venn diagram for sets, classification and "
                    "overlap regions."
                ),
                subjects=["mathematics", "general"],
                intents=["illustrate", "compare", "classify"],
                native_renderer="venn",
                payload_format="application/vnd.linkey.venn+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=28,
                prompt=_GENERAL
                + """

Return one strict JSON object with this shape:
{"kind":"venn","title":"...","circles":["集合 A","集合 B"],
 "regions":{"a":"1, 3","b":"2","ab":"0"},"caption":"..."}

Rules:
- Use 2 or 3 circles; regions keys are a,b,ab for 2 circles, or
  a,b,c,ab,ac,bc,abc for 3 circles (omit empty regions or leave text blank).
- Put the elements/counts/short labels of each region in `regions`; do not
  write the final answer to a question unless the protocol asks for a caption
  conclusion. If a region value is not given and cannot be derived, leave it
  blank instead of guessing.
- Use it for set operations, overlapping categories, inclusion/exclusion and
  concept classification; use table/bar/plot for other comparisons.
""",
            ),
            origin="core",
            validator=validate_venn_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="table",
                display_name="Table / logic grid",
                description=(
                    "Structured truth table, logic matching grid or comparison matrix "
                    "with short cells and an optional highlighted column."
                ),
                subjects=["mathematics", "general"],
                intents=["compare", "classify", "solve", "explain"],
                native_renderer="table",
                payload_format="application/vnd.linkey.table+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=29,
                prompt=_GENERAL
                + """

Return one strict JSON object with this shape:
{"kind":"table","title":"...","headers":["p","q","p→q"],
 "rows":[["真","真","真"],["真","假","假"]],"highlightCol":2,"caption":"..."}

Rules:
- Use it for logic truth tables, proposition/sufficiency analysis, logic
  matching or seating/attribute grids (e.g. 甲乙丙 × 条件，用 ✓/✗/? 表示),
  multi-condition comparison, and structured classification where a Venn or
  chart does not fit.
- Every row must have exactly one cell per header; keep each cell short
  (≤ 30 chars). Use the actual values/symbols from the question; never invent
  a truth-table result you cannot derive.
- highlightCol optionally marks the column being discussed (0-based).
- Do not use this for continuous numeric plots (use plot/chartjs), sets
  overlap (use venn), or process steps (use mermaid).
- If the question is a multiple-choice question, do not turn it into a table
  unless a table/grid is genuinely what explains the reasoning; choose the
  visual object the options ask about (graph/geometry/circuit/...).
""",
            ),
            origin="core",
            validator=validate_table_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="circuit",
                display_name="Circuit diagram",
                description=(
                    "Symbolic circuit schematics with battery, resistor, lamp, switch "
                    "and meters on connected wires; series and parallel branches."
                ),
                subjects=["physics"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="circuit",
                payload_format="application/vnd.linkey.circuit+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=33,
                prompt=_GENERAL
                + """

Return one strict JSON object with this shape:
{"kind":"circuit","title":"...","parts":[
  {"kind":"battery","x":120,"y":320,"rot":0,"label":"6 V"},
  {"kind":"switch","x":300,"y":320,"rot":0,"closed":true,"label":"S"},
  {"kind":"resistor","x":470,"y":320,"rot":0,"label":"R₁=7 Ω"},
  {"kind":"lamp","x":620,"y":320,"rot":0,"label":"L"},
  {"kind":"wire","points":[[146,320],[274,320]]},
  {"kind":"wire","points":[[326,320],[444,320]]},
  {"kind":"wire","points":[[496,320],[594,320]]},
  {"kind":"wire","points":[[646,320],[700,320],[700,140],[94,140],[94,320]]}
],"caption":"..."}

Use only these part kinds — never draw a component with wire segments:
battery, resistor, lamp, switch (closed true/false), meter (meter "A" or "V"),
and wire (a polyline of [x, y] points). Coordinates are drawing units with y
pointing down; use a comfortable grid (roughly 0..720 wide, 0..400 tall), the
renderer scales the whole figure. rot is 0, 90, 180 or 270; 0 means the
component sits on a horizontal wire and 90 on a vertical wire. Each component
spans 52 units along its axis, so its two terminals are at x±26 (or y±26 when
rot is 90): start and end wire polylines on those terminals, and leave the gap
where the component is.

Rules:
- Draw the complete loop (including the return wire) so the circuit is closed;
  for parallel branches draw one wire polyline per branch.
- Place components so their symbols do not overlap and labels stay outside the
  wires. Labels are short givens such as "6 V", "R₁=7 Ω", "S", "A"; never put a
  computed current/voltage/answer in a label.
- Put an ammeter in series with the branch being measured; put a voltmeter in
  parallel with the component whose voltage is measured.
- Use this type only for circuit problems. Magnetic fields, forces and light
  paths belong to other types.
""",
            ),
            origin="core",
            validator=validate_circuit_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="optics",
                display_name="Light-path diagram",
                description=(
                    "Ray diagrams derived from physical givens: convex/concave lens "
                    "imaging, plane-mirror image, refraction with Snell's law."
                ),
                subjects=["physics"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="optics",
                payload_format="application/vnd.linkey.optics+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=34,
                prompt=_GENERAL
                + """

Return one strict JSON object. Give only the physical facts — never
coordinates, ray control points, image distance or magnification; the renderer
derives the image and the principal rays itself.

Lens imaging (convex or concave):
{"kind":"optics","scene":"lens","lens":"convex","focal":10,
 "objectDistance":30,"objectHeight":4,"title":"...","caption":"..."}
`focal` is the positive magnitude of the focal length; `lens` is "convex" or
"concave"; objectDistance and objectHeight are positive and use the same unit
as focal. Put the object on the left of the lens.

Mirror (plane default; concave/convex need a focal length):
{"kind":"optics","scene":"mirror","mirror":"plane","objectDistance":15,
 "objectHeight":4,"mirrorHeight":12,"title":"...","caption":"..."}
{"kind":"optics","scene":"mirror","mirror":"concave","focal":10,
 "objectDistance":30,"objectHeight":4,"title":"...","caption":"..."}
mirrorHeight is optional (the drawn mirror height); for a concave/convex mirror
the renderer derives the image from 1/f = 1/u + 1/v (real image in front when
u > f, virtual behind otherwise).

Refraction at a flat interface:
{"kind":"optics","scene":"refraction","n1":1.0,"n2":1.33,"incidence":45,
 "title":"...","caption":"..."}
incidence is the angle from the normal in degrees, 0 <= incidence < 90.

Eye / vision correction:
{"kind":"optics","scene":"eye","condition":"myopia","correction":true,
 "objectDistance":180,"title":"近视眼与矫正","caption":"..."}
condition is "normal", "myopia" or "hyperopia"; correction draws a spectacle lens.

Multiple flat layers (refraction through 2-4 media):
{"kind":"optics","scene":"layers","layers":[1.0,1.33,1.5],"incidence":45,
 "title":"...","caption":"..."}
layers are refractive indices from top to bottom; the renderer applies Snell at
each boundary and marks total internal reflection when it occurs.

Two-lens instrument:
{"kind":"optics","scene":"two-lens","mode":"telescope","focal1":30,"focal2":10,
 "separation":40,"title":"开普勒望远镜","caption":"..."}
mode is "telescope" or "microscope"; focal1 is the objective, focal2 the
eyepiece; separation/objectDistance are optional.

Use the problem's numbers exactly (u, f, h, n, incidence) and do not compute
v, the image size or the refraction angle in the payload — the renderer shows
them geometrically. Labels on the figure stay symbolic (F, F′, object, image,
i, r) so the visual does not print the answer. If the problem does not give
the numbers this type needs, do not submit this type.
""",
            ),
            origin="core",
            validator=validate_optics_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="tree",
                display_name="Probability tree",
                description=(
                    "Branching probability/counting tree: stages, branch events, "
                    "probabilities and leaf outcomes."
                ),
                subjects=["mathematics"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="tree",
                payload_format="application/vnd.linkey.tree+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=36,
                prompt=_GENERAL
                + """

Return one strict JSON object:
{"kind":"tree","title":"两次摸球","levels":["第一次","第二次"],
 "branches":[{"label":"红","probability":"3/5","children":[
   {"label":"红","probability":"2/4","outcome":"3/10"},
   {"label":"白","probability":"2/4","outcome":"3/10"}]},
  {"label":"白","probability":"2/5","children":[
   {"label":"红","probability":"3/4","outcome":"3/10"},
   {"label":"白","probability":"1/4","outcome":"1/10"}]}],
 "caption":"..."}

Rules:
- 1-4 top-level branches; each branch object has `label` (the event, ≤12 chars),
  optional `probability` (string like "3/5" or a number), optional `children`
  (same shape), and `outcome` only on leaves (the final probability/result).
- Depth ≤ 4, total nodes ≤ 40, at least two leaves.
- `levels` names each stage left-to-right (1-4 short strings).
- Copy the problem's fractions/counts; do not invent probabilities. If the
  problem asks for a probability, leave the final result in `outcome` only when
  it is given or directly obtained — otherwise omit `outcome` rather than guess.
- Do not put the answer in `title`; keep labels short enough to sit on an edge.
""",
            ),
            origin="core",
            validator=validate_tree_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="particle",
                display_name="Particle diagram",
                description=(
                    "Atoms, ions and molecules as element symbols with charge and "
                    "single/double/triple bonds."
                ),
                subjects=["chemistry"],
                intents=["illustrate", "explain", "compare"],
                native_renderer="particle",
                payload_format="application/vnd.linkey.particle+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=37,
                prompt=_GENERAL
                + """

Return one strict JSON object:
{"kind":"particle","title":"水分子","atoms":[
  {"element":"O","x":0,"y":0},
  {"element":"H","x":-52,"y":36},
  {"element":"H","x":52,"y":36}],
 "bonds":[{"from":0,"to":1},{"from":0,"to":2}],
 "caption":"..."}

Rules:
- atoms: element symbol in `element` (H, O, C, N, Na, Cl, e…), coordinates in
  arbitrary units (the renderer fits them), optional `charge` ("+", "−", "2+")
  and optional `label`.
- bonds: `from`/`to` are zero-based atom indices; `order` 1/2/3 for single,
  double and triple bonds; `dashed` for a weak/intermolecular bond.
- Use it for molecules, atoms, ions, ionic compounds and "chemical formula"
  structure questions. Do not use it for reaction equations (those need text
  and arrows, not a particle graph).
- Keep atom labels short; the element symbol is the label unless `label` says
  otherwise. Never put the final answer in the caption.
""",
            ),
            origin="core",
            validator=validate_particle_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="pedigree",
                display_name="Pedigree chart",
                description=(
                    "Genetic pedigree: generations, male/female, affected, carrier, "
                    "deceased, marriages and offspring."
                ),
                subjects=["biology"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="pedigree",
                payload_format="application/vnd.linkey.pedigree+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=38,
                prompt=_GENERAL
                + """

Return one strict JSON object:
{"kind":"pedigree","title":"某遗传病系谱","individuals":[
  {"id":"I1","sex":"male","generation":1,"order":0,"label":"Ⅰ-1"},
  {"id":"I2","sex":"female","generation":1,"order":1,"affected":true,"label":"Ⅰ-2"},
  {"id":"II1","sex":"male","generation":2,"order":0,"label":"Ⅱ-1"}],
 "unions":[{"parents":["I1","I2"],"children":["II1"]}],
 "caption":"..."}

Rules:
- individuals: unique `id`; `sex` "male"/"female"; `generation` starts at 1;
  `order` is left-to-right within a generation (0-based); set `affected`,
  `carrier` or `deceased` only when the chart says so.
- unions: `parents` two existing ids; `children` existing ids. A person may
  appear in one marriage; siblings go in `children`.
- Use generation 1..4, at most 48 individuals. Labels like "Ⅰ-1"/"Ⅱ-2" help.
- Never guess a genotype or the inheritance mode; draw only what the problem
  states. Do not put the conclusion in the title.
""",
            ),
            origin="core",
            validator=validate_pedigree_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="labeled",
                display_name="Labeled structure",
                description=(
                    "A body shape with anchored leader-line labels: cells, organs, "
                    "chemistry apparatus and other structural diagrams."
                ),
                subjects=["biology", "chemistry"],
                intents=["illustrate", "explain"],
                native_renderer="labeled",
                payload_format="application/vnd.linkey.labeled+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=39,
                prompt=_GENERAL
                + """

Return one strict JSON object:
{"kind":"labeled","title":"植物细胞","body":{"shape":"ellipse","x":150,"y":80,
 "w":420,"h":260,"label":"细胞"},"parts":[
 {"at":[290,180],"label":"细胞核","side":"left"},
 {"at":[470,220],"label":"液泡","side":"right"}],"caption":"..."}

Rules:
- body.shape is "ellipse", "rect" or "roundRect"; x/y/w/h are drawing units
  (roughly 0..720 x 0..400) and the renderer keeps the leader lines outside.
- parts: 1-24 anchors with a short label (≤20 chars); side is optional
  ("left"/"right") and defaults to the side the anchor is already on.
- Use it for cell/organ/apparatus/structural diagrams where the learner must
  name the parts. Do not use it for processes (use mermaid) or pedigrees.
- Labels are the terms the learner must recognize; never put the final answer
  or a conclusion in the caption.
""",
            ),
            origin="core",
            validator=validate_labeled_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="chem-eq",
                display_name="Chemical equation",
                description=(
                    "Balanced chemical equation with auto subscripts, charges, plus "
                    "signs and conditions over the arrow."
                ),
                subjects=["chemistry"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="chem-eq",
                payload_format="application/vnd.linkey.chemeq+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=40,
                prompt=_GENERAL
                + """

Return one strict JSON object:
{"kind":"chem-eq","title":"甲烷燃烧","left":["CH4","O2"],
 "right":["CO2","H2O"],"above":"点燃","caption":"..."}

Rules:
- left/right are arrays of formula strings; the renderer adds "+" and the arrow.
- Digits after an element or ")" become subscripts; use "^" for charges
  (e.g. "Fe^3+"), never write H2O as "H₂O" manually.
- above/below are short conditions ("点燃", "Δ", "催化剂"); omit when absent.
- Do not balance by inventing coefficients you cannot verify; copy the equation
  from the problem when it is given.
- Never put the answer in the caption.
""",
            ),
            origin="core",
            validator=validate_chemeq_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="number-line",
                display_name="Number line",
                description=(
                    "Number line with ticks, open/closed points and solution intervals."
                ),
                subjects=["mathematics"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="number-line",
                payload_format="application/vnd.linkey.numberline+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=41,
                prompt=_GENERAL
                + """

Return one strict JSON object:
{"kind":"number-line","title":"不等式 x > -2","min":-5,"max":5,"step":1,
 "points":[{"value":-2,"label":"-2","open":true}],
 "intervals":[{"from":-2,"to":5,"label":"x > -2","side":"above"}],
 "caption":"..."}

Rules:
- min < max; step is optional and positive.
- points: value inside [min, max]; open=true for an excluded endpoint.
- intervals: from/to inside [min, max]; side is "above" or "below".
- Use it for inequalities, opposites, absolute value and integer ranges.
- Never write the final answer in the title; it may appear on the interval
  if the problem already states it.
""",
            ),
            origin="core",
            validator=validate_numberline_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="fraction-bars", display_name="等长分数条",
                description="Compare two fractions of equal wholes with shared subdivisions.",
                subjects=["mathematics"], intents=["illustrate", "explain", "solve"],
                native_renderer="fraction-bars", payload_kind="json", language_tag="json",
                payload_format="application/vnd.linkey.fraction-bars+json", core=True, priority=43,
                prompt=_GENERAL + """
For equivalent fractions or comparison, return {"kind":"fraction-bars","values":[[1,2],[2,4]]}.
Keep BOTH original numerator/denominator pairs in the order shown. Never simplify them.
Use only for two fractions between zero and one, denominators up to 24, LCM up to 48.
The renderer computes the comparison and animates equal subdivisions. No answer in title.
""",
            ),
            origin="core",
            validator=validate_fraction_bars,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="column-arithmetic",
                display_name="Column arithmetic (竖式/数位表)",
                description=(
                    "Primary-school column arithmetic: aligned place-value layout with "
                    "carry/borrow marks for integer addition, subtraction and multiplication."
                ),
                subjects=["mathematics"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="column-arithmetic",
                payload_format="application/vnd.linkey.column-arithmetic+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=43,
                prompt=_GENERAL
                + """

Return one strict JSON object:
{"kind":"column-arithmetic","operator":"+","a":"56","b":"78","result":"134",
 "caption":"个位 6+8=14，写 4 进 1；十位 5+7+1=13，得 134。"}

Rules:
- Use it for primary-school column arithmetic (竖式): addition, subtraction and
  multiplication of non-negative integers. `operator` is "+", "-" or "×".
- a, b and result are digit strings without spaces or signs; the result must be
  the exact answer. Subtraction requires a >= b.
- Carry/borrow marks and multiplication partials are derived by the renderer;
  do not include them (omit those fields).
- Use short, grade-appropriate wording in caption (place values, carry/borrow),
  never algebra or variables or "equivalent transformation".
- Prefer this for carry/borrow addition/subtraction or vertical multiplication
  in primary grades; secondary-school algebra uses formula instead.
- Never put the final answer in the title.
""",
            ),
            origin="core",
            validator=validate_column_arithmetic_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="formula",
                display_name="Formula",
                description=(
                    "KaTeX typesetting for formulas, fractions, roots and derivations."
                ),
                subjects=["mathematics", "physics", "chemistry"],
                intents=["derive", "explain"],
                native_renderer="formula",
                payload_format="application/vnd.linkey.formula+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=42,
                prompt=_GENERAL
                + """

Return one strict JSON object in one of two shapes.

Single formula:
{"kind":"formula","title":"求根公式",
 "latex":"x=\\\\frac{-b\\\\pm\\\\sqrt{b^2-4ac}}{2a}","caption":"..."}

Multi-step derivation (preferred for 化简 / 求值 / 解方程 / 因式分解):
{"kind":"formula","title":"先化简，再求值","steps":[
  {"latex":"原式=3x+2x^2-1-x-3x^2","note":"去括号"},
  {"latex":"= -x^2+2x-1","note":"合并同类项"},
  {"latex":"= 0","note":"代入 x=1"}],"caption":"..."}

Rules:
- Provide either `latex` or `steps` (2-8 steps), never neither.
- `latex` is bare KaTeX source, no $ delimiters, at most 600 characters.
- Each step is one actual transformation in order; `note` is a short label for
  what changed (≤160 chars). Do not skip steps or put commentary only.
- Escape backslashes inside JSON (\\frac, \\sqrt).
- Do not put the final numeric answer in the title; the caption may state the
  conclusion only when this is an explanation rather than a practice prompt.
""",
            ),
            origin="core",
            validator=validate_formula_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="scene3d",
                display_name="3D geometry",
                description=(
                    "Interactive solid-geometry wireframes with verified coordinates: "
                    "drag to rotate, hidden edges dashed, the requested segment highlighted."
                ),
                subjects=["mathematics"],
                intents=["illustrate", "construct", "prove"],
                native_renderer="scene3d",
                payload_format="application/vnd.linkey.scene3d+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=35,
                prompt=_GENERAL
                + """

Return one strict JSON object with this shape:
{"kind":"scene3d","title":"...","points":[{"id":"A","at":[0,0,0],"label":"A"}],
 "edges":[{"from":"A","to":"B","style":"solid"}],
 "faces":[{"ids":["A","B","C","D"],"opacity":0.16}],
 "targets":[{"from":"A","to":"C'","label":"AC' = ?"}],
 "view":{"yaw":-32,"pitch":18,"zoom":1},
 "checks":[{"kind":"length","edge":["AB"],"equals":3}],
 "caption":"..."}

Use it for prisms, pyramids, cubes and other solid or spatial-vector figures.
Points carry world coordinates [x, y, z] with the z axis pointing up; compute
every coordinate from the problem's givens before writing it — the validator
re-derives each check (length / ratio / angle / dot) from the coordinates and
rejects the payload if any does not hold within 2% (angles 1 degree). Mark
hidden edges (the ones behind the solid in a standard textbook view) as
style:"dashed" and visible edges as "solid". List the solid's faces so the
figure reads as a body; put the segment the question asks about in targets.
Keep coordinates small (origin near the solid's center), label every point,
and never invent a check that is not implied by the problem. If the figure
cannot be placed in exact coordinates, do not submit this type.

Optional teaching scaffold (use it whenever the figure explains a procedure):
"question":"one short guiding question the learner should think about",
"steps":[{"claim":"what to look at in this step","view":{"yaw":-40,"pitch":12},
          "focus":["A","M"],"question":"what should the learner notice here?"}]
Give 2-5 steps; each step is one observation with a distinct camera angle
(change yaw or pitch by at least 12 degrees). A step may add one short
`question` the learner should answer before moving on. The question and the
claims must not contain the final numeric answer — they guide the eyes, not
hand over the result. Focus names, when given, must be existing point ids.

Optional live console (when the problem moves points along segments):
"params":[{"point":"P","label":"drag P along AB","from":[-1,0,0],"to":[1,0,0],
           "min":0,"max":1,"value":0.5,"unit":""}]
Give 1-3 independent sliders, each moving one existing point along its own
segment; the single-object "param" field is still accepted. Default positions
must satisfy every check. This lets the learner drag variables and watch the
whole figure respond; do not add a slider for a point the problem does not move.

Optional plane section and coordinate axes (use for section/coordinate problems):
"crossSection":{"plane":["A","B","C"],"label":"截面"}
Give three distinct non-collinear existing point ids; the renderer intersects
that plane with the wireframe edges and fills the section polygon.
"axes":{"origin":"A","length":3,"labels":["x","y","z"],"ticks":0}
Draws a labelled x/y/z frame from an existing point with the given length;
omit ticks or use 0 for plain arrows.
""",
            ),
            origin="core",
            validator=validate_scene3d_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="geo-map",
                display_name="地图 / 等高线 / 经纬网",
                description=(
                    "Deterministic geography diagram: elevation contour map or interactive "
                    "3D terrain block from a grid, orthographic graticule globe with lon/lat "
                    "markers, or China outline with places and routes."
                ),
                subjects=["geography"],
                intents=["illustrate", "explain", "locate"],
                native_renderer="geo-map",
                payload_format="application/vnd.linkey.geomap+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=23,
                license="MIT",
                source_url="https://threejs.org/",
                offline_ready=True,
                requires_network=False,
                license_note="Three.js is MIT; bundled China outline is simplified offline data.",
                data_source_policy="Elevations/coordinates must come from the problem or verified data; schematic terrain must be marked 示意.",
                prompt=_GENERAL
                + """

Return strict JSON with kind="geo-map" and one of four modes:
- contour: {"kind":"geo-map","mode":"contour","title":"...",
  "grid":{"elevations":[[...]],"interval":100,"unit":"m","xRange":[0,10],"yRange":[0,10]},
  "markers":[{"at":[0.2,0.4],"label":"甲"}],
  "section":{"from":[0.1,0.2],"to":[0.9,0.8],"label":"AB"},"caption":"..."}
  Use 3..25 rows and 3..25 columns of finite elevations; elevations are supplied
  by the problem/data. Do not invent precise real-world heights when not given.
- terrain: same grid/markers/section as contour plus optional
  "exaggeration":1.8,"show_contours":true. Use for 三维地形/立体地形/地形块:
  the renderer builds an interactive Three.js heightfield with contour lines,
  labels and an optional section line; drag to rotate, wheel to zoom.
  Never submit a flat/uniform grid. If the question names landforms (鞍部/山脊/
  山谷) without a numeric grid, synthesize a schematic heightfield with at least
  three distinct elevation levels consistent with the given contour interval
  and mark it as 示意 in the caption. When the question states summit/elevation
  numbers (for example 两座山顶约600米和700米), keep the synthesized grid's
  maximum and minimum consistent with them (max ≈ the stated highest summit,
  not far above it); only choose arbitrary levels when no heights are given.
- graticule: {"kind":"geo-map","mode":"graticule","center":[105,35],
  "markers":[{"lonlat":[116.4,39.9],"label":"北京"}],"show_graticule":true}
  Orthographic globe/grid with draggable view; use for 经纬网/经纬度定位.
- china: {"kind":"geo-map","mode":"china",
  "places":[{"lonlat":[116.4,39.9],"label":"北京"}],
  "routes":[{"points":[[116.4,39.9],[121.5,31.2]],"label":"路线"}]}
  Uses the bundled simplified China outline; never invent coastlines or borders.
Rules: labels short (≤24 chars), max 12 markers, coordinates valid lon/lat or
0..1 map fractions; the renderer owns projection, contour interpolation and
section readout. No answer values in labels unless explicitly asked.
""",
            ),
            origin="core",
            validator=validate_geomap_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="magnetism",
                display_name="磁场 / 电磁感应",
                description=(
                    "Deterministic magnetism diagram: straight-current field lines, "
                    "bar magnet, solenoid, moving rod EMF, changing-flux coil."
                ),
                subjects=["physics"],
                intents=["illustrate", "explain", "solve"],
                native_renderer="magnetism",
                payload_format="application/vnd.linkey.magnetism+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=24,
                license="LinKey custom",
                offline_ready=True,
                requires_network=False,
                data_source_policy="Physical givens and computed E/I/F values come from the deterministic model; directions follow right-hand/left-hand rules.",
                prompt=_GENERAL
                + """

Return strict JSON with kind="magnetism" and one of these scenes:
- straight_wire: {"kind":"magnetism","scene":"straight_wire","current":2,
  "wire_direction":"up","probes":[{"at":[0.8,0],"label":"P"}]}
  Renderer draws concentric field lines and right-hand-rule direction; probes
  show field direction/magnitude.
- bar_magnet: {"kind":"magnetism","scene":"bar_magnet","invert":false,
  "probes":[...]} — deterministic bar magnet with N/S poles and looping field lines.
- solenoid: {"kind":"magnetism","scene":"solenoid","current":2,"turns":12,
  "coil_direction":"ccw","probes":[...]} — current direction sets field polarity.
- moving_rod: {"kind":"magnetism","scene":"moving_rod","B":0.5,"length":0.4,
  "speed":1.2,"resistance":2,"field_direction":"into","velocity":"right",
  "checks":[{"kind":"emf","equals":0.24}]}
  Renderer computes EMF=B·L·v and current=EMF/R, draws rails, rod, field symbols
  and induced-current direction. checks are optional numeric checks.
- coil: {"kind":"magnetism","scene":"coil","B":1,"area":0.02,"turns":20,
  "rate":0.5,"resistance":2,"trend":"increase",
  "checks":[{"kind":"emf","equals":0.2}]}
  Renderer computes EMF=N·A·(dB/dt), current=EMF/R and Lenz-law direction.
Rules: give physical givens, not coordinates of field lines; magnitudes must
use consistent units; probes at most 4 with at= [x,y] in [-1.5,1.5]; do not
put the final answer in title/caption unless asked to conclude.
""",
            ),
            origin="core",
            validator=validate_magnetism_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="function-lab",
                display_name="函数图像参数实验室",
                description=(
                    "Interactive function-parameter lab: safe whitelisted expression, "
                    "parameter sliders, live curve redraw and hover readout."
                ),
                subjects=["mathematics", "physics"],
                intents=["explore", "graph", "explain"],
                native_renderer="function-lab",
                payload_format="application/vnd.linkey.functionlab+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=28,
                license="LinKey custom",
                offline_ready=True,
                requires_network=False,
                data_source_policy="Expression and parameters are evaluated by the whitelisted deterministic math engine; never emit arbitrary code.",
                prompt=_GENERAL
                + """

Return strict JSON with kind="function-lab":
{"kind":"function-lab","title":"参数对正弦图像的影响",
 "expression":"a*sin(b*x + c)","xRange":[-6.28,6.28],
 "xLabel":"x","yLabel":"y",
 "parameters":[
  {"name":"a","symbol":"A","value":1,"min":-3,"max":3,"step":0.1,"description":"振幅"},
  {"name":"b","symbol":"ω","value":1,"min":0.2,"max":4,"step":0.1,"description":"角频率"},
  {"name":"c","symbol":"φ","value":0,"min":-3.14,"max":3.14,"step":0.1,"description":"初相"}]}
Rules: expression is a single-variable safe math expression in x; use explicit *
for multiplication (e.g. 2*x, a*sin(b*x)); allowed operators + - * / ^ and
functions sin cos tan sqrt abs ln log log10 exp, constants pi e; parameters are
1-letter names (not x/e), at most 4, with numeric value/min/max/step and
min<=value<=max. Use for 函数图像/三角函数/参数变化探究 where the learner should
drag sliders and observe the curve. Do not put arbitrary JavaScript or prose in
the expression. Optional yRange [min,max] fixes the vertical axis.
""",
            ),
            origin="core",
            validator=validate_function_lab_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="timeline",
                display_name="历史时间轴 / 年代尺",
                description=(
                    "Deterministic historical timeline with sorted events, optional era "
                    "bands and clickable event details; supports BCE years and date ranges."
                ),
                subjects=["history", "politics", "chinese", "geography"],
                intents=["illustrate", "explain", "sequence"],
                native_renderer="timeline",
                payload_format="application/vnd.linkey.timeline+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=25,
                license="LinKey custom",
                offline_ready=True,
                requires_network=False,
                data_source_policy=(
                    "Only supply dates and events grounded in the question or verified "
                    "textbook sources; do not invent chronology."
                ),
                prompt=_GENERAL
                + """

Return strict JSON with kind="timeline":
{"kind":"timeline","title":"中国古代朝代更替","events":[
  {"id":"qin","label":"秦朝","start_year":-221,"end_year":-207,
   "description":"统一六国","category":"朝代","importance":3},
  {"id":"han","label":"西汉","start_year":-202,"end_year":8,
   "description":"休养生息","category":"朝代","importance":3}],
 "eras":[{"label":"秦汉","start_year":-221,"end_year":220}],
 "caption":"..."}
Rules: use integer years; negative means BCE (公元前); 1..24 events sorted by the
renderer; optional end_year for ranges; labels <= 80 chars; descriptions concise;
never invent dates that are not in the question/verified data. Use for 时间轴/
年代尺/朝代更替/大事年表/历史沿革; not for generic flowcharts.
""",
            ),
            origin="core",
            validator=validate_timeline_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="molecule",
                display_name="分子 / 大分子 3D 结构",
                description=(
                    "Deterministic 3D molecular viewer powered by 3Dmol.js: ball-and-stick "
                    "models from atoms/bonds or raw SDF/PDB/XYZ/MOL2 teaching data."
                ),
                subjects=["chemistry", "biology"],
                intents=["illustrate", "explain", "inspect"],
                native_renderer="molecule",
                payload_format="application/vnd.linkey.molecule+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=26,
                license="BSD-3-Clause",
                source_url="https://3dmol.csb.pitt.edu/",
                offline_ready=True,
                requires_network=False,
                license_note="3Dmol.js is BSD-3-Clause; verify supplied structure data.",
                data_source_policy=(
                    "Use verified molecular geometry/formulas; never invent bond orders, "
                    "bond angles or protein structures."
                ),
                prompt=_GENERAL
                + """

Return strict JSON with kind="molecule" in one of two forms:
1) atoms+bonds: {"kind":"molecule","title":"甲烷球棍模型","name":"甲烷",
  "formula":"CH4","style":"ball_stick","atoms":[
   {"element":"C","x":0,"y":0,"z":0},
   {"element":"H","x":1.09,"y":0,"z":0}],
  "bonds":[{"a":0,"b":1,"order":1}]}
  style is ball_stick|stick|spacefill|line; 2..80 atoms; coordinates in angstrom;
  bonds reference zero-based atom indexes and order 1..3.
2) raw structure: {"kind":"molecule","format":"sdf","data":"...","style":"ball_stick"}
  format is sdf|mol|pdb|xyz|mol2; only copy verified structure data.
Use for 分子空间结构/球棍模型/化学键/键角/蛋白质结构/DNA双螺旋. For simple
reaction equations or electron transfer use chem-eq/particle instead. Keep title and
caption short; do not put answer text inside the molecule.
""",
            ),
            origin="core",
            validator=validate_molecule_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="mechanics",
                display_name="抛体运动 / 运动学实验",
                description=(
                    "Deterministic projectile motion lab: initial speed/angle/height/gravity "
                    "sliders, animated trajectory, velocity components and computed range."
                ),
                subjects=["physics"],
                intents=["illustrate", "simulate", "solve"],
                native_renderer="mechanics",
                payload_format="application/vnd.linkey.mechanics+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=27,
                license="LinKey custom",
                offline_ready=True,
                requires_network=False,
                data_source_policy=(
                    "All computed values come from the deterministic projectile model; "
                    "use consistent SI units."
                ),
                prompt=_GENERAL
                + """

Return strict JSON with kind="mechanics" and scene="projectile":
{"kind":"mechanics","scene":"projectile","title":"平抛运动实验室",
 "v0":20,"angle":45,"height":0,"gravity":9.8,
 "checks":[{"kind":"range","equals":40.8}]}
Fields: v0 in m/s (0..300), angle in degrees (0..90), height in m (0..1000),
gravity in m/s² (0.1..50). The renderer computes vx=v0·cosθ, vy=v0·sinθ,
flight time, range, max height and impact speed; optional checks may assert
range|max_height|time_of_flight|impact_speed. Use for 平抛/斜抛/抛体/自由落体
trajectory questions. For force diagrams use force; for magnetic/circuit use
magnetism/circuit; do not invent extra forces not stated in the problem.
""",
            ),
            origin="core",
            validator=validate_mechanics_payload,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="html",
                display_name="Interactive HTML",
                description="Self-contained interactive lessons, steppers and simulations.",
                subjects=["general"],
                intents=["interact", "simulate", "practice"],
                native_renderer="html",
                payload_format="text/html",
                language_tag="html",
                core=True,
                priority=40,
                prompt=_GENERAL
                + """

Return a complete single-file HTML document. Put CSS and JavaScript inline.
It runs in a null-origin sandbox. Use responsive sizing and semantic controls;
do not navigate the parent. You may call sendPrompt(text) for a meaningful
learner follow-up. Include an explanatory state, reset control and accessible
labels for interactive elements.
""",
            ),
            origin="core",
            validator=_text_validator("html"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="manim_video",
                display_name="Manim animation",
                description="Server-rendered mathematical animation.",
                subjects=["mathematics"],
                intents=["animate", "derive"],
                render_target="artifact",
                native_renderer="math_animator",
                payload_format="video/mp4",
                language_tag="python",
                agentic=False,
                core=True,
                # 数学公式渲染需要 LaTeX：随包 TinyTeX 存在时自动启用、
                # 缺失时自动隐藏；运维也可用 DEEPTUTOR_ENABLE_LATEX_VISUALIZERS
                # 显式强制开/关（见 policy.latex_visualizers_enabled）。
                default_installed=latex_visualizers_enabled(),
                priority=200,
                prompt="Rendered by the dedicated Manim artifact pipeline.",
            ),
            origin="core",
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="manim_image",
                display_name="Manim storyboard",
                description="Server-rendered mathematical storyboard image.",
                subjects=["mathematics"],
                intents=["storyboard", "derive"],
                render_target="artifact",
                native_renderer="math_animator",
                payload_format="image/png",
                language_tag="python",
                agentic=False,
                core=True,
                default_installed=latex_visualizers_enabled(),
                priority=210,
                prompt="Rendered by the dedicated Manim artifact pipeline.",
            ),
            origin="core",
        ),
    )


def bundled_visualizers() -> tuple[VisualizerPlugin, ...]:
    return (
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="geogebra",
                display_name="GeoGebra",
                description=(
                    "Interactive geometry, functions, calculus, vectors and coordinate models."
                ),
                subjects=["mathematics", "physics"],
                intents=["construct", "explore", "prove", "graph"],
                native_renderer="geogebra",
                payload_format="application/vnd.geogebra.commands+json",
                payload_kind="json",
                language_tag="json",
                core=False,
                default_installed=True,
                priority=5,
                license="GeoGebra terms",
                source_url="https://www.geogebra.org/",
                offline_ready=False,
                requires_network=True,
                license_note="Loads deployggb.js from geogebra.org; commercial/API terms require review.",
                data_source_policy="Do not embed GeoGebra material without checking its license and source.",
                prompt=_GENERAL
                + """

Return strict JSON with this shape:
{"app_name":"geometry","commands":["A=(0,0)","..."],
 "view":{"x_min":-6,"x_max":6,"y_min":-4,"y_max":4}}

Use app_name geometry for constructions, graphing for functions, and 3d only
when three-dimensional manipulation is essential. Each command is one English
GeoGebra command with explicit labels. Emit commands in dependency order:
define every point/object before any command that uses it, and put
SetColor/SetLineThickness/SetPointSize/SetFilling after all construction
commands. Build dependent objects from independent
draggable points so the construction remains mathematically meaningful when
manipulated. Include the requested givens, constraints, key derived objects,
measurements and concise captions. SetColor uses integer RGB components such as
SetColor[A,31,119,180], never CSS or hex colors. Use SetLineThickness,
SetLineStyle and SetPointSize sparingly. The embedded applet supports only core
construction commands unless handled as style commands — never emit applet/UI
scripting commands such as SetLabelVisible, SetLabelMode, SetVisible,
SetConditionToShowObject, SetLayer, ZoomIn, ZoomOut or Pan; they raise
"Unknown command" dialogs on the canvas. Choose view bounds that contain the
whole construction with margin. Never fake a diagram with unrelated fixed
coordinates when a dependent construction is possible.
Use Text only with Text[<object>, <point>],
Text[<object>, <point>, <boolean>], or
Text[<object>, <point>, <boolean>, <boolean>]. A point must be one argument;
for computed coordinates write Text["$x^2$", ((a+b)/2, a+b+0.8), false, true],
never Text["$x^2$", (a+b)/2, a+b+0.8]. The fourth boolean is the LaTeX toggle:
formula captions MUST use the four-argument form with the last two booleans
explicitly false, true (for example Text["$x^2$", (1, 2), false, true]).
A two-argument Text["$...$", (x, y)] prints dollar signs and backslashes raw.

Formula and layout rules (mandatory):
- Every formula or equation inside a Text string must be LaTeX wrapped in
  balanced $...$ delimiters, using \\sqrt{}, \\frac{}{} and subscripts such as
  $t_{甲}=\\sqrt{2h_{甲}/g}$. Emit it with the four-argument Text form ending in
  ", false, true" so GeoGebra renders it as math. Never write raw sqrt(...), ^,
  / or equations like t甲=sqrt(2h甲/g) inside a Text string; raw formulas render
  as broken text and will be rejected by validation. In JSON, escape
  backslashes (\\\\sqrt). Chinese text outside $...$ is allowed in a LaTeX
  caption (e.g. Text["结论：$v_{甲}<v_{乙}$", (x, y), false, true]).
- Use at most 2-5 concise caption lines. Reserve a clear caption band strictly
  above the highest geometry point: every caption's anchor y must be at least
  0.8 coordinate units above the highest point of any curve/segment/point, and
  set y_max at least 0.6 units above the topmost caption (expand y_max/x_min as
  needed). Keep at least 0.6 coordinate units between caption lines because
  rendered LaTeX is taller than plain text; never place captions over or beside
  curves, points, arrows, h/v dimension labels, or each other. Long formula
  lines belong in the top caption band, not next to the starting point; wrap
  long derivations into separate lines and keep every Text anchor inside the
  view bounds with margin.
- GeoGebra already draws a point's own label (A, B, P). Never emit a Text
  command whose whole content is only a point name such as "甲", "乙", "A", "B"
  or "P"; it duplicates GeoGebra's own label. Refer to points in captions, and
  put dimension labels (h, v, x) just outside the geometry with a clear offset;
  avoid stacking labels near the same point.
- Set "show_axes": false and "show_grid": false for pure geometry/physics
  figures unless axes are needed.
""",
            ),
            origin="bundled",
            validator=_geogebra_validator,
        ),
    )


__all__ = ["bundled_visualizers", "core_visualizers"]
