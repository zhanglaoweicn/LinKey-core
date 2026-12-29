"""Deterministic KG v2 consistency checks for video lessons.

Runs after lesson-spec validation alongside content_check. Conservative by
design (failure-open):

- uses only reviewed curriculum-graph edges (``KG_V2_ENABLED`` gate; reviewed
  edges + hard/soft strength) through ``deeptutor.services.curriculum_context``;
- checks that hard prerequisites appear in the lesson text (warning by default;
  error only when ``KG_LESSON_GATE_STRICT=1``);
- checks that reviewed experiments are referenced when the lesson talks about
  experiments (warning by default);
- never invents content and never relies on network access.
"""

from __future__ import annotations

from .diagnostics import diag as _diag
from .spec_strings import flatten_spec_text as spec_text

import os
from typing import Any

from deeptutor.services import curriculum_context


def _env_strict() -> bool:
    return os.environ.get("KG_LESSON_GATE_STRICT", "0").strip() in {"1", "true", "True", "yes"}


def enabled() -> bool:
    return os.environ.get("KG_LESSON_GATE_ENABLED", "1").strip() not in {"0", "false", "False", "no"}


def check_kg_consistency(
    spec: dict[str, Any],
    *,
    card_id: str | None = None,
    question: str = "",
    home: str | os.PathLike | None = None,
) -> list[dict[str, str]]:
    if not isinstance(spec, dict) or not enabled() or not card_id:
        return []
    cid = str(card_id or "").strip()
    if not cid:
        return []
    try:
        ctx = curriculum_context.related_context(cid, home=home)
    except Exception:  # noqa: BLE001 — checks never block generation
        return []
    prereqs = ctx.get("prerequisites") or []
    experiments = ctx.get("experiments") or []
    if not prereqs and not experiments:
        return []
    text = spec_text(spec)
    # A term supplied by the student is not evidence of coverage by the lesson.
    compact = "".join(text.split())
    severity = "error" if _env_strict() else "warning"
    diagnostics: list[dict[str, str]] = []

    # 1) hard prerequisites should be briefly reviewed in the lesson
    for item in prereqs[:4]:
        if str(item.get("strength") or "") != "hard":
            continue
        name = str(item.get("name") or "").strip()
        if len(name) < 2:
            continue
        # tolerate partial coverage by comparing name and a 4-char core
        core = "".join(name.split())
        mentioned = core in compact
        if not mentioned and len(core) > 4:
            mentioned = core[:4] in compact
        if not mentioned:
            diagnostics.append(_diag(
                severity,
                "kg-prerequisite-missing",
                "scenes",
                f"课程图谱中「{name}」是本课的先修知识（hard），课稿未提及；"
                "如学生已掌握可忽略，否则建议在开场回顾中点出。",
            ))

    # 2) if the lesson talks about experiments, mention at least one reviewed experiment
    if experiments and "实验" in text:
        exp_names = [
            "".join(str(e.get("name") or "").split())
            for e in experiments
            if str(e.get("name") or "").strip()
        ]
        if exp_names and not any(name and name in compact for name in exp_names):
            names = "、".join(str(e.get("name") or "") for e in experiments[:3])
            diagnostics.append(_diag(
                severity,
                "kg-experiment-missing",
                "scenes",
                f"课稿提到实验但未引用已审核的相关实验（{names}）；"
                "请核对实验名称或补充对应实验说明。",
            ))
    return diagnostics


__all__ = ["check_kg_consistency", "spec_text", "enabled"]
