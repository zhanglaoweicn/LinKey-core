"""Physics process checks beyond unit dimensions.

Physics is not algebra: a correct-looking final number can come from a wrong
force assumption, a skipped stage, or an unchecked critical state. This module
is a cheap deterministic second pair of eyes for solution verification:

- stage segmentation: multi-stage question vs solution that never marks stages;
- force analysis: force-bearing question vs solution with no force reasoning;
- critical state: 恰好/临界/最大/最小/脱离/共速 questions vs no condition check;
- simple motion numeric consistency: if the solution assigns exactly one value
  each to v0/a/t/v (or x) and motion is linear, check v=v0+at and
  x=v0t+½at² for contradictions.

It is deliberately conservative: missing data returns ``skip``, not a guessed
failure; only a concrete numeric contradiction is a hard ``fail``.
"""

from __future__ import annotations

import re
from typing import Any

_STAGE_WORDS = re.compile(
    r"先|然后|接着|最后|后|撤去|剪断|碰撞|滑上|滑下|进入|离开|脱离|抛出|下落|"
    r"落到|相遇|共速|阶段|第[一二三123]段|过程[一二三123]|之后|此后|再"
)
_FORCE_Q = re.compile(
    r"受力|摩擦力|光滑|粗糙|拉力|推力|重力|支持力|压力|浮力|弹力|合力|"
    r"平衡|斜面|弹簧|滑轮|杠杆|电场力|磁场力|安培力|洛伦兹力"
)
_FORCE_S = re.compile(
    r"受力|重力|支持力|摩擦力|拉力|推力|浮力|弹力|合力|平衡|牛顿|"
    r"F\s*[=＝]|ma|分力|正交分解|沿.{0,6}方向|垂直.{0,6}方向"
)
_CRITICAL_Q = re.compile(
    r"临界|恰好|刚好|最大|最小|至少|最多|脱离|共速|速度相等|相对静止|"
    r"不打滑|滑离|穿过|碰撞|相遇|追及|最高点|绳|杆|刚好不|恰好不"
)
_CRITICAL_S = re.compile(
    r"临界|恰好|刚好|最大|最小|至少|最多|脱离|共速|速度相等|相对静止|"
    r"不打滑|滑离|穿过|碰撞|相遇|追及|最高点|取等|等于零|为零|条件"
)
_LINEAR_MOTION = re.compile(r"直线|匀加速|匀减速|匀变速")
_ASSIGN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(v_?0|v|a|t|x|s)\s*[=＝]\s*(-?\d+(?:\.\d+)?)"
)


def _norm_var(token: str) -> str:
    token = token.lower().replace("_", "")
    if token in {"s"}:
        return "x"
    if token == "v0":
        return "v0"
    return token


def parse_motion_assignments(text: str) -> dict[str, list[float]]:
    values: dict[str, list[float]] = {}
    for match in _ASSIGN_RE.finditer(str(text or "")):
        var = _norm_var(match.group(1))
        try:
            value = float(match.group(2))
        except ValueError:
            continue
        bucket = values.setdefault(var, [])
        if not any(abs(value - old) < 1e-9 for old in bucket):
            bucket.append(value)
    return values


def _unique_value(values: dict[str, list[float]], key: str) -> float | None:
    bucket = values.get(key) or []
    if len(bucket) != 1:
        return None
    return bucket[0]


def _motion_contradictions(text: str, *, context: str = "") -> list[dict[str, Any]]:
    """Return explicit formula-vs-assignment contradictions (conservative)."""
    raw = str(text or "")
    if not _LINEAR_MOTION.search(f"{context} {raw}"):
        return []
    values = parse_motion_assignments(raw)
    v0 = _unique_value(values, "v0")
    v = _unique_value(values, "v")
    a = _unique_value(values, "a")
    t = _unique_value(values, "t")
    x = _unique_value(values, "x")
    out: list[dict[str, Any]] = []

    def _check(eq_name: str, expected: float, actual: float, detail: str) -> None:
        tol = max(0.05, 0.03 * abs(expected))
        if abs(actual - expected) > tol:
            out.append({
                "code": "motion_numeric_contradiction",
                "equation": eq_name,
                "expected": round(expected, 4),
                "actual": round(actual, 4),
                "detail": detail,
            })

    if v0 is not None and a is not None and t is not None and v is not None:
        expected_v = v0 + a * t
        _check(
            "v=v0+a·t",
            expected_v,
            v,
            f"由 v0={v0:g}, a={a:g}, t={t:g} 得 v={expected_v:g}，但解答写 v={v:g}。",
        )
    if v0 is not None and a is not None and t is not None and x is not None:
        expected_x = v0 * t + 0.5 * a * t * t
        _check(
            "x=v0·t+½a·t²",
            expected_x,
            x,
            f"由 v0={v0:g}, a={a:g}, t={t:g} 得 x={expected_x:g}，但解答写 x={x:g}。",
        )
    return out


