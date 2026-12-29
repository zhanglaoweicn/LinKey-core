"""Cloud lesson matching must not misroute chemistry/other subjects to math cards."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_cloud_script():
    root = Path(__file__).resolve().parents[4]
    path = root / "scripts" / "serve_cloud_lessons.py"
    spec = importlib.util.spec_from_file_location("serve_cloud_lessons_match_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHROMIUM_QUESTION = (
    "6. 元素周期表中铬元素的数据见右图。下列说法中，不正确的是\n"
    "A. 铬元素位于第四周期ⅥB族\n"
    "B. 铬原子的价层电子排布式是$3d^54s^1$\n"
    "C. 铬原子第3能层有5个未成对电子\n"
    "D. Cr的第一电离能小于K的第一电离能"
)

CHROMIUM_HANDOFF = (
    "请一步一步讲这道题：\n"
    "读图要求：若题中有图，先用一句话说明图中关键角、线段和介质的定义"
    "（尤其角是与法线、界面还是轴线的夹角），全篇按同一套定义推导，"
    "不要中途改成余角；几何关系写完后用选项或常识回代检查。\n"
    "题目：" + CHROMIUM_QUESTION
)


def test_chromium_question_has_no_false_lesson_match() -> None:
    module = _load_cloud_script()
    # `3d^54s^1` 里的 ^ 是化学价层电子排布的上标，不是乘方；
    # 交接提示词里的“余角”也不是题面。允许命中化学原子结构卡，
    # 但不得误路由到数学卡。
    for question in (CHROMIUM_QUESTION, CHROMIUM_HANDOFF):
        hits = module.match_cards(question, 3)
        assert all(card.get("subject") != "math" for card, _ in hits)


def test_exponentiation_question_still_matches_math_card() -> None:
    module = _load_cloud_script()
    hits = module.match_cards("负二的平方是多少", 1)
    assert hits
    assert "乘方" in hits[0][0]["title"]


def test_chemical_equation_is_not_math_linear_equation() -> None:
    module = _load_cloud_script()
    hits = module.match_cards("解化学方程式：2H2+O2=2H2O", 3)
    assert hits
    assert all(card.get("subject") != "math" for card, _ in hits)
