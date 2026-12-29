"""Deterministic geography map / contour / graticule payload validation.

No real coastline is invented here: ``contour`` renders a supplied elevation
grid, ``graticule`` renders an orthographic lon/lat grid, and ``china`` uses
the bundled simplified China outline with caller-supplied lon/lat markers and
routes.
"""

from __future__ import annotations

import json
import math
from typing import Any

MAX_STR = 160
_MODES = ("graticule", "contour", "terrain", "china")


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _text(value: Any, limit: int = MAX_STR) -> str:
    return str(value or "").strip()[:limit]


def _lon_lat(value: Any, label: str) -> tuple[float, float] | str:
    if not isinstance(value, list) or len(value) != 2:
        return f"{label} must be [lon, lat]"
    if not all(_finite(v) for v in value):
        return f"{label} must contain numbers"
    lon, lat = float(value[0]), float(value[1])
    if not (-180 <= lon <= 180) or not (-90 <= lat <= 90):
        return f"{label} must be a valid lon/lat"
    return lon, lat


def _unit_point(value: Any, label: str) -> tuple[float, float] | str:
    if not isinstance(value, list) or len(value) != 2:
        return f"{label} must be [x, y]"
    if not all(_finite(v) for v in value):
        return f"{label} must contain numbers"
    x, y = float(value[0]), float(value[1])
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        return f"{label} coordinates must be in [0, 1]"
    return x, y


