"""Payload, routing and metadata tests for timeline / molecule / mechanics."""

from __future__ import annotations

import json
import math

from deeptutor.agents.visualize.auto_route import auto_route_visualizer
from deeptutor.services.teaching_scene import scene_from_visualization, validate_teaching_scene
from deeptutor.visualizers.builtin import bundled_visualizers, core_visualizers
from deeptutor.visualizers.function_lab import validate_function_lab_payload
from deeptutor.visualizers.mechanics import validate_mechanics_payload
from deeptutor.visualizers.molecule import validate_molecule_payload
from deeptutor.visualizers.timeline import validate_timeline_payload


def _dump(data):
    return json.dumps(data, ensure_ascii=False)


def test_timeline_sorts_bce_and_validates_ranges() -> None:
    raw = _dump({
        "kind": "timeline",
        "title": "中国古代朝代",
        "events": [
            {"label": "西汉", "start_year": -202, "end_year": 8, "id": "han"},
            {"label": "秦朝", "start_year": -221, "end_year": -207, "id": "qin"},
        ],
        "eras": [{"label": "秦汉", "start_year": -221, "end_year": 220}],
    })
    ok, data, error = validate_timeline_payload(raw)
    assert ok, error
    assert [item["id"] for item in data["events"]] == ["qin", "han"]
    assert data["computed"]["min_year"] == -221
    assert data["computed"]["max_year"] == 220


def test_timeline_rejects_bad_dates_and_duplicates() -> None:
    ok, _, error = validate_timeline_payload(_dump({
        "kind": "timeline",
        "events": [{"label": "A", "start_year": 10, "end_year": 5}],
    }))
    assert ok is False
    assert "end_year" in error
    ok, _, error = validate_timeline_payload(_dump({
        "kind": "timeline",
        "events": [
            {"id": "same", "label": "A", "start_year": 1},
            {"id": "same", "label": "B", "start_year": 2},
        ],
    }))
    assert ok is False
    assert "duplicates" in error


def test_timeline_route_and_scene_steps() -> None:
    assert auto_route_visualizer("用时间轴梳理中国古代朝代更替")[0] == "timeline"
    assert auto_route_visualizer("请整理大事年表，标注年代尺")[0] == "timeline"
    raw = _dump({
        "kind": "timeline",
        "title": "朝代",
        "events": [
            {"id": "qin", "label": "秦朝", "start_year": -221, "end_year": -207, "description": "统一六国"},
            {"id": "han", "label": "西汉", "start_year": -202, "end_year": 8},
        ],
    })
    ok, data, error = validate_timeline_payload(raw)
    assert ok, error
    scene = validate_teaching_scene(scene_from_visualization({
        "schema_version": "deeptutor.visualization/v1",
        "render_type": "timeline",
        "payload": {"data": data},
        "presentation": {"title": "朝代时间轴"},
    }, subject="history"))
    assert scene.scene_type == "timeline"
    assert len(scene.steps) == 2
    assert scene.steps[0].title.startswith("秦朝")
    assert any(item.kind == "probe" for item in scene.interactions)


def test_molecule_ball_and_stick_validates_and_generates_mol_block() -> None:
    raw = _dump({
        "kind": "molecule",
        "title": "甲烷",
        "name": "甲烷",
        "formula": "CH4",
        "style": "ball_stick",
        "atoms": [
            {"element": "C", "x": 0, "y": 0, "z": 0},
            {"element": "H", "x": 1.09, "y": 0, "z": 0},
        ],
        "bonds": [{"a": 0, "b": 1, "order": 1}],
    })
    ok, data, error = validate_molecule_payload(raw)
    assert ok, error
    assert data["format"] == "sdf"
    assert "M  END" in data["data"]
    assert data["computed"] == {"atom_count": 2, "bond_count": 1, "raw_format": "generated_sdf"}


