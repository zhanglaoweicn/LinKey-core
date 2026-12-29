"""错题入库去重（回归用例，2026-12-04）。

背景：`_find_duplicate_mistake` 只用题干 bigram 的 Jaccard 相似度查重，
「抛物线焦点弦 1 / 2 / 3」这类同模板不同数字的题相似度接近 1，会被判成
同一道题合并掉——错题本丢题，间隔复习也只会练一遍。

同一类缺陷在画布侧修过一次（`_session_merged` 2026-11-25：f(3)/f(5) 被吞），
这里是入库侧的复现。规则：两边都带数字且数字不一致 → 不是同一道题；
数字一致或都没有数字 → 仍按相似度去重（重拍同卷不堆重复条目）。
"""

from __future__ import annotations

import pytest


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    from deeptutor.services.mistakes.store import MistakeStore

    return MistakeStore()


def _ingest(store, text: str, subject: str = "math"):
    from deeptutor.services.mistakes.confusion import ingest_confusion_event

    return ingest_confusion_event(
        store, question_text=text, reason="", subject=subject
    )


def test_same_template_different_numbers_are_kept_apart(store) -> None:
    """同模板、只有数字不同的三道题必须各存一条。"""
    for n in (1, 2, 3):
        _ingest(store, f"抛物线焦点弦 {n} 求弦长")
    items = store.list(child_id="default")
    assert len(items) == 3, [m.question_text for m in items]


def test_identical_text_still_deduped(store) -> None:
    """同一道题重复提交（重拍/双击）仍只留一条，数字相同不影响去重。"""
    for _ in range(3):
        _ingest(store, "抛物线焦点弦 1 求弦长")
    assert len(store.list(child_id="default")) == 1


def test_no_number_text_still_deduped(store) -> None:
    """没有数字的叙述题，仍按相似度去重。"""
    text = "说明作者为什么在文章开头写这一段景物描写"
    _ingest(store, text, subject="chinese")
    _ingest(store, text, subject="chinese")
    assert len(store.list(child_id="default")) == 1


def test_different_numbers_across_subjects(store) -> None:
    """公式题里的分数也参与指纹：1/2 与 1/3 是两道题。"""
    _ingest(store, "计算 1/2 + 1/4 的值")
    _ingest(store, "计算 1/3 + 1/4 的值")
    assert len(store.list(child_id="default")) == 2