def validate_geomap_payload(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "payload must be a JSON object"
    if data.get("kind") != "geo-map":
        return False, None, 'payload.kind must be "geo-map"'

    mode = str(data.get("mode") or "").strip().lower()
    if mode not in _MODES:
        return False, None, 'mode must be "graticule", "contour", "terrain" or "china"'

    result: dict[str, Any] = {
        "kind": "geo-map",
        "mode": mode,
        "title": _text(data.get("title")),
        "caption": _text(data.get("caption")),
        "show_graticule": data.get("show_graticule") is not False,
    }

    if mode == "graticule":
        center = data.get("center", [105, 35])
        checked = _lon_lat(center, "center")
        if isinstance(checked, str):
            return False, None, checked
        lon, lat = checked
        if abs(lat) > 80:
            return False, None, "center latitude must stay in [-80, 80]"
        result["center"] = [lon, lat]
        raw_markers = data.get("markers") or []
        if not isinstance(raw_markers, list) or len(raw_markers) > 12:
            return False, None, "markers must be an array of at most 12 points"
        markers = []
        for index, marker in enumerate(raw_markers):
            if not isinstance(marker, dict):
                return False, None, f"markers[{index}] must be an object"
            point = _lon_lat(marker.get("lonlat", marker.get("at")), f"markers[{index}].lonlat")
            if isinstance(point, str):
                return False, None, point
            markers.append({
                "lonlat": [point[0], point[1]],
                "label": _text(marker.get("label"), 24),
            })
        result["markers"] = markers

    elif mode in ("contour", "terrain"):
        grid = data.get("grid")
        if not isinstance(grid, dict):
            return False, None, f"{mode} mode requires grid.elevations"
        elevations = grid.get("elevations")
        if not isinstance(elevations, list) or not (3 <= len(elevations) <= 25):
            return False, None, "grid.elevations must contain 3..25 rows"
        width = len(elevations[0]) if elevations and isinstance(elevations[0], list) else 0
        if not (3 <= width <= 25):
            return False, None, "grid.elevations rows must contain 3..25 columns"
        clean_grid: list[list[float]] = []
        for r, row in enumerate(elevations):
            if not isinstance(row, list) or len(row) != width:
                return False, None, "grid.elevations must be rectangular"
            if not all(_finite(v) and -10000 <= float(v) <= 10000 for v in row):
                return False, None, f"grid.elevations[{r}] must contain finite elevations in [-10000, 10000]"
            clean_grid.append([float(v) for v in row])
        flat_values = [value for row in clean_grid for value in row]
        if max(flat_values) - min(flat_values) < 1e-6:
            return False, None, (
                "grid.elevations must vary (a flat grid cannot form contours or terrain); "
                "supply at least two distinct elevation levels"
            )
        interval = grid.get("interval", 100)
        if not _finite(interval) or not (1 <= float(interval) <= 5000):
            return False, None, "grid.interval must be in [1, 5000]"
        x_range = grid.get("xRange", [0, width - 1])
        y_range = grid.get("yRange", [0, len(clean_grid) - 1])
        for name, value in (("xRange", x_range), ("yRange", y_range)):
            if (
                not isinstance(value, list)
                or len(value) != 2
                or not all(_finite(v) for v in value)
                or float(value[0]) >= float(value[1])
            ):
                return False, None, f"grid.{name} must be increasing [min, max]"
        result["grid"] = {
            "elevations": clean_grid,
            "interval": float(interval),
            "unit": _text(grid.get("unit"), 12) or "m",
            "xRange": [float(x_range[0]), float(x_range[1])],
            "yRange": [float(y_range[0]), float(y_range[1])],
        }
        if mode == "terrain":
            exaggeration = data.get("exaggeration", 1.8)
            if not _finite(exaggeration) or not (0.5 <= float(exaggeration) <= 8):
                return False, None, "exaggeration must be in [0.5, 8]"
            result["exaggeration"] = float(exaggeration)
            result["show_contours"] = data.get("show_contours") is not False
        markers = []
        raw_markers = data.get("markers") or []
        if not isinstance(raw_markers, list) or len(raw_markers) > 12:
            return False, None, "markers must be an array of at most 12 points"
        for index, marker in enumerate(raw_markers):
            if not isinstance(marker, dict):
                return False, None, f"markers[{index}] must be an object"
            point = _unit_point(marker.get("at"), f"markers[{index}].at")
            if isinstance(point, str):
                return False, None, point
            markers.append({"at": [point[0], point[1]], "label": _text(marker.get("label"), 24)})
        result["markers"] = markers
        section = data.get("section")
        if section is not None:
            if not isinstance(section, dict):
                return False, None, "section must be an object"
            start = _unit_point(section.get("from"), "section.from")
            end = _unit_point(section.get("to"), "section.to")
            if isinstance(start, str):
                return False, None, start
            if isinstance(end, str):
                return False, None, end
            if start == end:
                return False, None, "section.from and section.to must differ"
            result["section"] = {
                "from": [start[0], start[1]],
                "to": [end[0], end[1]],
                "label": _text(section.get("label"), 24),
            }

    else:  # china
        places = []
        raw_places = data.get("places") or []
        if not isinstance(raw_places, list) or len(raw_places) > 20:
            return False, None, "places must be an array of at most 20 points"
        for index, place in enumerate(raw_places):
            if not isinstance(place, dict):
                return False, None, f"places[{index}] must be an object"
            point = _lon_lat(place.get("lonlat", place.get("at")), f"places[{index}].lonlat")
            if isinstance(point, str):
                return False, None, point
            places.append({
                "lonlat": [point[0], point[1]],
                "label": _text(place.get("label"), 24),
            })
        result["places"] = places
        routes = []
        raw_routes = data.get("routes") or []
        if not isinstance(raw_routes, list) or len(raw_routes) > 8:
            return False, None, "routes must be an array of at most 8 routes"
        for index, route in enumerate(raw_routes):
            if not isinstance(route, dict):
                return False, None, f"routes[{index}] must be an object"
            raw_points = route.get("points") or route.get("via") or []
            if not isinstance(raw_points, list) or not (2 <= len(raw_points) <= 20):
                return False, None, f"routes[{index}].points must contain 2..20 lon/lat points"
            clean_points = []
            for p_index, point in enumerate(raw_points):
                checked = _lon_lat(point, f"routes[{index}].points[{p_index}]")
                if isinstance(checked, str):
                    return False, None, checked
                clean_points.append([checked[0], checked[1]])
            routes.append({
                "points": clean_points,
                "label": _text(route.get("label"), 24),
            })
        result["routes"] = routes

    return True, result, ""


__all__ = ["validate_geomap_payload"]
