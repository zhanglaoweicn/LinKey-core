"""Mistake-notebook advanced loop: next action, prompts, targeted record, paper."""

from __future__ import annotations

from deeptutor.services.mistakes import Mistake, MistakeStore
from deeptutor.services.mistakes.loop import (
    coach_view,
    loop_overview,
    loop_stage,
    plan_paper,
    record_notes,
    targeted_record,
    thinking_prompts,
)


def _store(tmp_path, monkeypatch) -> MistakeStore:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    return MistakeStore(tmp_path)


def test_loop_stages_and_overview(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path, monkeypatch)
    untagged = store.add(Mistake(question_text="未打标签的题", subject="physics"))
    diagnosed = store.add(Mistake(
        question_text="有标签无诊断的题", subject="physics",
        error_tags=["modeling_failure"], mistake_analysis="",
    ))
    ready = store.add(Mistake(
        question_text="有变式待思维训练的题", subject="physics",
        error_tags=["modeling_failure"], mistake_analysis="没有画受力图",
        variants=[{"text": "变式题", "answer": "1"}],
        student_note="我先把条件画成图",
    ))
    assert loop_stage(untagged) == "tag"
    assert loop_stage(diagnosed) == "diagnose"
    assert loop_stage(ready) == "think_train"
    overview = loop_overview(store)
    assert overview["active_total"] == 3
    assert overview["counts"]["tag"] == 1
    assert overview["counts"]["diagnose"] == 1
    assert overview["counts"]["think_train"] == 1
    view = coach_view(ready)
    assert view["next_action"] == "think_train"
    assert view["pipeline"]["variants_ready"] == 1
    assert view["thinking_prompts"]
    assert any(item["focus"] == "modeling_failure" for item in view["thinking_prompts"])


def test_thinking_prompts_include_card_v3_probe_deeper(monkeypatch) -> None:
    card = {
        "id": "math-v3-test",
        "title": "正数和负数",
        "diagnostic": {
            "probe_deeper": [
                "如果基准改变，符号会怎样变化？",
                "你能不看答案复述关键步骤吗？",
            ],
        },
    }
    monkeypatch.setattr(
        "deeptutor.services.knowledge_cards.store.get_card",
        lambda card_id, home=None: card,
    )
    mistake = Mistake(
        question_text="水位下降2米记作什么？",
        subject="math",
        card_id="math-v3-test",
        error_tags=[],
        mistake_analysis="没有先定基准",
    )
    prompts = thinking_prompts(mistake)
    assert any(item["focus"] == "card_probe" for item in prompts)
    assert any("基准改变" in item["prompt"] for item in prompts)


def test_targeted_record_links_parent_and_plan_paper_filters(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path, monkeypatch)
    parent = store.add(Mistake(
        question_text="小车加速题", subject="physics", child_id="kid1",
        error_tags=["modeling_failure"], mistake_analysis="没画过程图",
        correct_answer="4 m/s",
        variants=[{"text": "小车加速变式", "answer": "6 m/s"}],
    ))
    other = store.add(Mistake(
        question_text="电路题", subject="physics", child_id="kid1",
        error_tags=["calculation"],
    ))
    child = targeted_record(store, parent.id, {
        "question_text": "同类变式：小车减速题", "correct_answer": "2 m/s",
        "error_tags": ["modeling_failure"],
    })
    assert child.parent_mistake_id == parent.id
    assert child.card_id == parent.card_id
    assert "专项补录" in child.user_tags
    assert child.subject == "physics"

    notes = record_notes(store, parent.id, {"student_note": "先画 v-t 图再列式"})
    assert notes.student_note == "先画 v-t 图再列式"

    plan = plan_paper(
        store, child_id="kid1", mode="weak", count=5, subject="physics",
        error_tag="modeling_failure",
    )
    assert plan["ok"] is True
    assert all("modeling_failure" in item["error_tags"] for item in plan["items"])
    assert {item["mistake_id"] for item in plan["items"]} >= {parent.id, child.id}
    assert other.id not in plan["mistake_ids"]

    with_variants = plan_paper(
        store, child_id="kid1", mode="weak", count=5,
        include_variants=True, subject="physics",
    )
    assert any(item["kind"] == "variant" for item in with_variants["items"])
