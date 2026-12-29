"""Visualize generation must not spend its whole token budget on thinking."""

from __future__ import annotations

from deeptutor.agents.visualize.capability import (
    _views3d_transcription_model,
    _visualize_reasoning_effort,
)
from deeptutor.services.config import model_catalog


def test_volcengine_disables_thinking_by_default() -> None:
    assert _visualize_reasoning_effort("volcengine", "") == "none"
    assert _visualize_reasoning_effort("volcengine_agent_plan", "") == "none"


def test_deepseek_and_byteplus_disable_thinking_by_default() -> None:
    assert _visualize_reasoning_effort("deepseek", "") == "none"
    assert _visualize_reasoning_effort("byteplus", "") == "none"


def test_unknown_binding_keeps_low_to_avoid_rejected_none() -> None:
    assert _visualize_reasoning_effort("openai", "") == "low"
    assert _visualize_reasoning_effort("custom", "") == "low"


def test_explicit_user_effort_wins() -> None:
    assert _visualize_reasoning_effort("volcengine", "high") == "high"
    assert _visualize_reasoning_effort("openai", "medium") == "medium"


class _FakeCatalog:
    def __init__(self, models: list[dict]) -> None:
        self._catalog = {
            "services": {
                "llm": {
                    "active_profile_id": "plan",
                    "profiles": [{"id": "plan", "models": models}],
                }
            }
        }

    def load(self) -> dict:
        return self._catalog


def _patch_catalog(monkeypatch, models: list[dict]) -> None:
    monkeypatch.setattr(
        model_catalog, "get_model_catalog_service", lambda: _FakeCatalog(models)
    )


def test_views3d_prefers_doubao_vision(monkeypatch) -> None:
    _patch_catalog(monkeypatch, [
        {"model": "deepseek-v4.1-flash", "capabilities": {"vision": True}},
        {"model": "doubao-seed-2.1-pro", "capabilities": {"vision": True}},
    ])
    assert _views3d_transcription_model() == "doubao-seed-2.1-pro"


def test_views3d_falls_back_to_kimi_then_any_vision(monkeypatch) -> None:
    _patch_catalog(monkeypatch, [
        {"model": "deepseek-v4.1-flash", "capabilities": {"vision": True}},
        {"model": "kimi-k3.1-pro", "capabilities": {"vision": True}},
    ])
    assert _views3d_transcription_model() == "kimi-k3.1-pro"

    _patch_catalog(monkeypatch, [
        {"model": "glm-5.3", "capabilities": {"vision": False}},
        {"model": "some-vision", "capabilities": {"vision": True}},
    ])
    assert _views3d_transcription_model() == "some-vision"


def test_views3d_returns_empty_without_a_vision_model(monkeypatch) -> None:
    _patch_catalog(monkeypatch, [{"model": "glm-5.3", "capabilities": {"vision": False}}])
    assert _views3d_transcription_model() == ""
