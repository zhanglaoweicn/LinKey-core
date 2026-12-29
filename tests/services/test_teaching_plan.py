"""Teaching plan: exam point, key points, plain breakdown, recommendations."""

from __future__ import annotations

from deeptutor.services.teaching_plan import build_teaching_plan


def test_plan_locates_card_and_recommends_paused_lessons() -> None:
    plan = build_teaching_plan(
        "正数和负数表示相反意义的量，先规定正方向，再给数量配符号。",
        "先定基准，再定正方向，最后根据相反意义配符号。",
        subject="math",
        child_id="kid1",
    )
    assert plan["ok"] is True
    assert plan["exam_point"]["matched"] is True
    assert plan["exam_point"]["card_id"]
    assert plan["key_points"]
    assert plan["breakdown"]
    assert plan["breakdown"][0]["self_check"]
    assert plan["followups"]
    recs = plan["recommendations"]
    assert recs["lessons"]
    assert all(item["availability"] == "paused" for item in recs["lessons"])
    assert recs["practice"]
    assert any("微课当前暂停" in step for step in recs["next_steps"])


def test_plan_without_match_is_honest() -> None:
    plan = build_teaching_plan("这道题没有明显知识卡关键词 xyz", "第一步观察，第二步计算。", subject="other")
    assert plan["ok"] is True
    assert plan["exam_point"]["matched"] is False
    assert plan["breakdown"]
    assert plan["recommendations"]["lessons"] == []


def test_plan_exposes_v3_mastery_and_diagnostic(monkeypatch) -> None:
    from deeptutor.services import teaching_plan as tp

    card = {
        "id": "math-v3-test",
        "title": "正数和负数",
        "definition": "正数大于0，负数小于0。",
        "key_points": ["0既不是正数也不是负数。"],
        "teaching_steps": [{"step": "定基准", "detail": "先找0对应的基准。"}],
        "common_mistakes": [{"wrong": "把0当正数", "why": "忽略0的分界。", "fix": "回到数轴。"}],
        "example_problems": [{"question": "水位下降2米记作什么？", "answer": "-2米"}],
        "mastery_evidence": ["能说明0既不是正数也不是负数", "能用相反意义给数量配符号"],
        "diagnostic": {
            "prompt": "水位下降2米记作什么？",
            "response_levels": {"gap": "把0当正数", "partial": "能说结论但不会配符号", "full": "-2米"},
            "error_patterns": [{
                "id": "diag_math-v3-test_01",
                "pattern": "把0当正数",
                "kind": "misconception",
                "revealed_by": "学生说0是正数",
                "next_move": "回到数轴指出分界",
                "reteach_prerequisite_id": None,
            }],
            "probe_deeper": ["如果基准改变，符号会怎样变化？"],
            "poe_task": None,
        },
        "prerequisites": [],
    }
    monkeypatch.setattr(tp, "_card_for_question", lambda question, subject="": card)
    monkeypatch.setattr(tp, "_get_card", lambda card_id, home=None: card)
    monkeypatch.setattr(
        "deeptutor.services.mistakes.structure.structure_hint",
        lambda *args, **kwargs: None,
    )
    plan = tp.build_teaching_plan(
        "水位下降2米记作什么？", "先定基准，再定方向。",
        subject="math", include_recommendations=False,
    )
    assert plan["mastery_evidence"] == card["mastery_evidence"]
    assert plan["diagnostic"]["error_patterns"][0]["next_move"] == "回到数轴指出分界"
    assert any(item["focus"] == "card_probe" for item in plan["followups"])
