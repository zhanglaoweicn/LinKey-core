"""Circuit visualizer payload validation (animation line, 2026-11-24).

The animation canvas used to fall back to free-hand SVG for every physics
circuit, which is exactly the failure mode the diagram-spec discipline exists
to prevent: a confidently wrong wire. This validator gates a symbolic spec —
the model only declares *which* components exist and where their terminals
are; the renderer owns every stroke.

Kept deliberately in lock-step with the video-lesson kit's ``<Circuit>``
component (battery / resistor / lamp / switch / meter / wire, rot multiples of
90, 0° = component lying on a horizontal wire).
"""

from __future__ import annotations

import json
import math
from typing import Any

MAX_PARTS = 120
MAX_WIRE_POINTS = 80
MAX_POINTS_TOTAL = 400
MAX_STR = 200
MAX_COORD = 20_000
MAX_CHECKS = 16
CHECK_KINDS = {"current", "branch_current", "voltage", "total_resistance"}

#: 与渲染器一致：元件沿轴长 52，两端子在中点 ±26。
HALF = 26.0
CONNECT_EPS = 2.0

COMPONENT_KINDS = {"battery", "resistor", "lamp", "switch", "meter"}
ALL_KINDS = COMPONENT_KINDS | {"wire"}


def _terminals(part: dict[str, Any]) -> tuple[tuple[float, float], tuple[float, float]]:
    x, y = float(part["x"]), float(part["y"])
    rot = int(part.get("rot") or 0) % 360
    if rot in (90, 270):
        return (x, y - HALF), (x, y + HALF)
    return (x - HALF, y), (x + HALF, y)


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _on_segment(point: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Point within CONNECT_EPS of segment a-b (projection clamped to the ends)."""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 == 0:
        return _dist(point, a) <= CONNECT_EPS
    t = ((point[0] - ax) * dx + (point[1] - ay) * dy) / length2
    t = max(0.0, min(1.0, t))
    return _dist(point, (ax + dx * t, ay + dy * t)) <= CONNECT_EPS


def _check_connectivity(parts: list[dict[str, Any]]) -> str:
    """Every component terminal and every wire endpoint must actually land on
    something. This is the "a wire that goes nowhere" failure the renderer
    cannot see: a floating terminal still looks like a circuit.

    Accepted contact points:
      - a component terminal (center ±26 along its axis);
      - another wire's endpoint;
      - any point on another wire's segment (T-junction).
    """
    components = [part for part in parts if part["kind"] != "wire"]
    wires = [part["points"] for part in parts if part["kind"] == "wire"]
    wire_segments = [
        [(wire[i], wire[i + 1]) for i in range(len(wire) - 1)] for wire in wires
    ]

    for index, part in enumerate(components):
        for terminal in _terminals(part):
            touched = any(_dist(terminal, point) <= CONNECT_EPS for wire in wires for point in wire)
            if not touched:
                touched = any(_on_segment(terminal, a, b) for segments in wire_segments for a, b in segments)
            if not touched:
                return (
                    f"component {index} ({part['kind']}) has a terminal at "
                    f"({terminal[0]:g}, {terminal[1]:g}) that no wire reaches; wires must "
                    "end on the terminals (center ±26 along the component axis)"
                )

    for wire_index, wire in enumerate(wires):
        for endpoint in (wire[0], wire[-1]):
            touched = any(
                _dist(endpoint, terminal) <= CONNECT_EPS
                for part in components
                for terminal in _terminals(part)
            )
            if touched:
                continue
            for other_index, other in enumerate(wires):
                if other_index == wire_index:
                    continue
                if any(_dist(endpoint, point) <= CONNECT_EPS for point in other):
                    touched = True
                    break
                if any(_on_segment(endpoint, a, b) for a, b in wire_segments[other_index]):
                    touched = True
                    break
            if not touched:
                return (
                    f"wire {wire_index} has an endpoint at ({endpoint[0]:g}, {endpoint[1]:g}) "
                    "that touches neither a component terminal nor another wire; remove the "
                    "dangling segment or connect it into the loop"
                )
    return ""


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class _DSU:
    """Small union-find over string node keys."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, key: str) -> str:
        self.parent.setdefault(key, key)
        root = key
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[key] != key:
            self.parent[key], key = root, self.parent[key]
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra

    def copy(self) -> "_DSU":
        clone = _DSU()
        clone.parent = dict(self.parent)
        return clone


def _semantic_issue(parts: list[dict[str, Any]]) -> str:
    """Electrical sanity on top of connectivity: battery short, meter short,
    ammeter in parallel, voltmeter in series.

    This is a graph check, not a circuit simulator. Components become edges
    between their two terminals; wires become connected point sets. Removing a
    meter and asking whether its terminals are still connected distinguishes
    series (no path) from parallel (path through the rest of the circuit).
    """
    components = [part for part in parts if part["kind"] != "wire"]
    wires = [part["points"] for part in parts if part["kind"] == "wire"]

    def term(component: int, side: int) -> str:
        return f"T{component}:{side}"

    def wire_node(wire: int, index: int) -> str:
        return f"W{wire}:{index}"

    dsu = _DSU()
    # Wire polylines are connected along their own points.
    for wi, wire in enumerate(wires):
        for index in range(len(wire) - 1):
            dsu.union(wire_node(wi, index), wire_node(wi, index + 1))

    # T-junctions: any wire point lying on another wire's segment connects.
    for wi, wire in enumerate(wires):
        for index, point in enumerate(wire):
            for other_index, other in enumerate(wires):
                if other_index == wi:
                    continue
                for segment in range(len(other) - 1):
                    if _on_segment(point, other[segment], other[segment + 1]):
                        dsu.union(wire_node(wi, index), wire_node(other_index, segment))
                        dsu.union(wire_node(wi, index), wire_node(other_index, segment + 1))

    # Component terminals join the wire graph at their contact point.
    for ci, part in enumerate(components):
        for side, terminal in enumerate(_terminals(part)):
            key = term(ci, side)
            for wi, wire in enumerate(wires):
                for index, point in enumerate(wire):
                    if _dist(terminal, point) <= CONNECT_EPS:
                        dsu.union(key, wire_node(wi, index))
                for segment in range(len(wire) - 1):
                    if _on_segment(terminal, wire[segment], wire[segment + 1]):
                        dsu.union(key, wire_node(wi, segment))
                        dsu.union(key, wire_node(wi, segment + 1))

    # A battery whose terminals are already wire-connected is a short.
    for ci, part in enumerate(components):
        if part["kind"] == "battery" and dsu.find(term(ci, 0)) == dsu.find(term(ci, 1)):
            return (
                f"battery {ci} is short-circuited: a wire path connects its two terminals "
                "without any other component; remove the bypass wire"
            )

    meters = [(ci, part) for ci, part in enumerate(components) if part["kind"] == "meter"]
    for ci, part in meters:
        if dsu.find(term(ci, 0)) == dsu.find(term(ci, 1)):
            return (
                f"meter {part.get('meter')} at component {ci} is short-circuited by a wire "
                "across its two terminals; remove that wire"
            )

    # Meter placement: ask separately whether an alternate path exists through
    # passive components (parallel) or only through the battery (directly across
    # the source). A series meter has neither.
    def graph_with(kinds: set[str], skip: int) -> _DSU:
        graph = dsu.copy()
        for other_ci, other in enumerate(components):
            if other_ci != skip and other["kind"] in kinds:
                graph.union(term(other_ci, 0), term(other_ci, 1))
        return graph

    passive_kinds = COMPONENT_KINDS - {"battery"}
    for ci, part in meters:
        passive = graph_with(passive_kinds, ci)
        battery_only = graph_with({"battery"}, ci)
        passive_path = passive.find(term(ci, 0)) == passive.find(term(ci, 1))
        battery_path = battery_only.find(term(ci, 0)) == battery_only.find(term(ci, 1))
        kind = str(part.get("meter") or "").upper()
        if kind == "A":
            if passive_path:
                return (
                    f"ammeter at component {ci} is in parallel with a passive branch; an "
                    "ammeter must be in series with the branch it measures (open the loop "
                    "and insert it)"
                )
            if battery_path:
                return (
                    f"ammeter at component {ci} is connected directly across the battery; "
                    "that is a short circuit — put it in series in the loop instead"
                )
        if kind == "V" and not passive_path and not battery_path:
            return (
                f"voltmeter at component {ci} is connected in series; a voltmeter must be "
                "in parallel with the component (or the battery) whose voltage it measures"
            )
    return ""


def _connected_nodes(parts: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], _DSU]:
    """Wire/terminal connectivity shared by the semantic checks and solver."""
    components = [part for part in parts if part["kind"] != "wire"]
    wires = [part["points"] for part in parts if part["kind"] == "wire"]

    def term(component: int, side: int) -> str:
        return f"T{component}:{side}"

    def wire_node(wire: int, index: int) -> str:
        return f"W{wire}:{index}"

    dsu = _DSU()
    for wi, wire in enumerate(wires):
        for index in range(len(wire) - 1):
            dsu.union(wire_node(wi, index), wire_node(wi, index + 1))
    for wi, wire in enumerate(wires):
        for index, point in enumerate(wire):
            for other_index, other in enumerate(wires):
                if other_index == wi:
                    continue
                for segment in range(len(other) - 1):
                    if _on_segment(point, other[segment], other[segment + 1]):
                        dsu.union(wire_node(wi, index), wire_node(other_index, segment))
                        dsu.union(wire_node(wi, index), wire_node(other_index, segment + 1))
    for ci, part in enumerate(components):
        for side, terminal in enumerate(_terminals(part)):
            key = term(ci, side)
            for wi, wire in enumerate(wires):
                for index, point in enumerate(wire):
                    if _dist(terminal, point) <= CONNECT_EPS:
                        dsu.union(key, wire_node(wi, index))
                for segment in range(len(wire) - 1):
                    if _on_segment(terminal, wire[segment], wire[segment + 1]):
                        dsu.union(key, wire_node(wi, segment))
                        dsu.union(key, wire_node(wi, segment + 1))
    return components, dsu


