"""代数复核回归（2026-12-05）：一元一次/二次方程走确定性验证。"""

from __future__ import annotations

from deeptutor.services.mistakes.grading import algebra_cross_check


def test_linear_equation_verified() -> None:
    result = algebra_cross_check("解方程 2x+3=7，求 x。", "x=2")
    assert result == {"verified": True, "expected": "x=2"}


def test_linear_equation_wrong_answer() -> None:
    result = algebra_cross_check("解方程 2x+3=7，求 x。", "x=3")
    assert result is not None and result["verified"] is False


def test_quadratic_both_roots() -> None:
    result = algebra_cross_check("解方程 x^2-5x+6=0", "x=2 或 x=3")
    assert result is not None and result["verified"] is True


def test_quadratic_missing_root_is_not_verified() -> None:
    result = algebra_cross_check("解方程 x^2-5x+6=0", "x=2")
    assert result is not None and result["verified"] is False


def test_non_equation_is_not_applicable() -> None:
    assert algebra_cross_check("已知 2x+3=7，求这个式子的值", "x=2") is None
    assert algebra_cross_check("解方程 1/x=2", "x=0.5") is None
