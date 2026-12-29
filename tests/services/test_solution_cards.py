"""解法卡：精确同题命中、按孩子隔离、过程模式不缓存。"""

from __future__ import annotations

from deeptutor.services.solution_cards import (
    list_recent_solution_cards,
    lookup_solution_card,
    save_solution_card,
    update_solution_card_verification,
)

QUESTION = "先化简，再求值：(3x+2x²-1)-(x+3x²)，其中x=1。"


def test_save_and_lookup_exact_match(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    saved = save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="原式=-x^2+2x-1\n代入 x=1 得 0\n答案：0",
        subject="math",
        grade_band="junior",
        source_session_id="s1",
        source_message_id="m1",
        source_turn_id="t1",
    )
    assert saved is not None
    assert saved["answer"] == "0"

    # 只差空格/全角括号也应命中同一个 canonical hash。
    hit = lookup_solution_card("kid-a", "先化简，再求值：（3x + 2x² - 1） - (x + 3x²)，其中 x = 1。")
    assert hit is not None
    assert hit["question_text"] == QUESTION
    assert hit["hit_count"] == 1


def test_child_isolation(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="答案：0",
    )
    assert lookup_solution_card("kid-b", QUESTION) is None


def test_hint_mode_is_not_cached(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    saved = save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="过程已给，答案：____",
    )
    assert saved is None
    assert lookup_solution_card("kid-a", QUESTION) is None


def test_repeat_solve_updates_the_card(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="旧讲法\n答案：0",
    )
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="新讲法，更详细\n答案：0",
    )
    hit = lookup_solution_card("kid-a", QUESTION)
    assert hit is not None
    assert "新讲法" in hit["solution_text"]
    assert hit["hit_count"] == 1
    recent = list_recent_solution_cards("kid-a")
    assert len(recent) == 1


def test_lookup_marks_exact_match(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(child_id="kid-a", question_text=QUESTION, solution_text="答案：0")
    hit = lookup_solution_card("kid-a", QUESTION)
    assert hit is not None
    assert hit["match"] == "exact"
    assert hit["similarity"] == 1.0


def test_fuzzy_lookup_tolerates_ocr_variation(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(child_id="kid-a", question_text=QUESTION, solution_text="答案：0")
    # 重拍 OCR 少了一个“再”，题面和数字都没变。
    hit = lookup_solution_card("kid-a", "先化简，求值：(3x+2x²-1)-(x+3x²)，其中x=1。")
    assert hit is not None
    assert hit["match"] == "fuzzy"
    assert 0.84 <= hit["similarity"] < 1.0


def test_fuzzy_lookup_refuses_changed_numbers(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(child_id="kid-a", question_text=QUESTION, solution_text="答案：0")
    # 条件从 x=1 变成 x=2 就是另一道题，绝不能搬旧答案。
    assert lookup_solution_card("kid-a", "先化简，再求值：(3x+2x²-1)-(x+3x²)，其中x=2。") is None


def test_verification_result_is_persisted_on_solution_card(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(child_id="kid-a", question_text=QUESTION, solution_text="答案：0")
    updated = update_solution_card_verification(
        child_id="kid-a",
        question_text=QUESTION,
        consistent=True,
        needs_review=False,
        confidence="high",
        message="原解法正确，独立重解结果一致。",
        models=["model-a", "model-b"],
        checks=[{"name": "solution", "status": "pass"}, {"name": "cross_model", "status": "pass"}],
    )
    assert updated is not None
    assert updated["status"] == "verified"
    assert updated["verification_method"].startswith("verify_solution:")
    assert "model-a" in updated["verification_evidence"]
    assert updated["verified_at"] > 0
    assert updated["version"] == 2

    disagree = update_solution_card_verification(
        child_id="kid-a",
        question_text=QUESTION,
        consistent=False,
        needs_review=True,
        confidence="low",
        message="两种解法结果不一致。",
    )
    assert disagree is not None
    assert disagree["status"] == "needs_review"
    assert disagree["verified_at"] == 0
    # Other children are never touched.
    assert update_solution_card_verification(
        child_id="kid-b",
        question_text=QUESTION,
        consistent=True,
        needs_review=False,
    ) is None