def _solve_linear(matrix: list[list[float]], rhs: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting for the small MNA system."""
    n = len(rhs)
    if n == 0:
        return []
    a = [row[:] for row in matrix]
    b = rhs[:]
    for col in range(n):
        pivot = max(range(col, n), key=lambda row: abs(a[row][col]))
        if abs(a[pivot][col]) < 1e-12:
            return None
        if pivot != col:
            a[col], a[pivot] = a[pivot], a[col]
            b[col], b[pivot] = b[pivot], b[col]
        diagonal = a[col][col]
        for row in range(col + 1, n):
            factor = a[row][col] / diagonal
            if abs(factor) < 1e-18:
                continue
            a[row][col] = 0.0
            for k in range(col + 1, n):
                a[row][k] -= factor * a[col][k]
            b[row] -= factor * b[col]
    out = [0.0] * n
    for row in range(n - 1, -1, -1):
        total = b[row] - sum(a[row][k] * out[k] for k in range(row + 1, n))
        if abs(a[row][row]) < 1e-12:
            return None
        out[row] = total / a[row][row]
    return out


class _CircuitSolveError(ValueError):
    pass


def _component_name(components: list[dict[str, Any]], index: int) -> str:
    part = components[index]
    label = str(part.get("id") or part.get("label") or "").strip()
    return f"{part['kind']} {index}" + (f" ({label})" if label else "")


def _solve_circuit(components: list[dict[str, Any]], dsu: _DSU) -> dict[str, Any]:
    """Solve a DC circuit with MNA and return node/edge readings."""
    node_of: list[tuple[str, str]] = []
    for ci in range(len(components)):
        node_of.append((dsu.find(f"T{ci}:0"), dsu.find(f"T{ci}:1")))

    # active edges: resistor/lamp/vsource (battery, closed switch, ammeter)
    edges: list[dict[str, Any]] = []
    for ci, part in enumerate(components):
        kind = part["kind"]
        a, b = node_of[ci]
        if kind == "battery":
            voltage = part.get("voltage")
            if not _finite(voltage) or float(voltage) <= 0:
                raise _CircuitSolveError(
                    f"{_component_name(components, ci)} needs a positive voltage to check circuit values"
                )
            edges.append({"ci": ci, "kind": "vsource", "a": a, "b": b, "value": float(voltage)})
        elif kind in ("resistor", "lamp"):
            resistance = part.get("resistance")
            if not _finite(resistance) or float(resistance) <= 0:
                raise _CircuitSolveError(
                    f"{_component_name(components, ci)} needs a positive resistance to check circuit values"
                )
            edges.append({"ci": ci, "kind": "resistor", "a": a, "b": b, "value": float(resistance)})
        elif kind == "switch":
            if part.get("closed", True):
                edges.append({"ci": ci, "kind": "vsource", "a": a, "b": b, "value": 0.0})
        elif kind == "meter":
            if part.get("meter") == "A":
                edges.append({"ci": ci, "kind": "vsource", "a": a, "b": b, "value": 0.0})

    # Connected components over the active electrical graph.
    graph = _DSU()
    for edge in edges:
        graph.union(edge["a"], edge["b"])
    groups: dict[str, list[str]] = {}
    for edge in edges:
        for node in (edge["a"], edge["b"]):
            groups.setdefault(graph.find(node), [])
            if node not in groups[graph.find(node)]:
                groups[graph.find(node)].append(node)

    node_vars: dict[str, int] = {}
    source_roots: set[str] = set()
    for edge in edges:
        if edge["kind"] == "vsource":
            source_roots.add(graph.find(edge["a"]))

    variable_nodes: list[str] = []
    for root, nodes in groups.items():
        if root not in source_roots:
            continue  # passive island disconnected from any source: zero current
        ordered = sorted(nodes)
        for node in ordered[1:]:  # first node is this group's ground
            node_vars[node] = len(variable_nodes)
            variable_nodes.append(node)

    vsource_edges = [edge for edge in edges if edge["kind"] == "vsource"]
    variable_count = len(variable_nodes)
    size = variable_count + len(vsource_edges)
    matrix = [[0.0] * size for _ in range(size)]
    rhs = [0.0] * size

    for edge in edges:
        if edge["kind"] != "resistor":
            continue
        a, b, r = edge["a"], edge["b"], edge["value"]
        if a == b:
            continue
        g = 1.0 / r
        ia, ib = node_vars.get(a), node_vars.get(b)
        if ia is not None:
            matrix[ia][ia] += g
        if ib is not None:
            matrix[ib][ib] += g
        if ia is not None and ib is not None:
            matrix[ia][ib] -= g
            matrix[ib][ia] -= g

    edge_current_var: dict[int, int] = {}
    for index, edge in enumerate(vsource_edges):
        col = variable_count + index
        a, b = edge["a"], edge["b"]
        ia, ib = node_vars.get(a), node_vars.get(b)
        if ia is not None:
            matrix[ia][col] += 1.0
            matrix[col][ia] += 1.0
        if ib is not None:
            matrix[ib][col] -= 1.0
            matrix[col][ib] -= 1.0
        rhs[col] = edge["value"]
        edge_current_var[edge["ci"]] = col

    solution = _solve_linear(matrix, rhs)
    if solution is None:
        raise _CircuitSolveError(
            "circuit equations are singular (check for conflicting ideal sources or a missing load)"
        )
    voltages = {node: 0.0 for group_nodes in groups.values() for node in group_nodes}
    for node, var in node_vars.items():
        voltages[node] = solution[var]

    currents: dict[int, float] = {}
    for edge in edges:
        ci = edge["ci"]
        if edge["kind"] == "resistor":
            a, b = edge["a"], edge["b"]
            currents[ci] = (voltages.get(a, 0.0) - voltages.get(b, 0.0)) / edge["value"]
        else:
            currents[ci] = solution[edge_current_var[ci]]
    # Open switches and voltmeters carry zero current.
    for ci, part in enumerate(components):
        if ci not in currents and part["kind"] in ("switch", "meter", "resistor", "lamp", "battery"):
            currents[ci] = 0.0
    return {
        "node_of": node_of,
        "voltages": voltages,
        "currents": currents,
        "batteries": [ci for ci, part in enumerate(components) if part["kind"] == "battery"],
    }


def _resolve_target(components: list[dict[str, Any]], target: str) -> int:
    needle = target.strip()
    by_id = [
        ci for ci, part in enumerate(components)
        if str(part.get("id") or "").strip() == needle
    ]
    if len(by_id) == 1:
        return by_id[0]
    if len(by_id) > 1:
        raise _CircuitSolveError(f"target {target!r} matches multiple component ids")
    by_label = [
        ci for ci, part in enumerate(components)
        if str(part.get("label") or "").strip() == needle
    ]
    if len(by_label) == 1:
        return by_label[0]
    if len(by_label) > 1:
        raise _CircuitSolveError(f"target {target!r} matches multiple component labels; use an id")
    raise _CircuitSolveError(f"target {target!r} matches no component id or label")


def _verify_circuit_checks(parts: list[dict[str, Any]], checks: list[dict[str, Any]]) -> str:
    if not checks:
        return ""
    components, dsu = _connected_nodes(parts)
    try:
        solved = _solve_circuit(components, dsu)
    except _CircuitSolveError as error:
        return str(error)
    node_of = solved["node_of"]
    voltages = solved["voltages"]
    currents = solved["currents"]
    batteries = solved["batteries"]

    def voltage_across(ci: int) -> float:
        a, b = node_of[ci]
        if a not in voltages and b not in voltages:
            return 0.0
        return abs(voltages.get(a, 0.0) - voltages.get(b, 0.0))

    for index, check in enumerate(checks):
        kind = check["kind"]
        expected = float(check["value"])
        tol = float(check.get("tol") or 0.02)
        if kind == "current":
            if len(batteries) != 1:
                return "checks[%d] (current) needs exactly one battery in the circuit" % index
            actual = abs(currents.get(batteries[0], 0.0))
        elif kind == "total_resistance":
            if len(batteries) != 1:
                return "checks[%d] (total_resistance) needs exactly one battery in the circuit" % index
            supply = abs(currents.get(batteries[0], 0.0))
            if supply < 1e-9:
                return "checks[%d] (total_resistance): circuit is open (no current), resistance is infinite" % index
            battery_voltage = float(components[batteries[0]].get("voltage") or 0.0)
            actual = battery_voltage / supply
        else:
            try:
                ci = _resolve_target(components, str(check.get("target") or ""))
            except _CircuitSolveError as error:
                return f"checks[{index}] ({kind}): {error}"
            if kind == "branch_current":
                actual = abs(currents.get(ci, 0.0))
            elif kind == "voltage":
                actual = voltage_across(ci)
            else:
                return f"checks[{index}] has unsupported kind: {kind}"
        limit = max(1e-6, abs(expected) * tol)
        if abs(actual - expected) > limit:
            unit = "A" if kind in ("current", "branch_current") else ("Ω" if kind == "total_resistance" else "V")
            label = f" on {check['target']}" if check.get("target") else ""
            return (
                f"checks[{index}] ({kind}{label}): circuit gives {actual:.4g} {unit}, "
                f"expected {expected:.4g} {unit}"
            )
    return ""


def _coord(value: Any) -> float | None:
    if not _finite(value):
        return None
    number = float(value)
    if abs(number) > MAX_COORD:
        return None
    return number


def _rot(value: Any) -> int | None:
    if value is None:
        return 0
    if not _finite(value):
        return None
    number = int(round(float(value)))
    if abs(float(value) - number) > 1e-6:
        return None
    number %= 360
    return number if number in (0, 90, 180, 270) else None


def validate_circuit_payload(raw: str) -> tuple[bool, Any, str]:
    """PayloadValidator signature: (raw) -> (ok, parsed, error)."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "circuit":
        return False, None, 'payload.kind must be "circuit"'

    parts = data.get("parts")
    if not isinstance(parts, list) or not (1 <= len(parts) <= MAX_PARTS):
        return False, None, f"parts must be an array of 1..{MAX_PARTS} items"

    components = 0
    wires = 0
    total_points = 0
    normalized: list[dict[str, Any]] = []

    for index, part in enumerate(parts):
        if not isinstance(part, dict):
            return False, None, f"parts[{index}] must be an object"
        kind = str(part.get("kind") or "").strip().lower()
        if kind not in ALL_KINDS:
            return False, None, (
                f"parts[{index}].kind must be one of "
                "battery, resistor, lamp, switch, meter, wire"
            )
        if kind == "wire":
            points = part.get("points")
            if not isinstance(points, list) or not (2 <= len(points) <= MAX_WIRE_POINTS):
                return False, None, (
                    f"parts[{index}].points must be an array of 2..{MAX_WIRE_POINTS} [x, y] pairs"
                )
            clean_points: list[list[float]] = []
            for point_index, point in enumerate(points):
                if not isinstance(point, list) or len(point) != 2:
                    return False, None, f"parts[{index}].points[{point_index}] must be [x, y]"
                x, y = _coord(point[0]), _coord(point[1])
                if x is None or y is None:
                    return False, None, (
                        f"parts[{index}].points[{point_index}] must be finite numbers "
                        f"within ±{MAX_COORD}"
                    )
                clean_points.append([x, y])
            total_points += len(clean_points)
            wires += 1
            normalized.append({"kind": "wire", "points": clean_points})
            continue

        x, y = _coord(part.get("x")), _coord(part.get("y"))
        if x is None or y is None:
            return False, None, (
                f"parts[{index}] ({kind}) needs numeric x and y within ±{MAX_COORD}"
            )
        rot = _rot(part.get("rot"))
        if rot is None:
            return False, None, f"parts[{index}].rot must be 0, 90, 180 or 270"
        label = part.get("label")
        if label is not None and (not isinstance(label, str) or len(label) > 40):
            return False, None, f"parts[{index}].label must be a string of at most 40 characters"

        item: dict[str, Any] = {"kind": kind, "x": x, "y": y, "rot": rot}
        comp_id = part.get("id")
        if comp_id is not None:
            if not isinstance(comp_id, str) or not comp_id.strip() or len(comp_id.strip()) > 24:
                return False, None, f"parts[{index}].id must be a non-empty string of at most 24 characters"
            item["id"] = comp_id.strip()
        if isinstance(label, str) and label.strip():
            item["label"] = label.strip()
        if kind == "battery":
            voltage = part.get("voltage")
            if voltage is not None:
                if not _finite(voltage) or float(voltage) <= 0:
                    return False, None, f"parts[{index}].voltage must be a positive number"
                item["voltage"] = float(voltage)
        if kind in ("resistor", "lamp"):
            resistance = part.get("resistance")
            if resistance is not None:
                if not _finite(resistance) or float(resistance) <= 0:
                    return False, None, f"parts[{index}].resistance must be a positive number"
                item["resistance"] = float(resistance)
        if kind == "switch":
            closed = part.get("closed", True)
            if not isinstance(closed, bool):
                return False, None, f"parts[{index}].closed must be true or false"
            item["closed"] = closed
        if kind == "meter":
            meter = str(part.get("meter") or "").strip().upper()
            if meter not in ("A", "V"):
                return False, None, f"parts[{index}].meter must be \"A\" (ammeter) or \"V\" (voltmeter)"
            item["meter"] = meter
        components += 1
        normalized.append(item)

    if components < 1:
        return False, None, "at least one component (battery/resistor/lamp/switch/meter) is required"
    if wires < 1:
        return False, None, (
            "at least one wire polyline is required; connect the components into a "
            "visible loop (each component spans 52 units along its axis, terminals at "
            "x±26 or y±26 when rot is 90)"
        )
    if total_points > MAX_POINTS_TOTAL:
        return False, None, f"too many wire points in total (max {MAX_POINTS_TOTAL})"

    issue = _check_connectivity(normalized)
    if issue:
        return False, None, issue
    issue = _semantic_issue(normalized)
    if issue:
        return False, None, issue

    ids = [item["id"] for item in normalized if isinstance(item, dict) and item.get("id")]
    if len(ids) != len(set(ids)):
        return False, None, "component ids must be unique"

    raw_checks = data.get("checks")
    checks: list[dict[str, Any]] = []
    if raw_checks is not None:
        if not isinstance(raw_checks, list) or len(raw_checks) > MAX_CHECKS:
            return False, None, f"checks must be an array with at most {MAX_CHECKS} items"
        for index, raw_check in enumerate(raw_checks):
            if not isinstance(raw_check, dict):
                return False, None, f"checks[{index}] must be an object"
            kind = str(raw_check.get("kind") or "").strip().lower()
            if kind == "total_current":
                kind = "current"
            if kind not in CHECK_KINDS:
                return False, None, (
                    f"checks[{index}].kind must be one of "
                    "current, branch_current, voltage, total_resistance"
                )
            expected = raw_check.get("value")
            if not _finite(expected) or float(expected) < 0:
                return False, None, f"checks[{index}].value must be a non-negative number"
            check: dict[str, Any] = {"kind": kind, "value": float(expected)}
            if kind in ("branch_current", "voltage"):
                target = raw_check.get("target")
                if not isinstance(target, str) or not target.strip() or len(target.strip()) > 40:
                    return False, None, (
                        f"checks[{index}].target must be a component id or label "
                        "for branch_current/voltage"
                    )
                check["target"] = target.strip()
            tol = raw_check.get("tol")
            if tol is not None:
                if not _finite(tol) or float(tol) <= 0:
                    return False, None, f"checks[{index}].tol must be a positive number"
                check["tol"] = float(tol)
            checks.append(check)
    if checks:
        issue = _verify_circuit_checks(normalized, checks)
        if issue:
            return False, None, issue

    for field in ("title", "caption"):
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > MAX_STR):
            return False, None, f"{field} must be a string of at most {MAX_STR} characters"

    result = dict(data)
    result["parts"] = normalized
    if checks:
        result["checks"] = checks
    return True, result, ""


__all__ = ["validate_circuit_payload"]
