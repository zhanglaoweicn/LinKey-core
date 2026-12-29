"""GeoGebra runtime failures can be sent back to the visualizer for repair."""

from __future__ import annotations

import pytest

import deeptutor.visualizers.loop_capability as loop_capability
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.request_contracts import validate_visualize_request_config
from deeptutor.visualizers.protocol import (
    PREVIOUS_ERRORS_KEY,
    REQUESTED_VISUALIZER_KEY,
    ROUTE_HINT_KEY,
    VISUALIZE_MODE_KEY,
)


class _Registry:
    def prompt_catalog(self, requested: str) -> str:
        return f"CATALOG:{requested}"


def test_visualize_config_accepts_previous_errors() -> None:
    config = validate_visualize_request_config(
        {
            "render_mode": "geogebra",
            "previous_errors": "Unknown command SetLabelMode\nA is undefined",
        }
    )
    assert config.previous_errors == "Unknown command SetLabelMode\nA is undefined"


def test_visualize_config_rejects_oversized_previous_errors() -> None:
    with pytest.raises(ValueError, match="previous_errors"):
        validate_visualize_request_config(
            {"render_mode": "geogebra", "previous_errors": "x" * 2001}
        )


def test_system_block_injects_runtime_errors_for_repair(monkeypatch) -> None:
    monkeypatch.setattr(
        loop_capability, "get_visualizer_registry", lambda: _Registry()
    )
    context = UnifiedContext(user_message="draw a parabola")
    context.metadata[VISUALIZE_MODE_KEY] = True
    context.metadata[REQUESTED_VISUALIZER_KEY] = "geogebra"
    context.metadata[PREVIOUS_ERRORS_KEY] = "Unknown command SetLabelMode"

    block = loop_capability.VisualizationLoopCapability().system_block(
        context, language="zh", prompts={}
    )

    assert block is not None
    assert "Unknown command SetLabelMode" in block.content
    assert "CATALOG:geogebra" in block.content
    assert block.content.index("Unknown command SetLabelMode") < block.content.index(
        "CATALOG:geogebra"
    )


def test_system_block_omits_feedback_without_previous_errors(monkeypatch) -> None:
    monkeypatch.setattr(
        loop_capability, "get_visualizer_registry", lambda: _Registry()
    )
    context = UnifiedContext(user_message="draw a parabola")
    context.metadata[VISUALIZE_MODE_KEY] = True
    context.metadata[REQUESTED_VISUALIZER_KEY] = "geogebra"

    block = loop_capability.VisualizationLoopCapability().system_block(
        context, language="zh", prompts={}
    )

    assert block is not None
    assert "上次执行错误" not in block.content


def test_system_block_injects_question_type_route_hint_for_auto(monkeypatch) -> None:
    monkeypatch.setattr(
        loop_capability, "get_visualizer_registry", lambda: _Registry()
    )
    context = UnifiedContext(user_message="下列说法正确的是哪一个概念？")
    context.metadata[VISUALIZE_MODE_KEY] = True
    context.metadata[REQUESTED_VISUALIZER_KEY] = "auto"
    context.metadata[ROUTE_HINT_KEY] = "【本题题型路由提示】题型判断：选择题"

    block = loop_capability.VisualizationLoopCapability().system_block(
        context, language="zh", prompts={}
    )

    assert block is not None
    assert "【本题题型路由提示】" in block.content
    assert "CATALOG:auto" in block.content
    assert block.content.index("【本题题型路由提示】") < block.content.index("CATALOG:auto")
