"""Turn-completion hook: write a reusable solution card for the first deep_solve lesson."""

from __future__ import annotations

import pytest

from deeptutor.services.session.turns.executor import _maybe_save_solution_card
from deeptutor.services.solution_cards import lookup_solution_card

QUESTION = "先化简，再求值：(3x+2x²-1)-(x+3x²)，其中x=1。"
SOLUTION = (
    "原式=-x^2+2x-1。代入 x=1 得 0。关键是把同类项合并，再把 x 的值代进去，"
    "不要漏掉负号。"
)


async def _save(**overrides):
    kwargs = {
        "capability_name": "deep_solve",
        "assistant_content": SOLUTION,
        "raw_user_content": f"Explain this problem step by step:\n{QUESTION}\n"
        "我当时的作答：-2\n我自己觉得的错因：概念记混了",
        "conversation_history": [],
        "request_config": {"child_id": "kid-a", "subject": "math"},
        "payload": {},
        "session_id": "s1",
        "assistant_message_id": "m1",
        "turn_id": "t1",
    }
    kwargs.update(overrides)
    return await _maybe_save_solution_card(**kwargs)


@pytest.mark.asyncio
async def test_first_deep_solve_turn_saves_a_card(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    card = await _save()
    assert card is not None
    # 错题交接上下文被剥掉，只存题面。
    assert card["question_text"] == QUESTION
    assert card["source_session_id"] == "s1"
    assert card["source_message_id"] == "m1"

    hit = lookup_solution_card("kid-a", QUESTION)
    assert hit is not None
    assert "x=1" in hit["solution_text"]
    assert hit["hit_count"] == 1


@pytest.mark.asyncio
async def test_hint_mode_is_not_cached(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    card = await _save(
        raw_user_content=f"请给出完整过程，但不要写最终答案。\n题目：{QUESTION}"
    )
    assert card is None
    assert lookup_solution_card("kid-a", QUESTION) is None


@pytest.mark.asyncio
async def test_followup_turn_is_not_cached(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    card = await _save(
        conversation_history=[{"role": "user", "content": "上一问"}],
        raw_user_content="这一步为什么这样做？",
    )
    assert card is None


@pytest.mark.asyncio
async def test_new_problem_after_history_is_cached(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    card = await _save(
        conversation_history=[{"role": "user", "content": "上一题"}],
        raw_user_content="请一步一步讲这道题：\n解方程：3x + 7 = 32 - 2x",
        assistant_content=(
            "**答案：x=5**\n\n"
            "1. 移项并合并同类项，得到 5x = 25。\n"
            "2. 两边同时除以 5，得到 x=5。\n"
            "3. 回代检验：左边 3×5+7=22，右边 32−2×5=22。"
        ),
    )
    assert card is not None
    assert card["source_session_id"] == "s1"


@pytest.mark.asyncio
async def test_chat_solution_cache_requires_explicit_answer(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    # Socratic step-only chat reply (no final answer) must not be cached.
    assert (
        await _save(
            capability_name="chat",
            assistant_content="先想一想：把含 x 的项移到左边，常数移到右边，会得到什么？",
        )
        is None
    )
    card = await _save(
        capability_name="chat",
        raw_user_content="请一步一步讲这道题：\n解方程：3x + 7 = 32 - 2x",
        assistant_content=(
            "**答案：x=5**\n\n"
            "1. 移项并合并同类项，得到 5x = 25。\n"
            "2. 两边同时除以 5，得到 x=5。\n"
            "3. 回代检验：左右两边都等于 22。"
        ),
    )
    assert card is not None
    assert card["source_session_id"] == "s1"


@pytest.mark.asyncio
async def test_non_solve_and_short_answers_are_not_cached(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    assert await _save(capability_name="visualize") is None
    assert await _save(assistant_content="太短") is None


@pytest.mark.asyncio
async def test_solution_card_saves_aligned_knowledge_point(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    card = await _save(
        raw_user_content=(
            "请一步一步讲这道题：\n"
            "解方程：3x + 7 = 32 - 2x"
        ),
        request_config={"child_id": "kid-a", "subject": "math"},
    )
    assert card is not None
    assert card["kp_ids"], "saved solution card must carry aligned kp_ids"
    assert "math" in str(card["kp_ids"][0])


@pytest.mark.asyncio
async def test_solve_records_l1_activity_evidence(tmp_path, monkeypatch) -> None:
    from deeptutor.services.k12_study import evidence as k12_evidence

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    card = await _save(
        raw_user_content="请一步一步讲这道题：\n解方程：3x + 7 = 32 - 2x",
        request_config={"child_id": "kid-a"},
        assistant_content=(
            "**答案：x=5**\n\n"
            "1. 移项并合并同类项，得到 5x=25。\n"
            "2. 系数化为 1，得到 x=5。\n"
            "3. 回代检验成立。"
        ),
    )
    assert card is not None and card["kp_ids"]
    records = k12_evidence.list_evidence("kid-a", node_id=card["kp_ids"][0], limit=10)
    solve_rows = [r for r in records if r.get("source") == "solve"]
    assert solve_rows, "solve completion should record an L1 activity touch"
    assert solve_rows[0]["evidence_type"] == "activity"
    assert int(solve_rows[0]["counts_as_evidence"]) == 0


@pytest.mark.asyncio
async def test_solution_card_enriches_subject_and_steps_without_frontend_config(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    card = await _save(
        raw_user_content="请一步一步讲这道题：\n解方程：3x + 7 = 32 - 2x",
        request_config={"child_id": "kid-a"},
        assistant_content=(
            "**答案：x=5**\n\n"
            "1. 移项：把含 x 的项与常数项分别合并，得到 5x=25。\n"
            "2. 系数化为 1：两边同时除以 5，得到 x=5。\n"
            "3. 检验：代入原方程左右两边都等于 22。"
        ),
    )
    assert card is not None
    assert card["subject"] == "math"
    assert card["steps"], "solution card should carry extracted explanation steps"
    assert any("移项" in step for step in card["steps"])


@pytest.mark.asyncio
async def test_solution_card_uses_matched_card_subject_for_physics(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    card = await _save(
        raw_user_content="请一步一步讲这道题：\n铁块浸没水中排开 200 立方厘米水，求浮力",
        request_config={"child_id": "kid-a"},
        assistant_content=(
            "**答案：1.96 N**\n\n"
            "1. 排开水的体积 V=200 cm³=2×10⁻⁴ m³。\n"
            "2. 浮力 F=ρ水 g V=1.0×10³×9.8×2×10⁻⁴=1.96 N。\n"
            "3. 方向竖直向上。"
        ),
    )
    assert card is not None
    assert card["subject"] == "physics"
