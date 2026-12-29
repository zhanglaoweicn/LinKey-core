import pytest

from deeptutor.services.tutor_study.practice import _practice_json


def test_raw_and_escaped_math_can_coexist():
    result = _practice_json(r'{"questions":[{"question":"\(x\) \frac{1}{2} \times \\sqrt{9}\n\u4e00\""}]}')
    assert result["questions"][0]["question"] == r'\(x\) \frac{1}{2} \times \sqrt{9}' + '\n一"'


def test_truncation_is_not_filled_in():
    with pytest.raises(ValueError):
        _practice_json(r'{"questions":[{"question":"\(x\)')
