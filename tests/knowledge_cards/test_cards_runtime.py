"""知识卡运行时回归 —— store / match / digest / block 注入与泄答防线。

2026-12-03 Phase 3 落地时锁定三组行为契约：
1. store：仓库根 dev 路径解析、坏卡跳过；
2. match：命中正例、拒归纯计算/无关文本、同章节姊妹卡放行；
3. digest/block：例题答案绝不进讲题块（反抄答案红线）。

运行：在仓库根 ``python -m pytest tests/knowledge_cards -q``
"""

from __future__ import annotations

import pytest

from deeptutor.capabilities.k12_tutor.block import k12_tutor_system_block
from deeptutor.services.knowledge_cards.digest import card_digest
from deeptutor.services.knowledge_cards.match import match_question
from deeptutor.services.knowledge_cards.store import cards_root, get_card, list_cards

# 库里实际存在的卡（随生成进度会增多，断言只依赖这几张稳定样本）
_FLOAT = "physics-038"      # 阿基米德原理
_MASS = "chemistry-014"     # 质量守恒定律


@pytest.fixture(scope="module")
def cards() -> list[dict]:
    root = cards_root()
    if root is None:
        pytest.skip("知识卡目录不可用（开发态依赖仓库根 knowledge/cards）")
    return list_cards()


class TestStore:
    def test_dev_root_resolves_to_repo(self) -> None:
        root = cards_root()
        assert root is not None and root.name == "cards" and root.parent.name == "knowledge"

    def test_list_sorted_and_identified(self, cards: list[dict]) -> None:
        assert cards and all(c.get("id") for c in cards)
        ids = [c["id"] for c in cards]
        assert ids == sorted(ids)

    def test_get_card_roundtrip(self, cards: list[dict]) -> None:
        assert get_card(_FLOAT)["id"] == _FLOAT
        assert get_card("no-such-id") is None


class TestMatch:
    def test_hits_domain_question(self, cards: list[dict]) -> None:
        hits = match_question(
            "铁块浸没水中排开 200 立方厘米水，求浮力", cards=cards
        )
        # 浮力/阿基米德原理在本土 5200 卡中拆成多张同章卡，命中同章任一都算正确。
        assert hits and (
            hits[0][0]["id"] in {_FLOAT, "physics-037"}
            or "浮力" in str(hits[0][0].get("chapter") or "")
            or "浮力" in str(hits[0][0].get("title") or "")
        )

    def test_hits_concept_question(self, cards: list[dict]) -> None:
        hits = match_question(
            "什么是质量守恒定律？为什么化学反应前后质量不变", cards=cards
        )
        assert hits and hits[0][0]["id"] == _MASS

    def test_pure_computation_refused(self, cards: list[dict]) -> None:
        # 已知边界：纯数字/符号计算题没有归类信号，必须拒绝而非瞎猜。
        assert match_question("计算 -7+3-(-5)", cards=cards) == []

    def test_irrelevant_refused(self, cards: list[dict]) -> None:
        assert match_question("今天天气真不错啊朋友们", cards=cards) == []

    def test_too_short_refused(self, cards: list[dict]) -> None:
        assert match_question("好的", cards=cards) == []


class TestDigest:
    def test_digest_bounded(self, cards: list[dict]) -> None:
        d = card_digest(get_card(_MASS))
        assert d and 0 < len(d) <= 1000

    def test_digest_excludes_examples(self, cards: list[dict]) -> None:
        card = get_card(_FLOAT)
        answers = [str(p.get("answer") or "") for p in card["example_problems"]]
        answers = [a for a in answers if a]
        assert answers, "样卡应带例题答案（前置条件）"
        d = card_digest(card)
        for a in answers:
            assert a[:15] not in d, f"例题答案 {a!r} 泄进讲题块"

    def test_v3_digest_includes_mastery_and_next_move_without_answer(self) -> None:
        card = {
            "id": "math-v3-test",
            "title": "正数和负数",
            "definition": "正数大于0，负数小于0。",
            "key_points": ["0既不是正数也不是负数。"],
            "mastery_evidence": ["能说明0是正负分界"],
            "teaching_steps": [{"step": "定基准", "detail": "先找0的基准。"}],
            "diagnostic": {
                "probe_deeper": ["如果基准改变，符号会怎样变化？"],
                "response_levels": {"gap": "把0当正数", "partial": "会配符号", "full": "-2米"},
                "error_patterns": [{
                    "id": "diag_math-v3-test_01",
                    "pattern": "把0当正数",
                    "kind": "misconception",
                    "revealed_by": "学生说0是正数",
                    "next_move": "回到数轴指出分界",
                    "reteach_prerequisite_id": None,
                }],
            },
            "example_problems": [{"question": "q", "answer": "SECRET_ANSWER"}],
            "common_mistakes": [],
            "hints_ladder": [],
        }
        d = card_digest(card)
        assert "掌握证据" in d and "回到数轴指出分界" in d
        assert "SECRET_ANSWER" not in d


class TestBlock:
    def test_injects_card_digest(self, cards: list[dict]) -> None:
        blk = k12_tutor_system_block(
            {"k12_tutor": True, "grade_band": "初中"},
            question_text="铁块浸没水中排开 200 立方厘米水，求浮力",
        )
        assert blk is not None and "标准口径" in blk.content

    def test_no_question_backward_compatible(self) -> None:
        blk = k12_tutor_system_block({"k12_tutor": True, "grade_band": "初中"})
        assert blk is not None and "标准口径" not in blk.content

    def test_inactive_returns_none(self) -> None:
        assert k12_tutor_system_block({}, question_text="浮力") is None


class TestSolveTeachingMode:
    def test_card_matching_strips_handoff_wrapper(self) -> None:
        from deeptutor.services.knowledge_cards.runtime_context import card_for_question

        wrapped = (
            "请一步一步讲这道题：\n"
            "读图要求：先确认图中的角与介质，不要中途改口径。\n"
            "题目：铁块浸没水中排开 200 立方厘米水，求浮力"
        )
        card = card_for_question(wrapped)
        assert card is not None
        assert "浮力" in str(card.get("title") or card.get("chapter") or "") or card["id"] in {
            _FLOAT,
            "physics-037",
        }

    def test_solve_mode_injects_card_without_answer_redline(self) -> None:
        from deeptutor.services.knowledge_cards.runtime_context import teaching_block

        wrapped = (
            "请一步一步讲这道题：\n"
            "题目：铁块浸没水中排开 200 立方厘米水，求浮力"
        )
        block = teaching_block(
            wrapped, mode="solve", overrides={"grade_band": "junior", "k12_tutor": True}
        )
        assert "标准口径" in block
        assert "讲解顺序" in block
        assert "例题与答案不得进入生成物" not in block

    def test_solve_fallback_keeps_boundary_without_blocking_answer(self, monkeypatch) -> None:
        import deeptutor.services.knowledge_cards.telemetry as telemetry
        from deeptutor.services.knowledge_cards.runtime_context import teaching_block

        monkeypatch.setattr(telemetry, "log_unmatched", lambda *a, **k: None)
        block = teaching_block(
            "今天天气真不错啊朋友们", mode="solve", overrides={"grade_band": "junior"}
        )
        assert "教学边界" in block
        assert "按本题条件独立求解" in block
        assert "例题与答案不得进入生成物" not in block
