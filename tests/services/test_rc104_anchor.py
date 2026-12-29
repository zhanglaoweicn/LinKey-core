"""Regression cases for quantity answers. No model or student data."""
import pytest
from deeptutor.services.answer_verification import compare_answers, build_standard_anchor


@pytest.mark.parametrize("left,right,expected", [
    ("2米", "2厘米", False), ("10N", "10kg", False),
    ("5m", "5s", False), ("2m/s²", "2m/s", False),
    ("2米", "200厘米", True), ("2千克", "2000g", True),
    ("2分钟", "120s", True), ("1米", "1000mm", True),
    ("2", "2米", None), ("0.5", "50%", True),
    ("2A", "3A", False), ("2A", "2安", True),
    ("2m", "2米", True), ("B", "B. 液氯", True),
    ("", "A", None), ("1/2", "0.5", True),
    ("-3 N", "3 N", False), ("２米", "2 m", True),
    ("1m²","10000cm²",True), ("12cm²","12cm",False),
    ("1米/秒","1m/s",True), ("1.0000001m","1m",False),
])
def test_compare(left,right,expected):
    assert build_standard_anchor(standard_answer=left, solution_candidate=right).get("solution_matches") is expected
    assert build_standard_anchor(standard_answer=right, solution_candidate=left).get("solution_matches") is expected


def test_unknown_is_not_consensus():
    r=build_standard_anchor(standard_answer="10N",solution_text="答案：10",model_answers=["10N","10"])
    assert r["status"]=="unknown" and r["models_match_standard"] is None
    r=build_standard_anchor(standard_answer="10N",solution_text="答案：10kg",model_answers=["10","10kg"])
    assert r["status"]=="mismatch" and r["conflict_models"]==1
    assert r["models_match_standard"] is False
