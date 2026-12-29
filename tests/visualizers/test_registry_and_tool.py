from __future__ import annotations

import json
from pathlib import Path
import zipfile

import pytest

from deeptutor.core.context import UnifiedContext
from deeptutor.visualizers.protocol import VISUALIZATION_RESULT_KEY
from deeptutor.visualizers.registry import VisualizerRegistry
from deeptutor.visualizers.store import VisualizerStore, VisualizerStoreError
from deeptutor.visualizers.tool import SubmitVisualizationTool


def _registry(tmp_path: Path) -> VisualizerRegistry:
    return VisualizerRegistry(
        store=VisualizerStore(
            root=tmp_path / "visualizers",
            state_file=tmp_path / "settings" / "visualizers.json",
        )
    )


def _plugin_zip(path: Path, *, visualizer_id: str = "number_line") -> Path:
    manifest = {
        "id": visualizer_id,
        "version": "1.2.0",
        "display_name": "Number Line",
        "description": "Interactive number-line renderer.",
        "render_target": "iframe",
        "renderer_entry": "index.html",
        "payload_format": "application/json",
        "payload_kind": "json",
        "payload_schema": {
            "type": "object",
            "required": ["min", "max", "points"],
            "properties": {
                "min": {"type": "number"},
                "max": {"type": "number"},
                "points": {"type": "array", "items": {"type": "number"}},
            },
            "additionalProperties": False,
        },
        "prompt": "Return strict JSON containing min, max and points.",
    }
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("visualizer.json", json.dumps(manifest))
        archive.writestr(
            "index.html",
            "<script>addEventListener('message', event => document.body.textContent = JSON.stringify(event.data.payload))</script>",
        )
    return path


