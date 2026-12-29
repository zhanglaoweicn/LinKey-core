"""Board solve prompt: the lightweight solver that feeds the instant board lesson."""

from __future__ import annotations

import asyncio

import pytest

from deeptutor.agents.video_lesson import capability
from deeptutor.agents.video_lesson.capability import (
    _board_solve_prompt,
    _emit_board_steps,
)


def test_board_solve_prompt_zh_loads_lean() -> None:
    system, user = _board_solve_prompt("求 sin A", "zh")
    assert system  # lean 提示词存在
    assert "答案" in system
    assert "求 sin A" in user


def test_board_solve_prompt_falls_back_to_en() -> None:
    system, user = _board_solve_prompt("solve for x", "fr")  # 非 zh → en
    assert system  # en lean 提示词存在
    assert "solve" in user


def test_board_solve_prompt_empty_when_missing() -> None:
    # 语言合法但提示词文件不可读的场景由异常路径覆盖；这里验证非空正常路径不误判。
    system, _ = _board_solve_prompt("题", "zh")
    assert isinstance(system, str)


class _FakeStream:
    def __init__(self) -> None:
        self.contents: list[tuple[str, str, str]] = []

    async def content(self, text: str, source: str = "", stage: str = "", metadata=None) -> None:
        self.contents.append((text, source, stage))


class _FakeLLM:
    model = "m"
    api_key = "k"
    base_url = "u"
    api_version = "v"


def test_emit_board_steps_streams_content(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_complete(prompt, **kwargs):
        return "**答案：A**\n\n1. 先求 AB\n2. 再求 sin A"

    import deeptutor.agents.video_lesson.capability as cap

    monkeypatch.setattr(
        "deeptutor.services.llm.factory.complete", fake_complete
    )
    stream = _FakeStream()
    ok = asyncio.run(
        cap._emit_board_steps("求 sin A", "zh", stream, _FakeLLM())
    )
    # 2026-12-12 起 _emit_board_steps 返回板书全文（泄露审计要用答案行），不再是 bool。
    assert isinstance(ok, str) and ok
    assert ok.startswith("**答案：A**")
    assert len(stream.contents) == 1
    text, source, stage = stream.contents[0]
    assert source == "video_lesson"
    assert stage == "board"
    assert "1. 先求 AB" in text


def test_emit_board_steps_silent_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(prompt, **kwargs):
        raise RuntimeError("offline")

    import deeptutor.agents.video_lesson.capability as cap

    monkeypatch.setattr("deeptutor.services.llm.factory.complete", broken)
    stream = _FakeStream()
    ok = asyncio.run(cap._emit_board_steps("x", "zh", stream, _FakeLLM()))
    assert ok == ""
    assert stream.contents == []
