"""T4.1/T4.2 验收：错题模型两维错因、存储 CRUD、快照、导出、错因聚类。"""

from __future__ import annotations

import json

import pytest

from deeptutor.services.mistakes import Mistake, MistakeSource, MistakeStatus, MistakeStore
from deeptutor.services.mistakes.models import ErrorTag


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    return MistakeStore(tmp_path)


def _mistake(**over) -> Mistake:
    base = dict(
        child_id="child-a",
        question_text="小明有12颗糖，给了同学5颗，还剩几颗？",
        question_latex="12 - 5 = ?",
        wrong_answer="9",
        correct_answer="7",
        error_tags=[ErrorTag.CALCULATION.value],
        knowledge_points=["integer_subtraction"],
        source=MistakeSource.GRADING,
    )
    base.update(over)
    return Mistake(**base)


def test_add_get_update_delete(store):
    m = store.add(_mistake())
    assert store.get(m.id) is not None
    m.correct_answer = "7（已核对）"
    assert store.update(m)
    assert store.get(m.id).correct_answer.startswith("7（已核对")
    assert store.delete(m.id)
    assert store.get(m.id) is None
    assert not store.delete(m.id)


def test_persistence_across_instances(tmp_path):
    s1 = MistakeStore(tmp_path)
    m = s1.add(_mistake(error_tags=[ErrorTag.MODELING_FAILURE.value]))
    s2 = MistakeStore(tmp_path)  # 新实例从盘加载
    assert s2.get(m.id).error_tags == [ErrorTag.MODELING_FAILURE.value]


def test_due_filter_uses_repetition_state(store):
    import time

    from deeptutor.learning.models import RepetitionState

    due = store.add(_mistake())
    due.repetition = RepetitionState(next_review_at=time.time() - 10)
    store.update(due)
    future = store.add(_mistake())
    future.repetition = RepetitionState(next_review_at=time.time() + 9999)
    store.update(future)
    done = store.add(_mistake())
    done.status = MistakeStatus.RESOLVED
    done.repetition = RepetitionState(next_review_at=time.time() - 10)
    store.update(done)

    due_list = store.list(due_only=True)
    assert [m.id for m in due_list] == [due.id]


def test_error_tag_clustering_weekly_report_source(store):
    # 家长周报数据源："建模失败 8 次，集中在分数倍数关系"
    for _ in range(8):
        store.add(_mistake(error_tags=[ErrorTag.MODELING_FAILURE.value],
                           knowledge_points=["fraction_multiples"]))
    for _ in range(2):
        store.add(_mistake(error_tags=[ErrorTag.CALCULATION.value]))
    counts = store.count_by_tag(child_id="child-a")
    assert counts[ErrorTag.MODELING_FAILURE.value] == 8
    assert counts[ErrorTag.CALCULATION.value] == 2
    assert list(counts)[0] == ErrorTag.MODELING_FAILURE.value  # 按数量排序


def test_snapshot_roundtrip(store):
    m = store.add(_mistake())
    rel = store.save_snapshot(m.id, "photo1.jpg", b"\xff\xd8fake-jpeg")
    assert rel.startswith(m.id)
    assert store.read_snapshot(rel) == b"\xff\xd8fake-jpeg"
    m.snapshot_path = rel
    store.update(m)
    assert store.get(m.id).snapshot_path == rel


def test_export_json(store):
    store.add(_mistake())
    store.add(_mistake(error_tags=[ErrorTag.REASONING_BREAK.value]))
    exp = store.export(child_id="child-a")
    assert exp.count == 2
    as_json = json.dumps(exp.model_dump(mode="json"), ensure_ascii=False)
    assert "modeling_failure" not in as_json  # 该 child 只有一条 calculation + reasoning
    assert "reasoning_break" in as_json


def test_list_self_heals_cross_subject_card_mapping(store, monkeypatch) -> None:
    from deeptutor.services.mistakes import store as store_module

    monkeypatch.setattr(store_module, "align_card_id", lambda _m: "sxp-chemistry-crossfixed")
    m = store.add(
        _mistake(
            subject="chemistry",
            question_text="2.空气的成分中,体积分数约占78%的是",
            card_id="sxp-math-f450a7eb7e21",
            knowledge_points=["实数的概念与分类：先看能否化成分数"],
        )
    )
    # add() aligns only empty card ids; simulate a legacy row loaded from disk.
    m.card_id = "sxp-math-f450a7eb7e21"
    m.knowledge_points = ["实数的概念与分类：先看能否化成分数"]
    store.update(m)
    fresh = MistakeStore(store.dir.parent)
    listed = fresh.list(child_id="child-a")
    repaired = next(item for item in listed if item.id == m.id)
    assert repaired.card_id == "sxp-chemistry-crossfixed"
    assert repaired.knowledge_points == []
