"""Validated request config for the math animator capability."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class MathAnimatorRequestConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 跨能力通用字段（对齐 EmptyConfig）：k12_tutor 是学生辅导纪律开关，
    # child_id 是多档案家庭下的当前孩子 id。前端每轮都会注入，若这里不声明
    # 会在 validate 时被 extra=forbid 拒绝（2026-12-02 动画再讲走 math_animator 暴露）。
    k12_tutor: bool = False
    child_id: str = ""

    output_mode: Literal["video", "image"] = "video"
    quality: Literal["low", "medium", "high"] = "medium"
    style_hint: str = Field(default="", max_length=500)
    enable_visual_review: bool = Field(
        default=False,
        description="Inspect rendered frames and repair visual issues. Adds model calls and render time.",
    )


def validate_math_animator_request_config(
    raw_config: dict[str, Any] | None,
) -> MathAnimatorRequestConfig:
    if raw_config is None:
        return MathAnimatorRequestConfig()
    if not isinstance(raw_config, dict):
        raise ValueError("Math animator config must be an object.")
    try:
        return MathAnimatorRequestConfig.model_validate(raw_config)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        raise ValueError(f"Invalid math animator config: {details}") from exc


__all__ = [
    "MathAnimatorRequestConfig",
    "validate_math_animator_request_config",
]