def test_molecule_accepts_raw_structure_and_rejects_bad_bonds() -> None:
    ok, data, error = validate_molecule_payload(_dump({
        "kind": "molecule", "format": "xyz", "data": "2\nH2\nH 0 0 0\nH 0.74 0 0",
    }))
    assert ok, error
    assert data["computed"]["raw_format"] == "xyz"
    ok, _, error = validate_molecule_payload(_dump({
        "kind": "molecule",
        "atoms": [{"element": "C", "x": 0, "y": 0, "z": 0}, {"element": "O", "x": 1, "y": 0, "z": 0}],
        "bonds": [{"a": 0, "b": 2}],
    }))
    assert ok is False
    assert "out of range" in error
    ok, _, error = validate_molecule_payload(_dump({
        "kind": "molecule",
        "atoms": [{"element": "C", "x": 0, "y": 0, "z": 0}, {"element": "O", "x": 1, "y": 0, "z": 0}],
        "bonds": [{"a": 0, "b": 1, "order": 4}],
    }))
    assert ok is False
    assert "order" in error


def test_molecule_route_prefers_3d_structure_over_particle() -> None:
    assert auto_route_visualizer("展示甲烷的球棍模型和键角")[0] == "molecule"
    assert auto_route_visualizer("说明 DNA 双螺旋结构")[0] == "molecule"
    assert auto_route_visualizer("画出钠原子结构示意图")[0] in {"particle", "labeled", "table"}
    scene = validate_teaching_scene(scene_from_visualization({
        "schema_version": "deeptutor.visualization/v1",
        "render_type": "molecule",
        "payload": {"data": {
            "kind": "molecule", "format": "xyz", "data": "2\nH2\nH 0 0 0\nH 0.74 0 0",
            "computed": {"atom_count": 2, "bond_count": 0},
        }},
        "presentation": {"title": "H2"},
    }, subject="chemistry"))
    assert scene.scene_type == "molecule"
    assert any(item.kind == "drag" for item in scene.interactions)
    assert any(item.name == "atom_count" for item in scene.parameters)


def test_mechanics_projectile_computes_and_validates_checks() -> None:
    raw = _dump({
        "kind": "mechanics",
        "scene": "projectile",
        "v0": 20,
        "angle": 45,
        "height": 0,
        "gravity": 9.8,
    })
    ok, data, error = validate_mechanics_payload(raw)
    assert ok, error
    expected_time = 2 * 20 * math.sin(math.radians(45)) / 9.8
    expected_range = 20 * math.cos(math.radians(45)) * expected_time
    assert abs(data["computed"]["flight_time"] - expected_time) < 1e-5
    assert abs(data["computed"]["range"] - expected_range) < 1e-4
    assert abs(data["computed"]["max_height"] - 10.2041) < 1e-3

    bad = _dump({
        "kind": "mechanics", "scene": "projectile", "v0": 20, "angle": 45,
        "checks": [{"kind": "range", "equals": 999}],
    })
    ok, _, error = validate_mechanics_payload(bad)
    assert ok is False
    assert "failed" in error
    ok, _, error = validate_mechanics_payload(_dump({
        "kind": "mechanics", "scene": "projectile", "angle": 120,
    }))
    assert ok is False
    assert "angle" in error


def test_mechanics_route_and_scene_checks() -> None:
    assert auto_route_visualizer("一物体做平抛运动，求落地时间和水平射程")[0] == "mechanics"
    assert auto_route_visualizer("从高处自由落体，求落地速度")[0] == "mechanics"
    ok, data, error = validate_mechanics_payload(_dump({
        "kind": "mechanics", "scene": "projectile", "v0": 20, "angle": 45,
    }))
    assert ok, error
    scene = validate_teaching_scene(scene_from_visualization({
        "schema_version": "deeptutor.visualization/v1",
        "render_type": "mechanics",
        "payload": {"data": data},
        "presentation": {"title": "平抛运动"},
    }, subject="physics"))
    assert scene.scene_type == "simulation"
    checks = {item.id: item for item in scene.checks}
    assert "check-range" in checks and checks["check-range"].unit == "m"
    assert "check-max_height" in checks
    computed = [item for item in scene.parameters if item.computed]
    assert {item.name for item in computed} >= {"computed_range", "computed_max_height"}


