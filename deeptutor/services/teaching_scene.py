"""Unified TeachingScene contract shared by interactive and video outputs.

The interactive visualization path and the Remotion video-lesson path used to
carry separate descriptions of the same lesson. This module introduces one
additive, versioned scene document so both outputs can be driven from the same
teaching model, steps, visuals, interactions and checks.

It is deliberately pure: standard library + Pydantic only, no database/IO
except the explicit :func:`write_teaching_scene` helper.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TEACHING_SCENE_SCHEMA = "linkey.teachingScene/v1"
TEACHING_SCENE_VERSION = 1
_COMPONENT_ID_RE = re.compile(r"^[a-z][a-z0-9_.:-]{1,79}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,96}$")
_MAX_TEXT = 600


def _text(value: Any, limit: int = _MAX_TEXT) -> str:
    if isinstance(value, str):
        return value.strip()[:limit]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)[:limit]
    return ""


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if number == number and abs(number) != float("inf"):
            return number
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
        if number == number and abs(number) != float("inf"):
            return number
    return None


def _short_hash(value: Any, length: int = 10) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:length]


class SceneParameter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    symbol: str = Field(default="", max_length=40)
    value: float | int | str | bool | None = None
    unit: str = Field(default="", max_length=24)
    description: str = Field(default="", max_length=240)
    computed: bool = False
    min: float | None = None
    max: float | None = None
    step: float | None = Field(default=None, gt=0)


class SceneVisual(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=96)
    component_id: str = Field(min_length=1, max_length=80)
    role: str = Field(default="primary", max_length=40)
    title: str = Field(default="", max_length=240)
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _safe_id(cls, value: str) -> str:
        value = value.strip()
        if not _SAFE_ID_RE.fullmatch(value):
            raise ValueError("scene visual id has unsafe characters")
        return value

    @field_validator("component_id")
    @classmethod
    def _safe_component(cls, value: str) -> str:
        value = value.strip().lower()
        if not _COMPONENT_ID_RE.fullmatch(value):
            raise ValueError("component_id must match [a-z][a-z0-9_.:-]{1,79}")
        return value


class SceneStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=96)
    index: int = Field(ge=1, le=200)
    title: str = Field(min_length=1, max_length=240)
    body: str = Field(default="", max_length=4000)
    visual_id: str = Field(default="", max_length=96)
    duration_s: float | None = Field(default=None, ge=0, le=3600)

    @field_validator("id")
    @classmethod
    def _safe_id(cls, value: str) -> str:
        value = value.strip()
        if not _SAFE_ID_RE.fullmatch(value):
            raise ValueError("scene step id has unsafe characters")
        return value


class SceneInteraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=96)
    kind: str = Field(min_length=1, max_length=40)
    target: str = Field(default="", max_length=96)
    description: str = Field(default="", max_length=240)


class SceneCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=96)
    kind: Literal["numeric", "choice", "concept", "prediction"]
    prompt: str = Field(min_length=1, max_length=600)
    expected: Any = None
    unit: str = Field(default="", max_length=24)
    tolerance: float | None = Field(default=None, ge=0)
    options: list[str] = Field(default_factory=list, max_length=8)
    answer: int | None = Field(default=None, ge=0)
    explanation: str = Field(default="", max_length=600)
    feedback: list[str] = Field(default_factory=list, max_length=8)


class SceneVideo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_schema: str = Field(default="", max_length=80)
    version: int | None = None
    title: str = Field(default="", max_length=240)
    summary: str = Field(default="", max_length=1200)
    scene_count: int = Field(default=0, ge=0)
    total_duration_s: float = Field(default=0, ge=0)
    spec_sha256: str = Field(default="", max_length=80)
    scenes: list[dict[str, Any]] = Field(default_factory=list)


class TeachingScene(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["linkey.teachingScene/v1"] = TEACHING_SCENE_SCHEMA
    version: int = TEACHING_SCENE_VERSION
    scene_id: str = Field(min_length=1, max_length=96)
    source: Literal["visualize", "video_lesson"]
    scene_type: str = Field(default="visualization", max_length=40)
    title: str = Field(min_length=1, max_length=240)
    subject: str = Field(default="", max_length=40)
    grade_band: str = Field(default="", max_length=40)
    language: str = Field(default="zh", max_length=16)
    summary: str = Field(default="", max_length=1200)
    model: dict[str, Any] = Field(default_factory=dict)
    parameters: list[SceneParameter] = Field(default_factory=list)
    visuals: list[SceneVisual] = Field(default_factory=list)
    steps: list[SceneStep] = Field(default_factory=list)
    interactions: list[SceneInteraction] = Field(default_factory=list)
    checks: list[SceneCheck] = Field(default_factory=list)
    video: SceneVideo | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("scene_id")
    @classmethod
    def _safe_scene_id(cls, value: str) -> str:
        value = value.strip()
        if not _SAFE_ID_RE.fullmatch(value):
            raise ValueError("scene_id has unsafe characters")
        return value

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def validate_teaching_scene(raw: Any) -> TeachingScene:
    """Validate an inline dict or JSON string against the shared contract."""
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, dict):
        raise ValueError("teaching scene must be a JSON object")
    return TeachingScene.model_validate(raw)


def _payload_dict(envelope: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    payload = envelope.get("payload") if isinstance(envelope.get("payload"), dict) else {}
    render_type = _text(envelope.get("render_type"), 80) or _text(payload.get("format"), 80)
    data = payload.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            data = {"text": data}
    if not isinstance(data, dict):
        data = {}
    return render_type, data


def _subject_default(render_type: str) -> str:
    if render_type in {"geo-map"}:
        return "geography"
    if render_type in {"magnetism", "force", "circuit", "optics", "plot"}:
        return "physics"
    if render_type in {"chem-eq", "particle"}:
        return "chemistry"
    if render_type in {"pedigree", "labeled"}:
        return "biology"
    if render_type in {
        "formula", "geometry", "scene3d", "views3d", "bar", "number-line",
        "fraction-bars", "column-arithmetic", "geogebra", "tree", "venn", "table", "chartjs",
    }:
        return "math"
    return ""


def _geo_map_scene_data(data: dict[str, Any]) -> tuple[
    list[SceneParameter], list[SceneInteraction], list[SceneCheck], dict[str, Any]
]:
    mode = _text(data.get("mode"), 24) or ""
    grid = data.get("grid") if isinstance(data.get("grid"), dict) else {}
    markers = data.get("markers") if isinstance(data.get("markers"), list) else []
    parameters: list[SceneParameter] = [
        SceneParameter(name="mode", value=mode, description="地图模式"),
    ]
    if grid:
        elevations = [
            float(v)
            for row in (grid.get("elevations") or [])
            if isinstance(row, list)
            for v in row
            if _number(v) is not None
        ]
        interval = _number(grid.get("interval"))
        if interval is not None:
            parameters.append(
                SceneParameter(
                    name="contour_interval",
                    symbol="Δh",
                    value=interval,
                    unit=_text(grid.get("unit"), 12) or "m",
                    description="等高距",
                )
            )
        if elevations:
            parameters.append(
                SceneParameter(
                    name="elevation_min",
                    value=min(elevations),
                    unit=_text(grid.get("unit"), 12) or "m",
                    description="最低高程",
                )
            )
            parameters.append(
                SceneParameter(
                    name="elevation_max",
                    value=max(elevations),
                    unit=_text(grid.get("unit"), 12) or "m",
                    description="最高高程",
                )
            )
        if mode == "terrain":
            exaggeration = _number(data.get("exaggeration"))
            if exaggeration is not None:
                parameters.append(
                    SceneParameter(
                        name="exaggeration",
                        value=exaggeration,
                        unit="×",
                        description="垂直夸大倍数",
                    )
                )
    if mode == "graticule":
        center = data.get("center") if isinstance(data.get("center"), list) else []
        if len(center) == 2:
            parameters.append(
                SceneParameter(name="center_lon", value=_number(center[0]), unit="°E", description="中心经度")
            )
            parameters.append(
                SceneParameter(name="center_lat", value=_number(center[1]), unit="°N", description="中心纬度")
            )

    interactions: list[SceneInteraction] = []
    if mode == "terrain":
        interactions = [
            SceneInteraction(id="rotate", kind="drag", target="v1", description="拖动旋转三维地形"),
            SceneInteraction(id="zoom", kind="zoom", target="v1", description="滚轮缩放"),
            SceneInteraction(id="pan", kind="drag", target="v1", description="右键平移"),
            SceneInteraction(id="exaggerate", kind="slider", target="exaggeration", description="调整垂直夸大"),
        ]
    elif mode == "contour":
        interactions = [
            SceneInteraction(id="read-elevation", kind="probe", target="v1", description="点击读取海拔"),
            SceneInteraction(id="section", kind="toggle", target="v1", description="查看剖面线"),
        ]
    elif mode == "graticule":
        interactions = [
            SceneInteraction(id="rotate-globe", kind="drag", target="v1", description="拖动旋转经纬网"),
        ]
    elif mode == "china":
        interactions = [
            SceneInteraction(id="inspect-map", kind="probe", target="v1", description="查看地点和路线"),
        ]

    model = {
        "mode": mode,
        "grid": grid,
        "markers": markers,
        "section": data.get("section") if isinstance(data.get("section"), dict) else None,
        "exaggeration": data.get("exaggeration") if mode == "terrain" else None,
        "show_contours": data.get("show_contours"),
        "elevation_count": len(grid.get("elevations") or []) if grid else 0,
    }
    return parameters, interactions, [], model


def _magnetism_scene_data(data: dict[str, Any]) -> tuple[
    list[SceneParameter], list[SceneInteraction], list[SceneCheck], dict[str, Any]
]:
    scene = _text(data.get("scene"), 24) or ""
    spec = {
        "straight_wire": (("current", "I", "A", "电流"),),
        "solenoid": (("current", "I", "A", "电流"), ("turns", "N", "匝", "线圈匝数")),
        "moving_rod": (
            ("B", "B", "T", "磁感应强度"),
            ("length", "L", "m", "导体棒有效长度"),
            ("speed", "v", "m/s", "运动速度"),
            ("resistance", "R", "Ω", "回路电阻"),
        ),
        "coil": (
            ("B", "B", "T", "磁感应强度"),
            ("area", "A", "m²", "线圈面积"),
            ("rate", "ΔB/Δt", "T/s", "磁感应强度变化率"),
            ("resistance", "R", "Ω", "回路电阻"),
            ("turns", "N", "匝", "线圈匝数"),
        ),
    }
    parameters: list[SceneParameter] = []
    for name, symbol, unit, description in spec.get(scene, ()):
        value = _number(data.get(name))
        if value is not None:
            parameters.append(
                SceneParameter(
                    name=name, symbol=symbol, value=int(value) if name == "turns" else value,
                    unit=unit, description=description,
                )
            )
    computed = data.get("computed") if isinstance(data.get("computed"), dict) else {}
    computed_meta = {
        "emf": ("emf", "E", "V", "感应电动势"),
        "current": ("current", "I", "A", "感应电流"),
        "force": ("force", "F", "N", "安培力"),
    }
    checks: list[SceneCheck] = []
    for key, (name, symbol, unit, description) in computed_meta.items():
        value = _number(computed.get(key))
        if value is None:
            continue
        parameters.append(
            SceneParameter(
                name=f"computed_{name}", symbol=symbol, value=value, unit=unit,
                description=f"{description}（计算结果）", computed=True,
            )
        )
        checks.append(
            SceneCheck(
                id=f"check-{name}",
                kind="numeric",
                prompt=f"计算{description} {symbol}",
                expected=value,
                unit=unit,
                tolerance=1e-6,
            )
        )
    interactions: list[SceneInteraction] = []
    if scene == "moving_rod":
        interactions = [
            SceneInteraction(id="play", kind="toggle", target="v1", description="播放或暂停导体棒运动"),
            SceneInteraction(id="field-direction", kind="toggle", target="field_direction", description="反转磁场方向"),
            SceneInteraction(id="velocity-direction", kind="toggle", target="velocity", description="反转运动方向"),
        ]
    elif scene == "coil":
        interactions = [
            SceneInteraction(id="trend", kind="toggle", target="trend", description="切换磁通量增减"),
        ]
    elif scene == "straight_wire":
        interactions = [
            SceneInteraction(id="current-direction", kind="toggle", target="wire_direction", description="切换电流方向"),
        ]
    elif scene == "solenoid":
        interactions = [
            SceneInteraction(id="coil-direction", kind="toggle", target="coil_direction", description="切换电流方向"),
        ]
    if scene in {"straight_wire", "bar_magnet", "solenoid"}:
        interactions.append(
            SceneInteraction(id="probe", kind="probe", target="v1", description="拖动探针读取磁感应强度")
        )
    model = {
        "scene": scene,
        "given": {
            key: data.get(key)
            for key in ("B", "length", "speed", "resistance", "current", "turns", "area", "rate")
            if data.get(key) is not None
        },
        "direction": {
            key: data.get(key)
            for key in ("field_direction", "velocity", "wire_direction", "coil_direction", "trend", "invert")
            if data.get(key) is not None
        },
        "computed": computed,
    }
    return parameters, interactions, checks, model


def _timeline_scene_data(data: dict[str, Any]) -> tuple[
    list[SceneParameter], list[SceneInteraction], list[SceneCheck], dict[str, Any], list[SceneStep]
]:
    events = data.get("events") if isinstance(data.get("events"), list) else []
    eras = data.get("eras") if isinstance(data.get("eras"), list) else []
    computed = data.get("computed") if isinstance(data.get("computed"), dict) else {}
    parameters: list[SceneParameter] = []
    min_year = _number(computed.get("min_year"))
    max_year = _number(computed.get("max_year"))
    if min_year is not None and max_year is not None:
        parameters.extend([
            SceneParameter(name="min_year", value=min_year, description="最早年份（负数表示公元前）"),
            SceneParameter(name="max_year", value=max_year, description="最晚年份"),
        ])
    parameters.append(SceneParameter(name="event_count", value=len(events), description="事件数量"))
    interactions = [
        SceneInteraction(id="select-event", kind="probe", target="v1", description="点击事件查看年代与说明"),
        SceneInteraction(id="scan-timeline", kind="timeline", target="v1", description="沿年代尺顺序查看"),
    ]
    model = {"orientation": data.get("orientation") or "horizontal", "events": events, "eras": eras, "computed": computed}
    steps: list[SceneStep] = []
    for index, event in enumerate(events[:200], 1):
        if not isinstance(event, dict):
            continue
        label = _text(event.get("label"), 120)
        if not label:
            continue
        start = event.get("start_year")
        end = event.get("end_year", start)
        year_text = f"{start}" if end == start else f"{start}–{end}"
        steps.append(SceneStep(id=f"s{index}", index=index, title=f"{label}（{year_text}）", body=_text(event.get("description"), 4000), visual_id="v1"))
    if not steps:
        steps = [SceneStep(id="s1", index=1, title="按时间顺序阅读事件", body="点击时间轴上的事件，观察年代、阶段与因果关系。", visual_id="v1")]
    return parameters, interactions, [], model, steps


def _molecule_scene_data(data: dict[str, Any]) -> tuple[
    list[SceneParameter], list[SceneInteraction], list[SceneCheck], dict[str, Any]
]:
    computed = data.get("computed") if isinstance(data.get("computed"), dict) else {}
    parameters: list[SceneParameter] = []
    formula = _text(data.get("formula"), 80)
    if formula:
        parameters.append(SceneParameter(name="formula", value=formula, description="化学式"))
    atom_count = _number(computed.get("atom_count"))
    if atom_count is not None:
        parameters.append(SceneParameter(name="atom_count", value=int(atom_count), description="原子数"))
    bond_count = _number(computed.get("bond_count"))
    if bond_count is not None:
        parameters.append(SceneParameter(name="bond_count", value=int(bond_count), description="化学键数"))
    style = _text(data.get("style"), 24) or "ball_stick"
    parameters.append(SceneParameter(name="style", value=style, description="显示样式"))
    interactions = [
        SceneInteraction(id="rotate", kind="drag", target="v1", description="拖动旋转分子"),
        SceneInteraction(id="zoom", kind="zoom", target="v1", description="滚轮缩放"),
        SceneInteraction(id="style", kind="toggle", target="v1", description="切换球棍/棍/空间填充"),
    ]
    model = {
        "name": _text(data.get("name"), 120),
        "formula": formula,
        "style": style,
        "format": data.get("format"),
        "computed": computed,
    }
    return parameters, interactions, [], model


def _mechanics_scene_data(data: dict[str, Any]) -> tuple[
    list[SceneParameter], list[SceneInteraction], list[SceneCheck], dict[str, Any]
]:
    given_meta = (
        ("v0", "v₀", "m/s", "初速度"),
        ("angle", "θ", "°", "抛射角"),
        ("height", "h", "m", "初始高度"),
        ("gravity", "g", "m/s²", "重力加速度"),
    )
    parameters: list[SceneParameter] = []
    for name, symbol, unit, description in given_meta:
        value = _number(data.get(name))
        if value is not None:
            parameters.append(SceneParameter(name=name, symbol=symbol, value=value, unit=unit, description=description))
    computed = data.get("computed") if isinstance(data.get("computed"), dict) else {}
    computed_meta = (
        ("flight_time", "t", "s", "飞行时间"),
        ("range", "x", "m", "水平射程"),
        ("max_height", "H", "m", "最大高度"),
        ("impact_speed", "v", "m/s", "落地速度"),
    )
    checks: list[SceneCheck] = []
    for key, symbol, unit, description in computed_meta:
        value = _number(computed.get(key))
        if value is None:
            continue
        parameters.append(SceneParameter(
            name=f"computed_{key}", symbol=symbol, value=value, unit=unit,
            description=f"{description}（计算结果）", computed=True,
        ))
        checks.append(SceneCheck(
            id=f"check-{key}", kind="numeric", prompt=f"计算{description} {symbol}",
            expected=value, unit=unit, tolerance=1e-6,
        ))
    interactions = [
        SceneInteraction(id="play", kind="toggle", target="v1", description="播放或暂停运动"),
        SceneInteraction(id="reset", kind="toggle", target="v1", description="重置动画"),
        SceneInteraction(id="adjust-v0", kind="slider", target="v0", description="调整初速度"),
        SceneInteraction(id="adjust-angle", kind="slider", target="angle", description="调整抛射角"),
        SceneInteraction(id="adjust-height", kind="slider", target="height", description="调整初始高度"),
        SceneInteraction(id="adjust-gravity", kind="slider", target="gravity", description="调整重力加速度"),
    ]
    model = {
        "scene": data.get("scene") or "projectile",
        "given": {key: data.get(key) for key in ("v0", "angle", "height", "gravity") if data.get(key) is not None},
        "computed": computed,
    }
    return parameters, interactions, checks, model


def _function_lab_scene_data(data: dict[str, Any]) -> tuple[
    list[SceneParameter], list[SceneInteraction], list[SceneCheck], dict[str, Any]
]:
    parameters: list[SceneParameter] = []
    for item in data.get("parameters") or []:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("name"), 8)
        value = _number(item.get("value"))
        if not name or value is None:
            continue
        parameters.append(SceneParameter(
            name=name,
            symbol=_text(item.get("symbol"), 16) or name,
            value=value,
            description=_text(item.get("description"), 240),
            min=_number(item.get("min")),
            max=_number(item.get("max")),
            step=_number(item.get("step")),
        ))
    interactions = [
        SceneInteraction(id="probe", kind="probe", target="v1", description="鼠标悬停读取函数值"),
        SceneInteraction(id="reset", kind="toggle", target="v1", description="重置参数"),
    ]
    for item in parameters:
        interactions.append(SceneInteraction(
            id=f"adjust-{item.name}", kind="slider", target=item.name,
            description=f"调整 {item.symbol or item.name}",
        ))
    computed = data.get("computed") if isinstance(data.get("computed"), dict) else {}
    probes = data.get("probes") if isinstance(data.get("probes"), list) else computed.get("probes")
    checks: list[SceneCheck] = []
    if isinstance(probes, list):
        for index, point in enumerate(probes[:8], 1):
            if not isinstance(point, dict):
                continue
            x = _number(point.get("x"))
            y = _number(point.get("y"))
            if x is None or y is None:
                continue
            checks.append(SceneCheck(
                id=f"check-point-{index}", kind="numeric",
                prompt=f"当 x={x:g} 时，函数值 y 是多少？",
                expected=y, tolerance=1e-4,
            ))
    model = {
        "expression": _text(data.get("expression"), 240),
        "xRange": data.get("xRange"),
        "yRange": data.get("yRange"),
        "xLabel": data.get("xLabel"),
        "yLabel": data.get("yLabel"),
        "defaults": {item.name: item.value for item in parameters},
        "computed": computed,
    }
    return parameters, interactions, checks, model


def scene_from_visualization(
    envelope: dict[str, Any],
    *,
    subject: str = "",
    grade_band: str = "",
    language: str = "zh",
    question: str = "",
) -> dict[str, Any]:
    """Build a TeachingScene document from a visualization envelope."""
    if not isinstance(envelope, dict):
        raise ValueError("visualization envelope must be a dict")
    render_type, data = _payload_dict(envelope)
    presentation = envelope.get("presentation") if isinstance(envelope.get("presentation"), dict) else {}
    title = (
        _text(presentation.get("title"), 160)
        or _text(data.get("title"), 160)
        or _text(render_type, 80)
        or "教学图示"
    )
    description = (
        _text(presentation.get("description"), 1200)
        or _text(data.get("caption"), 1200)
    )

    parameters: list[SceneParameter] = []
    interactions: list[SceneInteraction] = []
    checks: list[SceneCheck] = []
    model: dict[str, Any] = {}
    timeline_steps: list[SceneStep] | None = None
    scene_type = "visualization"
    if render_type == "geo-map":
        parameters, interactions, checks, model = _geo_map_scene_data(data)
    elif render_type == "magnetism":
        parameters, interactions, checks, model = _magnetism_scene_data(data)
    elif render_type == "timeline":
        parameters, interactions, checks, model, timeline_steps = _timeline_scene_data(data)
        scene_type = "timeline"
    elif render_type == "molecule":
        parameters, interactions, checks, model = _molecule_scene_data(data)
        scene_type = "molecule"
    elif render_type == "mechanics":
        parameters, interactions, checks, model = _mechanics_scene_data(data)
        scene_type = "simulation"
    elif render_type == "function-lab":
        parameters, interactions, checks, model = _function_lab_scene_data(data)
        scene_type = "function_lab"

    visual = SceneVisual(
        id="v1",
        component_id=render_type or "unknown",
        role="primary",
        title=title,
        payload=data,
    )
    steps = timeline_steps or [
        SceneStep(
            id="s1",
            index=1,
            title=title,
            body=description or "观察图示中的关键结构和标注，再对照讲解步骤。",
            visual_id=visual.id,
        )
    ]
    scene = TeachingScene(
        scene_id=f"vis-{render_type or 'scene'}-{_short_hash(data)}",
        source="visualize",
        scene_type=scene_type,
        title=title,
        subject=_text(subject, 40) or _subject_default(render_type),
        grade_band=_text(grade_band, 40),
        language=_text(language, 16) or "zh",
        summary=description,
        model=model,
        parameters=parameters,
        visuals=[visual],
        steps=steps,
        interactions=interactions,
        checks=checks,
        metadata={
            "question": _text(question, 1200),
            "envelope_schema_version": _text(envelope.get("schema_version"), 80),
            "render_type": render_type,
        },
    )
    return scene.to_dict()


def scene_from_lesson_plan(
    plan: dict[str, Any],
    *,
    title: str = "",
    subject: str = "",
    grade_band: str = "",
    language: str = "zh",
    summary: str = "",
    question: str = "",
    checkpoints: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a TeachingScene document from a video lesson plan artifact."""
    if not isinstance(plan, dict):
        raise ValueError("lesson plan must be a dict")
    raw_scenes = [item for item in (plan.get("scenes") or []) if isinstance(item, dict)]
    resolved_title = _text(title, 160) or _text(plan.get("title"), 160) or "视频课件"
    resolved_summary = _text(summary, 1200) or _text(plan.get("summary"), 1200)
    visuals: list[SceneVisual] = []
    steps: list[SceneStep] = []
    block_types: list[str] = []
    for index, scene in enumerate(raw_scenes, 1):
        scene_title = _text(scene.get("title"), 120) or f"第 {index} 幕"
        visual_id = f"v{index}"
        step_id = f"s{index}"
        types = [str(item) for item in (scene.get("block_types") or []) if str(item)]
        for item in types:
            if item not in block_types:
                block_types.append(item)
        visuals.append(
            SceneVisual(
                id=visual_id,
                component_id="video.lesson",
                role="video_scene",
                title=scene_title,
                payload={
                    "scene_id": _text(scene.get("scene_id"), 40),
                    "index": index,
                    "block_types": types,
                    "visual_blocks": scene.get("visual_blocks") or [],
                    "duration_s": _number(scene.get("duration_s")) or 0,
                },
            )
        )
        steps.append(
            SceneStep(
                id=step_id,
                index=index,
                title=scene_title,
                body=_text(scene.get("voiceover"), 4000),
                visual_id=visual_id,
                duration_s=_number(scene.get("duration_s")),
            )
        )

    interactions = [
        SceneInteraction(id="play", kind="video", target="video", description="播放或暂停课件"),
        SceneInteraction(id="seek", kind="timeline", target="video", description="拖动到任意场景"),
    ]
    checks: list[SceneCheck] = []
    for index, checkpoint in enumerate(checkpoints or [], 1):
        if not isinstance(checkpoint, dict):
            continue
        prompt = _text(checkpoint.get("question"), 600)
        options = [str(item) for item in (checkpoint.get("options") or []) if str(item)]
        if not prompt or not options:
            continue
        answer = checkpoint.get("answer")
        answer_index = int(answer) if isinstance(answer, (int, float)) and not isinstance(answer, bool) else None
        checks.append(
            SceneCheck(
                id=f"checkpoint-{index}",
                kind="choice",
                prompt=prompt,
                options=options[:8],
                answer=answer_index if answer_index is not None and 0 <= answer_index < len(options) else None,
                explanation=_text(checkpoint.get("explain"), 600),
                feedback=[str(item) for item in (checkpoint.get("option_feedback") or [])][:8],
            )
        )
        scene_index = checkpoint.get("scene_index")
        interactions.append(
            SceneInteraction(
                id=f"checkpoint-{index}",
                kind="checkpoint",
                target=f"s{int(scene_index) + 1}" if isinstance(scene_index, int) else "video",
                description="步骤理解检查",
            )
        )

    video = SceneVideo(
        plan_schema=_text(plan.get("schema"), 80),
        version=plan.get("version") if isinstance(plan.get("version"), int) else None,
        title=_text(plan.get("title"), 240),
        summary=_text(plan.get("summary"), 1200),
        scene_count=len(raw_scenes),
        total_duration_s=_number(plan.get("total_duration_s")) or 0,
        spec_sha256=_text(plan.get("spec_sha256"), 80),
        scenes=raw_scenes,
    )
    scene = TeachingScene(
        scene_id=f"lesson-{_short_hash(plan)}",
        source="video_lesson",
        scene_type="lesson",
        title=resolved_title,
        subject=_text(subject, 40),
        grade_band=_text(grade_band, 40),
        language=_text(language, 16) or "zh",
        summary=resolved_summary,
        model={
            "plan_schema": _text(plan.get("schema"), 80),
            "scene_count": len(raw_scenes),
            "total_duration_s": _number(plan.get("total_duration_s")) or 0,
            "block_types": block_types,
        },
        visuals=visuals,
        steps=steps,
        interactions=interactions,
        checks=checks,
        video=video,
        metadata={
            "question": _text(question, 1200),
            "spec_sha256": _text(plan.get("spec_sha256"), 80),
            "diagnostics": plan.get("diagnostics") if isinstance(plan.get("diagnostics"), list) else [],
        },
    )
    return scene.to_dict()


def write_teaching_scene(path: Path | str, scene: dict[str, Any]) -> Path:
    """Validate and write a scene JSON document, returning the written path."""
    validated = validate_teaching_scene(scene).to_dict()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(validated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


__all__ = [
    "TEACHING_SCENE_SCHEMA",
    "TEACHING_SCENE_VERSION",
    "SceneCheck",
    "SceneInteraction",
    "SceneParameter",
    "SceneStep",
    "SceneVideo",
    "SceneVisual",
    "TeachingScene",
    "scene_from_lesson_plan",
    "scene_from_visualization",
    "validate_teaching_scene",
    "write_teaching_scene",
]
