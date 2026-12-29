"""Subject × grade-band solve playbooks: files, rendering and prompt injection."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from deeptutor.capabilities.solve.subject_playbooks import (
    PLAYBOOK_BANDS,
    PLAYBOOK_SUBJECTS,
    load_subject_playbook,
    render_solve_playbook,
)
from deeptutor.services.teaching_policy import build_teaching_policy


@pytest.fixture(autouse=True)
def _fake_llm_config(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = SimpleNamespace(
        binding="openai",
        model="gpt-test",
        api_key="sk-test",
        base_url="https://example.test/v1",
        api_version=None,
    )
    monkeypatch.setattr("deeptutor.agents.loop.pipeline.get_llm_config", lambda: cfg)
    monkeypatch.setattr("deeptutor.agents.base_agent.get_llm_config", lambda: cfg)


def test_every_subject_and_band_has_localized_playbook_section() -> None:
    for language, limit in (("zh", 600), ("en", 900)):
        for subject in PLAYBOOK_SUBJECTS:
            for band in PLAYBOOK_BANDS:
                body = load_subject_playbook(subject, band, language)
                assert body.strip(), f"missing {language}/{subject}/{band}"
                assert len(body) <= limit, f"{language}/{subject}/{band} too long: {len(body)}"
                for forbidden in ("solve_plan", "geogebra", "read_skill", "**答案"):
                    assert forbidden not in body


def test_unknown_subject_band_and_missing_file_fail_open() -> None:
    assert load_subject_playbook("unknown-subject", "primary_low") == ""
    assert load_subject_playbook("math", "") == ""
    assert load_subject_playbook("math", "university") == ""

    general = build_teaching_policy("随便聊聊", overrides={"subject": "other"})
    assert render_solve_playbook(general, language="zh") == ""


def test_render_playbook_picks_grade_band_and_language() -> None:
    policy = build_teaching_policy(
        "计算：56+78", overrides={"subject": "math", "grade_band": "primary_low"}
    )
    zh = render_solve_playbook(policy, language="zh")
    assert "【学科与学段解题策略（系统自动判定，须遵守）】" in zh
    assert "学科：数学" in zh and "学段：小学低年级" in zh
    assert "学段语域" in zh
    assert "满十就写几进一" in zh
    assert "教材口径" in zh
    assert "以题面为准" in zh

    en = render_solve_playbook(policy, language="en")
    assert "[Subject & grade-band solving strategy" in en
    assert "Subject: Mathematics" in en
    assert "primary grades 1-2" in en
    assert "carry" in en.lower()

    senior_policy = build_teaching_policy(
        "计算：56+78", overrides={"subject": "math", "grade_band": "senior_high"}
    )
    senior = render_solve_playbook(senior_policy, language="zh")
    assert "满十就写几进一" not in senior
    assert "不要把小学逐位竖式" in senior


def test_render_playbook_has_no_fact_or_output_format_duplication() -> None:
    policy = build_teaching_policy(
        "质量为2kg的木块静止在斜面上，画出受力分析图",
        overrides={"subject": "physics", "grade_band": "junior"},
    )
    block = render_solve_playbook(policy, language="zh")
    assert "物理" in block
    assert "答案：" not in block
    assert "工具" not in block


def _deep_solve_context(subject: str, grade_band: str, question: str):
    from deeptutor.core.context import UnifiedContext

    return UnifiedContext(
        active_capability="deep_solve",
        user_message=question,
        metadata={"solve_mode": True, "solve_session_id": "playbook-test"},
        config_overrides={
            "k12_tutor": True,
            "subject": subject,
            "grade_band": grade_band,
        },
    )


def _build_prompt(context) -> str:
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline

    class FakeRegistry:
        def build_prompt_text(self, *_args, **_kwargs) -> str:
            return "- tool"

    import deeptutor.agents.loop.pipeline as pipeline_module

    original = pipeline_module.get_tool_registry
    pipeline_module.get_tool_registry = lambda: FakeRegistry()
    try:
        return AgenticChatPipeline(language="zh")._build_system_prompt([], context)
    finally:
        pipeline_module.get_tool_registry = original


def test_deep_solve_prompt_injects_primary_math_playbook() -> None:
    prompt = _build_prompt(_deep_solve_context("math", "primary_low", "计算：56+78"))
    assert "## subject_playbook" in prompt
    assert "满十就写几进一" in prompt
    assert "小学低年级" in prompt
    # Lean solve (no tools) still receives the playbook.
    assert "deep_solve" in prompt


def test_deep_solve_prompt_adapts_to_senior_band() -> None:
    prompt = _build_prompt(_deep_solve_context("math", "senior_high", "计算：56+78"))
    assert "## subject_playbook" in prompt
    assert "满十就写几进一" not in prompt
    assert "不要把小学逐位竖式" in prompt


def test_explicit_subject_overrides_question_inference() -> None:
    prompt = _build_prompt(_deep_solve_context("physics", "junior", "计算：56+78"))
    assert "## subject_playbook" in prompt
    assert "学科：物理" in prompt


def test_playbook_injection_can_be_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    import deeptutor.services.feature_flags as flags

    monkeypatch.setattr(flags, "feature_enabled", lambda _name, *_a, **_k: False)
    prompt = _build_prompt(_deep_solve_context("math", "primary_low", "计算：56+78"))
    assert "## subject_playbook" not in prompt


def test_capability_configs_accept_subject_and_grade_band() -> None:
    from pydantic import ValidationError

    from deeptutor.runtime.request_contracts import (
        DeepSolveRequestConfig,
        VideoLessonRequestConfig,
        VisualizeRequestConfig,
    )

    for model in (DeepSolveRequestConfig, VisualizeRequestConfig, VideoLessonRequestConfig):
        cfg = model(subject="math", grade_band="primary_low")
        assert cfg.subject == "math"
        assert cfg.grade_band == "primary_low"
    with pytest.raises(ValidationError):
        DeepSolveRequestConfig(unknown_option=True)
    with pytest.raises(ValidationError):
        DeepSolveRequestConfig(subject="x" * 40)