def test_new_visualizer_manifests_carry_license_metadata() -> None:
    plugins = {item.manifest.id: item.manifest for item in (*core_visualizers(), *bundled_visualizers())}
    assert plugins["molecule"].license == "BSD-3-Clause"
    assert plugins["molecule"].source_url.startswith("https://3dmol")
    assert plugins["timeline"].offline_ready is True
    assert plugins["mechanics"].offline_ready is True
    assert plugins["geogebra"].requires_network is True
    assert plugins["geo-map"].license == "MIT"


def test_function_lab_validates_parameters_and_sampling() -> None:
    raw = _dump({
        "kind": "function-lab",
        "title": "参数对正弦图像的影响",
        "expression": "a*sin(b*x + c)",
        "xRange": [-6.28, 6.28],
        "parameters": [
            {"name": "a", "symbol": "A", "value": 1, "min": -3, "max": 3, "step": 0.1, "description": "振幅"},
            {"name": "b", "symbol": "ω", "value": 1, "min": 0.2, "max": 4, "step": 0.1, "description": "角频率"},
            {"name": "c", "symbol": "φ", "value": 0, "min": -3.14, "max": 3.14, "step": 0.1, "description": "初相"},
        ],
    })
    ok, data, error = validate_function_lab_payload(raw)
    assert ok, error
    assert data["computed"]["default_segments"] >= 1
    assert data["computed"]["parameter_count"] == 3
    assert data["computed"]["probes"][0]["x"] == -6.28
    assert data["parameters"][0]["symbol"] == "A"


def test_function_lab_rejects_bad_expression_and_parameter_bounds() -> None:
    ok, _, error = validate_function_lab_payload(_dump({
        "kind": "function-lab",
        "expression": "__import__('os').system('echo hi')",
        "xRange": [-3, 3],
    }))
    assert ok is False
    assert "expression is invalid" in error
    ok, _, error = validate_function_lab_payload(_dump({
        "kind": "function-lab",
        "expression": "a*x",
        "parameters": [{"name": "a", "value": 5, "min": 0, "max": 3, "step": 0.1}],
    }))
    assert ok is False
    assert "min <= value <= max" in error
    ok, _, error = validate_function_lab_payload(_dump({
        "kind": "function-lab",
        "expression": "x^2",
        "parameters": [{"name": "x", "value": 1, "min": 0, "max": 3, "step": 0.1}],
    }))
    assert ok is False
    assert "one letter" in error


def test_function_lab_route_and_scene_metadata() -> None:
    assert auto_route_visualizer("用函数图像实验室拖动参数观察正弦函数图像变化")[0] == "function-lab"
    assert auto_route_visualizer("调节参数 a 观察二次函数图像怎么变化")[0] == "function-lab"
    ok, data, error = validate_function_lab_payload(_dump({
        "kind": "function-lab",
        "title": "正弦参数",
        "expression": "a*sin(x)",
        "xRange": [-6.28, 6.28],
        "parameters": [{"name": "a", "value": 1, "min": -3, "max": 3, "step": 0.1, "description": "振幅"}],
    }))
    assert ok, error
    scene = validate_teaching_scene(scene_from_visualization({
        "schema_version": "deeptutor.visualization/v1",
        "render_type": "function-lab",
        "payload": {"data": data},
        "presentation": {"title": "正弦参数"},
    }, subject="math"))
    assert scene.scene_type == "function_lab"
    param = scene.parameters[0]
    assert param.name == "a" and param.min == -3 and param.max == 3 and param.step == 0.1
    assert any(item.kind == "slider" and item.target == "a" for item in scene.interactions)
    assert scene.checks and scene.checks[0].kind == "numeric"
