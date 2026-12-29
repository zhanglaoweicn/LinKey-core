"""Physics process checks: stages, force, critical state, numeric contradiction."""

from __future__ import annotations

from deeptutor.services.subject_engines.physics_process import (
    parse_motion_assignments,
    review_physics_solution,
)


def test_stage_force_and_critical_warnings() -> None:
    question = "物体先做匀加速运动，撤去拉力后匀减速，恰好停在斜面底端，求位移。"
    # 解答跳过受力/临界条件
    out = review_physics_solution(question, "先加速，后减速。x=4 m。")
    codes = {item["code"] for item in out["issues"]}
    assert "physics_force_analysis_missing" in codes
    assert "physics_critical_state_unchecked" in codes
    assert out["status"] == "needs_attention"
    by_name = {c["name"]: c for c in out["checks"]}
    assert by_name["physics_stages"]["status"] == "pass"
    assert by_name["physics_force_analysis"]["status"] == "differ"
    assert by_name["physics_critical_state"]["status"] == "differ"


def test_numeric_contradiction_is_hard_fail() -> None:
    question = "物体做匀加速直线运动，初速度0，加速度2 m/s²，2 s 后速度多少？"
    solution = "已知 v0=0，a=2，t=2，v=5 m/s，所以速度为 5 m/s。"
    out = review_physics_solution(question, solution)
    assert out["status"] == "fail"
    assert out["contradictions"]
    first = out["contradictions"][0]
    assert first["equation"] == "v=v0+a·t"
    assert first["expected"] == 4.0 and first["actual"] == 5.0
    assert any(c["name"] == "physics_numeric_consistency" and c["status"] == "fail" for c in out["checks"])


def test_consistent_motion_and_assignments_parse() -> None:
    question = "物体做匀加速直线运动，初速度0，加速度2 m/s²，2 s 后速度多少？"
    solution = "受力后由 v0=0，a=2，t=2，代入 v=v0+at 得 v=4 m/s。"
    out = review_physics_solution(question, solution)
    assert out["status"] == "pass"
    assert not out["contradictions"]
    assert parse_motion_assignments("v0=0, a=2, t=2, v=4") == {"v0": [0.0], "a": [2.0], "t": [2.0], "v": [4.0]}


def test_empty_solution_skips() -> None:
    out = review_physics_solution("题", "")
    assert out["applicable"] is False and out["status"] == "skip"