def review_physics_solution(question_text: str, solution_text: str) -> dict[str, Any]:
    """Run deterministic physics-process checks on a proposed solution."""
    question = str(question_text or "")
    solution = str(solution_text or "")
    checks: list[dict[str, str]] = []
    issues: list[dict[str, Any]] = []

    if not solution.strip():
        return {
            "applicable": False,
            "status": "skip",
            "checks": [],
            "issues": [],
            "contradictions": [],
            "reason": "empty_solution",
        }

    # 1) Multi-stage process segmentation.
    q_stage_hits = len(_STAGE_WORDS.findall(question))
    s_stage_hits = len(_STAGE_WORDS.findall(solution))
    if q_stage_hits >= 2:
        if s_stage_hits >= 2:
            checks.append({
                "name": "physics_stages",
                "status": "pass",
                "detail": "题目含多个阶段，解答有阶段切换/分段表述。",
            })
        else:
            checks.append({
                "name": "physics_stages",
                "status": "differ",
                "detail": "题目含多个运动阶段，但解答没有明确分段或标出阶段切换条件。",
            })
            issues.append({
                "code": "physics_stages_missing",
                "severity": "warning",
                "detail": "先按时间/受力变化划分阶段，再列每个阶段的初末状态与规律。",
            })

    # 2) Force analysis checklist.
    if _FORCE_Q.search(question):
        if _FORCE_S.search(solution):
            checks.append({
                "name": "physics_force_analysis",
                "status": "pass",
                "detail": "受力相关题目中解答包含受力/平衡/牛顿定律表述。",
            })
        else:
            checks.append({
                "name": "physics_force_analysis",
                "status": "differ",
                "detail": "题目涉及受力，但解答未看到受力分析（受力图/重力/支持力/摩擦/合力/牛顿定律）。",
            })
            issues.append({
                "code": "physics_force_analysis_missing",
                "severity": "warning",
                "detail": "先画受力图或逐力列出再列方程；不要直接套运动学公式。",
            })

    # 3) Critical-state check.
    if _CRITICAL_Q.search(question):
        if _CRITICAL_S.search(solution):
            checks.append({
                "name": "physics_critical_state",
                "status": "pass",
                "detail": "题目涉及临界/极值/脱离/相遇，解答有对应条件判断。",
            })
        else:
            checks.append({
                "name": "physics_critical_state",
                "status": "differ",
                "detail": "题目涉及临界/极值/脱离/共速等状态，但解答没有写出临界条件。",
            })
            issues.append({
                "code": "physics_critical_state_unchecked",
                "severity": "warning",
                "detail": "明确临界状态对应的等式/不等式（如支持力=0、共速、恰好不打滑）再继续。",
            })

    # 4) Numeric motion consistency.
    contradictions = _motion_contradictions(solution, context=question)
    if contradictions:
        checks.append({
            "name": "physics_numeric_consistency",
            "status": "fail",
            "detail": "；".join(item["detail"] for item in contradictions)[:300],
        })
        for item in contradictions:
            issues.append({**item, "severity": "error"})
    else:
        checks.append({
            "name": "physics_numeric_consistency",
            "status": "skip",
            "detail": "未同时发现唯一的 v0/a/t/v 或 x 赋值，跳过运动学数值一致性检查。",
        })

    has_fail = any(check["status"] == "fail" for check in checks)
    has_differ = any(check["status"] == "differ" for check in checks)
    return {
        "applicable": True,
        "status": "fail" if has_fail else ("needs_attention" if has_differ else "pass"),
        "checks": checks,
        "issues": issues,
        "contradictions": contradictions,
    }


__all__ = [
    "parse_motion_assignments",
    "review_physics_solution",
]
