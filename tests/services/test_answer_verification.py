"""Cross-validation helpers: answer anchor, official-source check, follow-ups."""

from __future__ import annotations

from deeptutor.services.answer_verification import (
    build_standard_anchor,
    check_official_sources,
    compare_answers,
    is_official_domain,
    suggest_followups,
)


def test_compare_answers_choice_numeric_and_fraction() -> None:
    assert compare_answers("B", "B. 液氯") is True
    assert compare_answers("B", "C") is False
    assert compare_answers("1/2", "0.5") is True
    assert compare_answers("50%", "0.5") is True
    assert compare_answers("", "B") is None


def test_standard_anchor_match_and_mismatch() -> None:
    match = build_standard_anchor(
        standard_answer="C",
        standard_answer_source="教辅答案页",
        solution_text="推导……\n答案：C",
        model_answers=["C", "C. 68π"],
    )
    assert match["provided"] is True
    assert match["status"] == "match"
    assert match["solution_matches"] is True
    assert match["models_match_standard"] is True
    assert match["conflict_models"] == 0

    mismatch = build_standard_anchor(
        standard_answer="C",
        standard_answer_source="教辅答案页",
        solution_text="推导……\n答案：B",
        model_answers=["B"],
    )
    assert mismatch["status"] == "mismatch"
    assert mismatch["solution_matches"] is False
    assert mismatch["conflict_models"] == 1

    missing = build_standard_anchor(standard_answer="", solution_text="答案：B")
    assert missing["provided"] is False and missing["status"] == "missing"


def test_official_source_check_with_injected_search() -> None:
    def fake_search(query: str) -> dict:
        return {
            "provider": "fake",
            "answer": "see sources",
            "citations": [
                {"url": "https://example.com/answer", "title": "non official", "snippet": "答案 C"},
                {"url": "https://www.pep.com.cn/xx", "title": "人教社", "snippet": "参考答案 C"},
            ],
        }

    out = check_official_sources("测试题", "C", subject="math", search_fn=fake_search)
    assert out["status"] == "official_hit"
    assert out["official_hits"][0]["url"] == "https://www.pep.com.cn/xx"
    assert out["standard_answer_mentioned"] is True
    assert is_official_domain("https://www.pep.com.cn/") is True
    assert is_official_domain("https://example.com/") is False

    def failing_search(query: str) -> dict:
        raise RuntimeError("no provider")

    failed = check_official_sources("测试题", "C", search_fn=failing_search)
    assert failed["status"] == "unavailable"
    assert failed["citations"] == []


def test_suggest_followups_is_socratic_and_grounded() -> None:
    steps = [
        {"claim": "先求加速度", "expression": "a=2m/s²", "result": "a=2"},
        {"claim": "再求速度", "expression": "v=at", "result": "v=4m/s"},
    ]
    prompts = suggest_followups(
        "物体从静止开始运动", "先求加速度，再求速度。", subject="physics", steps=steps
    )
    assert len(prompts) >= 3
    assert all(item["prompt"] for item in prompts)
    assert any("第1步" in item["prompt"] or "这一步" in item["prompt"] for item in prompts)
    assert any(item["focus"] == "物理情景" for item in prompts)
