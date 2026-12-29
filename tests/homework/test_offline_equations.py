from types import SimpleNamespace
import re

from deeptutor.services.mistakes.variants import offline_equations


def test_unambiguous_equations_only():
    for question in ["2x+6=12", "x-5=-2", "7X+3=17"]:
        items = offline_equations(SimpleNamespace(question_text=question, subject="math"), 3)
        assert len(items) == 3
        assert len({item["text"] for item in items}) == 3
        for item in items:
            a, b, c = re.search(r"([0-9]*)x([+-][0-9]+) = (-?[0-9]+)", item["text"]).groups()
            assert int(a or 1) * int(item["answer"]) + int(b) == int(c)
    for question in ["0x+6=12", "x**2+3=1", "x+3=4 or x+4=5", "1/2x+3=8"]:
        assert not offline_equations(SimpleNamespace(question_text=question, subject="math"), 3)
    assert not offline_equations(SimpleNamespace(question_text="x+3=8", subject="physics"), 3)
