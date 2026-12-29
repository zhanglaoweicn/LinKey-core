import asyncio
from unittest.mock import AsyncMock
from deeptutor.agents.homework_reader.homework_reader_agent import _coerce_problems
from deeptutor.agents.grading.grading_agent import GradingAgent
from deeptutor.api.routers import homework as hw


def test_page_break_not_a_mistake(monkeypatch):
    item, = _coerce_problems([dict(question_text="图示如下：", needs_next_page=True,
                                   teacher_verdict="incorrect", answer_text="A")])
    assert item["teacher_verdict"] == "unknown"
    result = asyncio.run(hw._grade_homework_impl(item))
    assert result["needs_review"] and result["correct"] is None
    monkeypatch.setattr(hw, "_load_session", lambda _: {"reads":[{"n":1,"problems":[item]}]})
    result = asyncio.run(hw.grade_homework_page({"session_id":"test"}))
    assert "needs_next_page" in str(result)


def test_one_recovery_uses_original_image_and_does_not_loop(monkeypatch):
    agent = GradingAgent()
    mock = AsyncMock(side_effect=["<think>unfinished", '{"correct":true,"confidence":1}'])
    monkeypatch.setattr(agent, "_call_llm", mock)
    verdict = asyncio.run(agent.process("1+1","2"))
    assert verdict["correct"] and mock.await_count == 2
    assert mock.await_args.kwargs["reasoning_effort"] == "none"
    assert mock.await_args.kwargs["image_base64"] == mock.await_args_list[0].kwargs["image_base64"]
    mock = AsyncMock(return_value="<think>unfinished")
    monkeypatch.setattr(agent, "_call_llm", mock)
    assert asyncio.run(agent.process("1+1","2")) == {}
    assert mock.await_count == 2


def test_independent_disputes_keep_both_updates(tmp_path):
    from deeptutor.services.mistakes.store import MistakeStore, Mistake
    a, b = MistakeStore(tmp_path), MistakeStore(tmp_path)
    first, second = a.add(Mistake()), a.add(Mistake())
    x, y = a.get(first.id), b.get(second.id)
    x.disputes_left = y.disputes_left = 1
    assert a.update(x) and b.update(y)
    assert b.get(x.id).disputes_left == a.get(y.id).disputes_left == 1


def test_invalid_store_is_never_replaced(tmp_path):
    import pytest
    from deeptutor.services.mistakes.store import MistakeStore, Mistake
    store = MistakeStore(tmp_path)
    store.path.write_bytes(b"{")
    with pytest.raises(ValueError):
        store.add(Mistake())
    assert store.path.read_bytes() == b"{"