def test_registry_lifecycle_for_bundled_and_imported_types(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The picker now auto-detects a shipped TeX toolchain; pin the override so
    # this lifecycle test is identical on dev checkouts and portable builds.
    monkeypatch.setenv("DEEPTUTOR_ENABLE_LATEX_VISUALIZERS", "0")
    registry = _registry(tmp_path)
    assert registry.get("svg") is not None
    # GeoGebra ships provisioned: the config panel no longer offers an install
    # button, so a type the product wants must be usable on the first launch.
    assert registry.get("geogebra") is not None
    # Explicit operator override `0` keeps the LaTeX-backed types hidden even
    # when a TinyTeX distribution happens to be installed on this machine.
    assert registry.get("manim_video", require_enabled=False) is None
    assert registry.get("manim_image", require_enabled=False) is None

    registry.set_enabled("geogebra", False)
    assert registry.get("geogebra") is None
    assert registry.get("geogebra", require_enabled=False) is not None
    registry.set_enabled("geogebra", True)
    assert registry.get("geogebra") is not None
    registry.uninstall("geogebra")
    assert registry.get("geogebra", require_enabled=False) is None


def test_latex_visualizers_follow_operator_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicit `1` must force the Manim types in, regardless of TeX."""
    monkeypatch.setenv("DEEPTUTOR_ENABLE_LATEX_VISUALIZERS", "1")
    registry = _registry(tmp_path)
    assert registry.get("manim_video", require_enabled=False) is not None
    assert registry.get("manim_image", require_enabled=False) is not None


def test_latex_visualizers_auto_detect_shipped_tex(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No override: the shipped TinyTeX decides whether Manim is offered."""
    from deeptutor.visualizers import policy

    monkeypatch.delenv("DEEPTUTOR_ENABLE_LATEX_VISUALIZERS", raising=False)
    monkeypatch.setattr(policy, "_tex_toolchain_available", lambda: True)
    assert policy.latex_visualizers_enabled() is True
    assert _registry(tmp_path).get("manim_video", require_enabled=False) is not None

    monkeypatch.setattr(policy, "_tex_toolchain_available", lambda: False)
    assert policy.latex_visualizers_enabled() is False
    assert _registry(tmp_path).get("manim_video", require_enabled=False) is None


def test_imported_visualizer_validates_payload_schema(tmp_path: Path) -> None:
    # User-package import is server-only now, but the internal install path
    # still has to honour a declared payload JSON Schema.
    registry = _registry(tmp_path)
    plugin = registry.install_archive(_plugin_zip(tmp_path / "number-line.zip"))
    assert plugin.origin == "user"
    assert registry.asset_path("number_line", "index.html").is_file()
    ok, _, error = plugin.validate_payload('{"min":0,"max":10}')
    assert ok is False
    assert "schema violation" in error
    ok, data, error = plugin.validate_payload('{"min":0,"max":10,"points":[2,5,8]}')
    assert ok is True, error
    assert data["points"] == [2, 5, 8]
    assert "Payload JSON Schema" in registry.prompt_catalog("number_line")
    registry.uninstall("number_line")
    assert registry.get("number_line", require_enabled=False) is None


def test_lifecycle_mutators_accept_mixed_case_ids(tmp_path: Path) -> None:
    # ``get`` normalizes the id (strip + lower) but the lifecycle mutators keyed
    # the catalog with the raw id, so a valid id in a different case was rejected
    # as "not installed"/"not found" even though ``get`` accepts it.
    registry = _registry(tmp_path)
    assert registry.get("geogebra") is not None

    registry.set_enabled("GeoGebra", False)
    assert registry.get("geogebra") is None
    assert registry.get("geogebra", require_enabled=False) is not None

    registry.uninstall("GeoGebra")
    assert registry.get("geogebra", require_enabled=False) is None


def test_import_rejects_reserved_id_and_path_traversal(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    with pytest.raises(VisualizerStoreError, match="reserved"):
        registry.install_archive(_plugin_zip(tmp_path / "reserved.zip", visualizer_id="svg"))

    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("../visualizer.json", "{}")
    with pytest.raises(VisualizerStoreError, match="illegal package path"):
        registry.install_archive(bad)


def test_core_visualizer_quality_gates(tmp_path: Path) -> None:
    registry = _registry(tmp_path)

    chart = registry.get("chartjs")
    assert chart is not None
    ok, _, error = chart.validate_payload('{"type":"line","data":{}}')
    assert ok is False
    assert "datasets" in error
    ok, data, error = chart.validate_payload(
        json.dumps(
            {
                "type": "line",
                "data": {
                    "labels": ["Week 1", "Week 2"],
                    "datasets": [{"label": "Recall", "data": [0.6, 0.8]}],
                },
                "options": {"responsive": True},
            }
        )
    )
    assert ok is True, error
    assert data["data"]["datasets"][0]["label"] == "Recall"

    mindmap = registry.get("mindmap")
    assert mindmap is not None
    assert mindmap.manifest.core is True
    assert mindmap.manifest.native_renderer == "mermaid"
    assert mindmap.manifest.payload_format == "text/vnd.mermaid"
    ok, _, error = mindmap.validate_payload("mindmap\n  Root")
    assert ok is False
    assert "child branch" in error
    ok, data, error = mindmap.validate_payload(
        "mindmap\n  Root((Learning))\n    Memory\n      Recall"
    )
    assert ok is True, error
    assert data.startswith("mindmap\n  Root((Learning))")

    html = registry.get("html")
    assert html is not None
    ok, _, error = html.validate_payload("<div>Not a complete lab</div>")
    assert ok is False
    assert "complete document" in error
    ok, _, error = html.validate_payload(
        '<!doctype html><html><head><meta name="viewport" content="width=device-width">'
        '</head><body><label>Value <input></label><button id="reset">Reset</button>'
        "<script>document.querySelector('#reset').onclick=()=>{};</script></body></html>"
    )
    assert ok is True, error


def test_visualize_request_contract_accepts_mindmap() -> None:
    from deeptutor.runtime.request_contracts import validate_visualize_request_config

    config = validate_visualize_request_config({"render_mode": "mindmap"})

    assert config.render_mode == "mindmap"


@pytest.mark.asyncio
async def test_submit_tool_validates_and_commits_geogebra_envelope(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    registry.install_bundled("geogebra")
    context = UnifiedContext(user_message="Construct a perpendicular bisector")
    tool = SubmitVisualizationTool()

    invalid = await tool.execute(
        _visualize_context=context,
        _visualizer_registry=registry,
        _requested_visualizer="geogebra",
        visualizer="geogebra",
        payload='{"app_name":"geometry","commands":["A=(0,0)"]}',
    )
    assert invalid.success is False
    assert "at least two" in invalid.content

    missing_view = await tool.execute(
        _visualize_context=context,
        _visualizer_registry=registry,
        _requested_visualizer="geogebra",
        visualizer="geogebra",
        payload=json.dumps({"app_name": "geometry", "commands": ["A=(0,0)", "B=(4,0)"]}),
    )
    assert missing_view.success is False
    assert "coordinate bounds is required" in missing_view.content

    accepted = await tool.execute(
        _visualize_context=context,
        _visualizer_registry=registry,
        _requested_visualizer="geogebra",
        visualizer="geogebra",
        payload=json.dumps(
            {
                "app_name": "geometry",
                "commands": [
                    "A=(0,0)",
                    "B=(4,0)",
                    "s=Segment(A,B)",
                    "SetLabelMode(s,1)",
                ],
                "view": {"x_min": -2, "x_max": 6, "y_min": -3, "y_max": 3},
            }
        ),
        title="Perpendicular bisector",
        description="Drag A or B to explore the construction.",
        alt_text="A segment with two draggable endpoints.",
    )
    assert accepted.success is True
    envelope = context.metadata[VISUALIZATION_RESULT_KEY]
    assert envelope["renderer"]["native_renderer"] == "geogebra"
    # The validator canonicalizes English command calls to GeoGebra's bracket
    # syntax before the frontend ever receives them.
    assert envelope["payload"]["data"]["commands"][-2:] == [
        "s=Segment[A,B]",
        "SetLabelMode[s,1]",
    ]


@pytest.mark.asyncio
async def test_submit_tool_attaches_unified_teaching_scene(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    context = UnifiedContext(
        user_message="判断鞍部并画出剖面线",
        config_overrides={"subject": "geography", "grade_band": "senior_high"},
    )
    tool = SubmitVisualizationTool()
    accepted = await tool.execute(
        _visualize_context=context,
        _visualizer_registry=registry,
        _requested_visualizer="geo-map",
        visualizer="geo-map",
        payload=json.dumps({
            "kind": "geo-map",
            "mode": "terrain",
            "title": "三维地形块",
            "grid": {
                "elevations": [[100, 200, 300], [150, 250, 350], [120, 220, 320]],
                "interval": 50,
                "unit": "m",
            },
            "exaggeration": 1.8,
        }),
        title="三维地形块",
        description="鞍部示意",
    )
    assert accepted.success is True
    envelope = context.metadata[VISUALIZATION_RESULT_KEY]
    scene = envelope["teaching_scene"]
    assert scene["schema_version"] == "linkey.teachingScene/v1"
    assert scene["source"] == "visualize"
    assert scene["subject"] == "geography"
    assert scene["grade_band"] == "senior_high"
    assert scene["visuals"][0]["component_id"] == "geo-map"
    assert any(item["kind"] == "slider" for item in scene["interactions"])


# --- Per-user packages are not a supported state any more -----------------
#
# The catalog is provisioned by the product: the runtime zip import is gone and
# the panel offers no install/uninstall controls. A package left in the per-user
# root predates that change and would keep running its own JavaScript inside the
# renderer, so loading the registry deletes it instead of showing it.


def _plant_user_package(root: Path, visualizer_id: str) -> Path:
    package = root / visualizer_id
    package.mkdir(parents=True)
    (package / "visualizer.json").write_text(
        json.dumps(
            {
                "id": visualizer_id,
                "display_name": "Legacy Tiles",
                "description": "Imported before runtime imports were removed.",
                "render_target": "iframe",
                "renderer_entry": "index.html",
                "payload_format": "application/json",
                "payload_kind": "json",
                "prompt": "Return JSON.",
            }
        ),
        encoding="utf-8",
    )
    (package / "index.html").write_text("<!doctype html><title>old</title>", encoding="utf-8")
    return package


def test_registry_purges_per_user_packages_left_on_disk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEEPTUTOR_ALLOW_VISUALIZER_IMPORT", raising=False)
    root = tmp_path / "visualizers"
    state_file = tmp_path / "settings" / "visualizers.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text(
        json.dumps({"installed": ["legacy_tiles"], "disabled": [], "uninstalled": []}),
        encoding="utf-8",
    )
    package = _plant_user_package(root, "legacy_tiles")

    registry = VisualizerRegistry(store=VisualizerStore(root=root, state_file=state_file))

    assert not package.exists()
    assert "legacy_tiles" not in [item["id"] for item in registry.public_catalog()]
    assert "legacy_tiles" not in json.loads(state_file.read_text(encoding="utf-8"))["installed"]


def test_registry_keeps_per_user_packages_when_an_operator_opted_in(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEEPTUTOR_ALLOW_VISUALIZER_IMPORT", "1")
    root = tmp_path / "visualizers"
    package = _plant_user_package(root, "legacy_tiles")

    registry = VisualizerRegistry(
        store=VisualizerStore(root=root, state_file=tmp_path / "settings" / "visualizers.json")
    )

    assert package.exists()
    assert "legacy_tiles" in [item["id"] for item in registry.public_catalog()]


def test_svg_answer_summary_extracts_the_answer_line() -> None:
    from deeptutor.visualizers.tool import _svg_answer_summary

    svg = (
        "<svg><desc>过程里先算成 20°</desc>"
        "<text>答案：C 70°</text>"
        "<text>答案：D 80°</text></svg>"
    )
    assert _svg_answer_summary(svg) == "答案：D 80°"
    assert _svg_answer_summary("<svg><text>只有过程</text></svg>") == ""
