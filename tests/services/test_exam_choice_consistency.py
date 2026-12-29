from deeptutor.services.tutor_study.practice import grade_entry
from deeptutor.services.mistakes.grading import choice_conflict


def test_inline_physics_choices():
    for answer in ("C（3(v0-v)/(2a)+(L+l)/v）", "C：3(v0-v)/(2a)+(L+l)/v"):
        row = dict(question="A. x B. y C. z D. w", correct_answer=answer)
        assert grade_entry(row, "C")
        assert not grade_entry(row, "B")
    assert not grade_entry(dict(question="A. x B. y C. z", correct_answer="AC"), "C")


def test_choice_contradiction():
    q = "A. $b<a<c$\nB. $a<b<c$\nC. $a<c<b$"
    assert choice_conflict(q, "B", "故b<a<c。")
    assert choice_conflict(q, "A", "故正确答案为C）。")
    assert not choice_conflict(q, "A", "故b<a<c。")
    assert not choice_conflict(q, "AB", "应选B")


def test_order_by_powers_and_uncertain_input():
    from deeptutor.services.order_check import checked_order

    stem = r"已知 $a=2^{\frac{4}{3}}, b=3^{\frac{2}{3}}, c=25^{\frac{1}{3}}$, 则 ( )"
    question = stem + "\nA. b<a<c\nB. a<b<c\nC. b<c<a\nD. c<a<b"
    assert checked_order(question) == "A"
    assert checked_order(question.replace("25^", "10^")) == "C"
    assert checked_order(question.replace("25^", "9^")) == ""
    assert checked_order(question.split("D.")[0]) == ""
