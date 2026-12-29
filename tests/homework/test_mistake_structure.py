"""P0-6 错题按结构归并 —— 匹配器与聚合的验收。

判据分三层：
  1. **命中**：样例题必须能命中自己的卡（否则这张卡在真实错题上一定漏）；
  2. **不该中的不中**：无关题干必须返回 None，不是"最像的那张"——
     归并错了会把两道不同的题算成"同一结构错 3 次"，家长看到的是幻觉；
  3. **聚合口径**：满 3 道才成组；没有 structure_id 的题原样散着，不归"其他"。
"""

from __future__ import annotations

from types import SimpleNamespace

from deeptutor.services.mistakes.structure import (
    MATCH_THRESHOLD,
    group_mistakes,
    match_structure,
)


def test_threshold_is_documented_and_conservative():
    """阈值不是随手填的数：模块 docstring 里有实测表，改动必须同步改表。"""
    assert MATCH_THRESHOLD == 0.18


def test_known_sample_hits_its_own_card():
    hit = match_structure("已知 f(x)=ln x−ax，讨论 f(x) 的单调性。", subject="math")
    assert hit is not None
    assert hit.structure_id == "math.calculus.parametric-monotonic"
    assert hit.score >= MATCH_THRESHOLD


def test_unrelated_text_returns_none():
    assert match_structure("小明有 12 颗糖，给了同学 5 颗，还剩几颗？", subject="math") is None
    assert match_structure("", subject="math") is None


def test_subject_gating_blocks_cross_subject_match():
    """同一句话按英语查，绝不能吸到数学卡上。"""
    text = "已知 f(x)=ln x−ax，讨论 f(x) 的单调性。"
    assert match_structure(text, subject="english") is None


def test_missing_corpus_does_not_raise(monkeypatch):
    """结构卡文件缺失时匹配器返回 None，不抛异常 —— 归并不能阻塞入库。"""
    import deeptutor.services.mistakes.structure as mod

    monkeypatch.setattr(mod, "_candidates", lambda: [])
    mod._load_index.cache_clear()
    try:
        assert match_structure("已知 f(x)=ln x−ax，讨论单调性", subject="math") is None
    finally:
        mod._load_index.cache_clear()


def _m(mid: str, sid: str = "", title: str = ""):
    return SimpleNamespace(id=mid, structure_id=sid, structure_title=title)


def test_group_needs_three():
    ms = [_m("a", "math.x", "套路 X"), _m("b", "math.x", "套路 X")]
    groups, loose = group_mistakes(ms)
    assert groups == []
    assert [m.id for m in loose] == ["a", "b"]


def test_group_merges_at_three_and_keeps_loose():
    ms = [
        _m("a", "math.x", "套路 X"),
        _m("b", "math.x", "套路 X"),
        _m("c", "math.x", "套路 X"),
        _m("d"),
        _m("e", "math.y", "套路 Y"),
    ]
    groups, loose = group_mistakes(ms)
    assert len(groups) == 1
    assert groups[0].structure_id == "math.x"
    assert groups[0].count == 3
    assert sorted(m.id for m in loose) == ["d", "e"]


def test_ungrouped_never_goes_into_other_bucket():
    """没有 structure_id 的题必须散着返回，不能被塞进"其他"组。"""
    ms = [_m("a"), _m("b"), _m("c")]
    groups, loose = group_mistakes(ms)
    assert groups == []
    assert len(loose) == 3


def test_new_primary_and_senior_cards_anchor():
    """F7（走查 2026-11-06）：小学圆/比/分数 + 高中向量/倾斜角补卡后，
    三次走查里真实判错入库的题干必须能锚到各自的套路卡——
    否则「错因→套路→定向练」闭环在这些高频章节继续空转。"""
    cases = [
        ("一个圆的直径是 12dm，它的周长是多少 dm？", "math.primary.circle-circumference-area"),
        ("甲乙两数的平均数是 18，甲乙两数的比是 4:5，甲数是多少？", "math.primary.ratio-distribution"),
        ("一根绳子长 5/6 米，用去 2/5，还剩多少米？", "math.primary.fraction-multiply-division"),
        (
            "如图，空间四边形 OABC 中，向量 OA=a，OB=b，OC=c，点 M 在 OA 上，"
            "且满足 OM=2MA，点 N 为 BC 的中点，则 MN =（ ）",
            "math.vector.spatial-decompose",
        ),
        ("直线 x+√3y-5=0 的倾斜角为（ ）", "math.line.slope-inclination"),
    ]
    for text, expected in cases:
        hit = match_structure(text, subject="math")
        assert hit is not None, f"未锚定: {text}"
        assert hit.structure_id == expected, (text[:24], hit.structure_id, round(hit.score, 3))
