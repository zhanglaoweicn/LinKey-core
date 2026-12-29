"""Structured geography map / contour / graticule payload tests."""

from __future__ import annotations

import json

from deeptutor.visualizers.geomap import validate_geomap_payload


def _dump(data):
    return json.dumps(data, ensure_ascii=False)


def test_contour_grid_validates_and_keeps_interval() -> None:
    raw = _dump({
        "kind": "geo-map",
        "mode": "contour",
        "title": "等高线地形图",
        "grid": {
            "elevations": [[100, 200, 300], [150, 250, 350], [120, 220, 320]],
            "interval": 50,
            "unit": "m",
        },
        "markers": [{"at": [0.2, 0.4], "label": "甲"}],
        "section": {"from": [0.1, 0.2], "to": [0.9, 0.8], "label": "AB"},
    })
    ok, data, error = validate_geomap_payload(raw)
    assert ok, error
    assert data["grid"]["interval"] == 50
    assert data["markers"][0]["label"] == "甲"


def test_contour_rejects_non_rectangular_grid() -> None:
    raw = _dump({
        "kind": "geo-map",
        "mode": "contour",
        "grid": {"elevations": [[1, 2, 3], [1, 2, 3], [1, 2]], "interval": 100},
    })
    ok, _, error = validate_geomap_payload(raw)
    assert ok is False
    assert "rectangular" in error


def test_graticule_markers_and_center_bounds() -> None:
    raw = _dump({
        "kind": "geo-map",
        "mode": "graticule",
        "center": [105, 35],
        "markers": [{"lonlat": [116.4, 39.9], "label": "北京"}],
    })
    ok, data, error = validate_geomap_payload(raw)
    assert ok, error
    assert data["markers"][0]["lonlat"] == [116.4, 39.9]
    bad = _dump({"kind": "geo-map", "mode": "graticule", "center": [105, 89]})
    ok, _, error = validate_geomap_payload(bad)
    assert ok is False
    assert "latitude" in error


def test_china_places_and_routes_validate() -> None:
    raw = _dump({
        "kind": "geo-map",
        "mode": "china",
        "places": [{"lonlat": [116.4, 39.9], "label": "北京"}, {"lonlat": [121.5, 31.2], "label": "上海"}],
        "routes": [{"points": [[116.4, 39.9], [121.5, 31.2]], "label": "京沪"}],
    })
    ok, data, error = validate_geomap_payload(raw)
    assert ok, error
    assert len(data["routes"][0]["points"]) == 2


def test_invalid_mode_and_lonlat_are_rejected() -> None:
    ok, _, error = validate_geomap_payload(_dump({"kind": "geo-map", "mode": "world"}))
    assert ok is False
    assert "mode must be" in error
    ok, _, error = validate_geomap_payload(_dump({
        "kind": "geo-map",
        "mode": "china",
        "places": [{"lonlat": [200, 30]}],
    }))
    assert ok is False
    assert "valid lon/lat" in error


def test_terrain_mode_validates_exaggeration_and_contours() -> None:
    raw = _dump({
        "kind": "geo-map",
        "mode": "terrain",
        "title": "三维地形块",
        "grid": {
            "elevations": [[100, 200, 300], [150, 250, 350], [120, 220, 320]],
            "interval": 50,
            "unit": "m",
        },
        "exaggeration": 2.2,
        "show_contours": True,
        "markers": [{"at": [0.2, 0.4], "label": "鞍部"}],
        "section": {"from": [0.1, 0.2], "to": [0.9, 0.8], "label": "AB"},
    })
    ok, data, error = validate_geomap_payload(raw)
    assert ok, error
    assert data["mode"] == "terrain"
    assert data["exaggeration"] == 2.2
    assert data["show_contours"] is True
    assert data["markers"][0]["label"] == "鞍部"


def test_terrain_rejects_bad_exaggeration_and_missing_grid() -> None:
    raw = _dump({
        "kind": "geo-map",
        "mode": "terrain",
        "grid": {"elevations": [[1, 2, 3], [1, 2, 3], [1, 2, 3]]},
        "exaggeration": 20,
    })
    ok, _, error = validate_geomap_payload(raw)
    assert ok is False
    assert "exaggeration" in error
    raw = _dump({"kind": "geo-map", "mode": "terrain"})
    ok, _, error = validate_geomap_payload(raw)
    assert ok is False
    assert "requires grid.elevations" in error


def test_terrain_rejects_flat_grid() -> None:
    raw = _dump({
        "kind": "geo-map",
        "mode": "terrain",
        "grid": {
            "elevations": [[300, 300, 300], [300, 300, 300], [300, 300, 300]],
            "interval": 100,
            "unit": "m",
        },
    })
    ok, _, error = validate_geomap_payload(raw)
    assert ok is False
    assert "must vary" in error
