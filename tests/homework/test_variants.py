"""T4.4 验收：变式生成的沙箱过滤、缓存、路由。"""

from __future__ import annotations

import pytest

from deeptutor.services.mistakes import Mistake, MistakeStore
from deeptutor.services.mistakes.variants import (
    generate_variants,
    verify_variant_answer,
)


# ---- 沙箱过滤 ----------------------------------------------------------------

def test_verify_arithmetic_variant():
    assert verify_variant_answer({"text": "15 - 8 = ?", "answer": "7"}) is True
    assert verify_variant_answer({"text": "15 - 8 = ?", "answer": "8"}) is False
    assert verify_variant_answer({"text": "3 × 6 = ?", "answer": "18"}) is True


def test_verify_non_arithmetic_returns_none():
    assert verify_variant_answer({"text": "画一条线段表示 12 颗糖", "answer": "画对了"}) is None


# ---- 生成流程（agent 桩）--------------------------------------------------------

class FakeVariantAgent:
    """首轮产出 2 道合格 + 1 道算术错误（应被丢弃）。"""

    calls = 0

    async def process(self, mistake, count=3):
        FakeVariantAgent.calls += 1
        return [
            {"text": "15 - 8 = ?", "answer": "7", "difficulty": "easier",
             "needs_diagram": False, "diagram_hint": ""},
            {"text": "20 - 13 = ?", "answer": "7", "difficulty": "same",
             "needs_diagram": True, "diagram_hint": "画 20 个圈拿走 13 个"},
            {"text": "16 - 9 = ?", "answer": "8", "difficulty": "harder",
             "needs_diagram": False, "diagram_hint": ""},  # 算术错误 → 丢弃
        ][:count]


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    s = MistakeStore(tmp_path)
    m = s.add(Mistake(question_text="小明有12颗糖，给了同学5颗，还剩几颗？",
                      wrong_answer="9", correct_answer="7",
                      error_tags=["modeling_failure"]))
    return s, m


@pytest.mark.asyncio
async def test_generate_filters_and_caches(store, monkeypatch):
    s, m = store
    monkeypatch.setattr("deeptutor.services.mistakes.variants.VariantGeneratorAgent",
                        FakeVariantAgent)
    out = await generate_variants(s, m, count=3)
    assert len(out) == 2  # 算术错误的变式被沙箱丢弃
    assert m.variants == out  # 缓存进错题
    # 重复调用走缓存
    out2 = await generate_variants(s, m)
    assert out2 == out
    # regenerate 强制重生成
    out3 = await generate_variants(s, m, regenerate=True)
    assert len(out3) == 2


@pytest.mark.asyncio
async def test_modeling_failure_variant_requires_diagram(store, monkeypatch):
    s, m = store
    monkeypatch.setattr("deeptutor.services.mistakes.variants.VariantGeneratorAgent",
                        FakeVariantAgent)
    out = await generate_variants(s, m, count=3, regenerate=True)
    assert any(v["needs_diagram"] for v in out)  # 建模失败类：带图构建环节
