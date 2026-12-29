"""Deterministic answer consistency checks for solution verification."""

from __future__ import annotations

from deeptutor.services.answer_consistency import verify_solution_consistency

_Q = "下列说法正确的是 A. 1 B. 2 C. 3 D. 4"


def test_choice_answer_consistent_with_options() -> None:
    out = verify_solution_consistency(_Q, "推导如下。\n答案：C\n故选 C。")
    assert out["ok"] is True
    assert out["detected_choices"] == ["C"]
    assert any(c["name"] == "answer_consistency" and c["status"] == "pass" for c in out["checks"])


def test_choice_answer_conflict_is_flagged() -> None:
    out = verify_solution_consistency(_Q, "经过计算，答案：B。\n综上，故选 D。")
    assert out["ok"] is False
    codes = {issue["code"] for issue in out["issues"]}
    assert "choice-answer-conflict" in codes
    assert any(c["status"] == "fail" for c in out["checks"])


def test_hypothetical_choice_is_not_a_conflict() -> None:
    out = verify_solution_consistency(
        _Q,
        "若选 A，则条件不成立；如果选 B 也会矛盾。\n最终答案：D。",
    )
    assert out["ok"] is True
    assert out["detected_choices"] == ["D"]


def test_choice_outside_question_options_is_flagged() -> None:
    question = "下列说法正确的是 A. 甲 B. 乙 C. 丙"
    out = verify_solution_consistency(question, "答案：D")
    assert out["ok"] is False
    assert any(issue["code"] == "choice-not-in-options" for issue in out["issues"])


def test_arithmetic_recompute_passes_and_fails() -> None:
    good = verify_solution_consistency("计算 12 + 7 = ?", "12 + 7 = 19，所以答案是 19。")
    assert good["ok"] is True
    assert any(c["name"] == "answer_recompute" and c["status"] == "pass" for c in good["checks"])

    bad = verify_solution_consistency("计算 12 + 7 = ?", "12 + 7 = 20，所以答案是 20。")
    assert bad["ok"] is False
    assert any(issue["code"] == "answer-recompute-mismatch" for issue in bad["issues"])


def test_algebra_recompute_passes_and_fails() -> None:
    good = verify_solution_consistency("解方程 2x + 3 = 7", "x = 2")
    assert good["ok"] is True
    assert any(c["name"] == "answer_recompute" and c["status"] == "pass" for c in good["checks"])

    bad = verify_solution_consistency("解方程 2x + 3 = 7", "x = 3")
    assert bad["ok"] is False


def test_unparseable_solution_is_skipped_not_failed() -> None:
    out = verify_solution_consistency("证明：三角形内角和为 180 度。", "过顶点作平行线即可得证。")
    assert out["ok"] is True
    assert all(c["status"] == "skip" for c in out["checks"])
