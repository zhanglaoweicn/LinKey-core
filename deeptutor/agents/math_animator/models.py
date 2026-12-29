"""Shared data models for the math animator pipeline."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ConceptAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")

    learning_goal: str = ""
    math_focus: list[str] = Field(default_factory=list)
    visual_targets: list[str] = Field(default_factory=list)
    narrative_steps: list[str] = Field(default_factory=list)
    reference_usage: str = ""
    output_intent: str = ""
    # 2026-12-15：借鉴“反向知识树/课程规划”的轻量字段。
    # 仅作为提示词/设计上下文，不改变现有模板的 3–5 beat 结构。
    prerequisite_check: list[str] = Field(default_factory=list)
    scope_boundaries: list[str] = Field(default_factory=list)
    common_misreading: list[str] = Field(default_factory=list)


class AnimationStep(BaseModel):
    """One beat of the generated animation (2026-12-08).

    Code generation no longer asks a reasoning model to write a whole Manim
    script: it returns these few fields instead and the fixed template builds
    the scene. Keeps output small enough to finish inside the animation budget.
    """

    model_config = ConfigDict(extra="ignore")

    headline: str = ""
    formula: str = ""
    note: str = ""


class SceneDesign(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = ""
    steps: list[AnimationStep] = Field(default_factory=list)
    scene_outline: list[str] = Field(default_factory=list)
    visual_style: str = ""
    animation_notes: list[str] = Field(default_factory=list)
    image_plan: list[str] = Field(default_factory=list)
    code_constraints: list[str] = Field(default_factory=list)


class GeneratedCode(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = ""
    rationale: str = ""
    # 由固定模板生成（确定性布局）还是推理模型自由写的脚本。模板场景不过
    # 修复循环，见 pipeline.run_render。
    is_template: bool = False


class SummaryPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary_text: str = ""
    user_request: str = ""
    generated_output: str = ""
    key_points: list[str] = Field(default_factory=list)


class RenderedArtifact(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: str
    url: str
    filename: str
    content_type: str = ""
    label: str = ""
    relative_path: str = ""


class RetryAttempt(BaseModel):
    model_config = ConfigDict(extra="ignore")

    attempt: int
    error: str


class VisualReviewImprovement(BaseModel):
    """One structured visual-review defect for targeted repair.

    Optional and additive: newer reviewers fill it; older payloads keep the
    original ``issues`` / ``suggested_fix`` fields only.
    """

    model_config = ConfigDict(extra="ignore")

    problem: str = ""
    object_affected: str = ""
    line_number: int | None = None
    suggested_change: str = ""
    severity: str = ""


class VisualReviewResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    passed: bool = True
    summary: str = ""
    issues: list[str] = Field(default_factory=list)
    suggested_fix: str = ""
    reviewed_frames: int = 0
    improvements: list[VisualReviewImprovement] = Field(default_factory=list)


class RenderResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    output_mode: str
    artifacts: list[RenderedArtifact] = Field(default_factory=list)
    public_code_path: str = ""
    source_code_path: str = ""
    quality: str = ""
    retry_attempts: int = 0
    retry_history: list[RetryAttempt] = Field(default_factory=list)
    visual_review: VisualReviewResult | None = None
    workspace_items: list[dict] = Field(default_factory=list)


__all__ = [
    "ConceptAnalysis",
    "GeneratedCode",
    "RenderResult",
    "RenderedArtifact",
    "RetryAttempt",
    "SceneDesign",
    "SummaryPayload",
    "VisualReviewImprovement",
    "VisualReviewResult",
]
