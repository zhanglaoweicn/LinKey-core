"""Unified TeachingScene contract and adapter tests."""

from __future__ import annotations

import json
from pathlib import Path

from deeptutor.services.teaching_scene import (
    TEACHING_SCENE_SCHEMA,
    scene_from_lesson_plan,
    scene_from_visualization,
    validate_teaching_scene,
    write_teaching_scene,
)


def _geo_envelope() -> dict:
    return {
        "schema_version": "deeptutor.visualization/v1",
        "render_type": "geo-map",
        "payload": {
            "format": "application/vnd.linkey.geomap+json",
            "data": {
                "kind": "geo-map",
                "mode": "terrain",
                "title": "三维地形块",
                "grid": {
                    "elevations": [[100, 200, 300], [150, 250, 350], [120, 220, 320]],
                    "interval": 50,
                    "unit": "m",
                },
                "exaggeration": 1.6,
                "markers": [{"at": [0.5, 0.5], "label": "鞍部"}],
                "section": {"from": [0.1, 0.2], "to": [0.9, 0.8], "label": "AB"},
            },
        },
        "presentation": {"title": "三维地形块", "description": "示意地形"},
    }


def _mag_envelope() -> dict:
    return {
        "schema_version": "deeptutor.visualization/v1",
        "render_type": "magnetism",
        "payload": {
            "format": "application/vnd.linkey.magnetism+json",
            "data": {
                "kind": "magnetism",
                "scene": "moving_rod",
                "B": 0.5,
                "length": 0.4,
                "speed": 2.0,
                "resistance": 0.2,
                "computed": {"emf": 0.4, "current": 2.0, "force": 0.4},
            },
        },
        "presentation": {"title": "导体棒切割磁感线"},
    }


def test_visualization_scene_for_terrain_exposes_params_and_interactions() -> None:
    raw = scene_from_visualization(
        _geo_envelope(),
        subject="geography",
        grade_band="senior_high",
        question="判断鞍部",
    )
    scene = validate_teaching_scene(raw)
    assert scene.schema_version == TEACHING_SCENE_SCHEMA
    assert scene.source == "visualize"
    assert scene.subject == "geography"
    assert scene.grade_band == "senior_high"
    assert scene.visuals[0].component_id == "geo-map"
    assert scene.visuals[0].payload["mode"] == "terrain"
    names = {item.name for item in scene.parameters}
    assert {"mode", "contour_interval", "elevation_min", "elevation_max", "exaggeration"} <= names
    assert {item.kind for item in scene.interactions} == {"drag", "zoom", "slider"}
    assert scene.metadata["question"] == "判断鞍部"
    assert scene.steps[0].visual_id == scene.visuals[0].id


def test_visualization_scene_for_magnetism_derives_numeric_checks() -> None:
    raw = scene_from_visualization(_mag_envelope(), subject="physics")
    scene = validate_teaching_scene(raw)
    assert scene.visuals[0].component_id == "magnetism"
    checks = {item.id: item for item in scene.checks}
    assert checks["check-emf"].expected == 0.4
    assert checks["check-emf"].unit == "V"
    assert checks["check-current"].expected == 2.0
    assert checks["check-force"].expected == 0.4
    computed = [item for item in scene.parameters if item.computed]
    assert {item.name for item in computed} == {
        "computed_emf",
        "computed_current",
        "computed_force",
    }
    assert {item.kind for item in scene.interactions} == {"toggle"}


def test_lesson_plan_scene_has_steps_video_and_checkpoints(tmp_path: Path) -> None:
    plan = {
        "schema": "linkey.lessonPlan/v1",
        "version": 1,
        "title": "平抛运动",
        "summary": "分解为水平和竖直运动",
        "scene_count": 2,
        "total_duration_s": 24.0,
        "spec_sha256": "sha256:abc123",
        "scenes": [
            {
                "scene_id": "s1",
                "index": 1,
                "title": "先水平后竖直",
                "voiceover": "把平抛运动分解成两个方向。",
                "block_types": ["text", "formula"],
                "visual_blocks": [{"type": "formula", "summary": "x=v0 t"}],
                "duration_s": 12.0,
            },
            {
                "scene_id": "s2",
                "index": 2,
                "title": "观察轨迹",
                "voiceover": "轨迹是一条抛物线。",
                "block_types": ["plot"],
                "visual_blocks": [{"type": "plot", "summary": "轨迹"}],
                "duration_s": 12.0,
            },
        ],
    }
    checkpoints = [
        {
            "scene_index": 0,
            "question": "水平方向做什么运动？",
            "options": ["匀速直线", "匀加速直线"],
            "answer": 0,
            "explain": "水平方向不受力。",
            "option_feedback": ["", "水平方向没有加速度。"],
        }
    ]
    doc = scene_from_lesson_plan(
        plan,
        subject="physics",
        language="zh",
        question="平抛运动",
        checkpoints=checkpoints,
    )
    scene = validate_teaching_scene(doc)
    assert scene.source == "video_lesson"
    assert scene.scene_id.startswith("lesson-")
    assert len(scene.steps) == 2
    assert len(scene.visuals) == 2
    assert scene.visuals[1].component_id == "video.lesson"
    assert scene.steps[0].duration_s == 12.0
    assert scene.video is not None
    assert scene.video.plan_schema == "linkey.lessonPlan/v1"
    assert scene.video.total_duration_s == 24.0
    assert scene.checks[0].kind == "choice"
    assert scene.checks[0].answer == 0
    assert scene.checks[0].feedback[1] == "水平方向没有加速度。"
    assert any(item.kind == "checkpoint" for item in scene.interactions)

    out = write_teaching_scene(tmp_path / "teaching-scene.json", doc)
    loaded = json.loads(out.read_text(encoding="utf-8"))
    assert loaded["schema_version"] == TEACHING_SCENE_SCHEMA
    assert validate_teaching_scene(loaded).scene_id == scene.scene_id


def test_scene_contract_rejects_unsafe_ids() -> None:
    doc = scene_from_lesson_plan(
        {
            "schema": "linkey.lessonPlan/v1",
            "version": 1,
            "title": "t",
            "summary": "",
            "scenes": [{"scene_id": "s1", "title": "幕", "voiceover": "讲", "block_types": ["text"]}],
        },
        title="t",
    )
    doc["visuals"][0]["component_id"] = "../escape"
    try:
        validate_teaching_scene(doc)
    except Exception as exc:  # pydantic ValidationError
        assert "component_id" in str(exc)
    else:
        raise AssertionError("unsafe component_id should be rejected")
