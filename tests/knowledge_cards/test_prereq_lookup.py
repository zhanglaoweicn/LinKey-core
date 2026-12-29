"""先修回溯链路回归 —— kgraph 边 → prereq-lookup 查询表 → 响应合并。

2026-12-20 先修接线（docs/plan-2026-12-20-prereq-lookup-wiring.md）锁定四组契约：
1. build：prerequisites_for 边按「source(主题) 收条目」映射，方向/字段/排序/上限确定；
2. 跳过：缺卡端、非 prerequisites_for 边不入表；
3. merge：lookup 命中覆盖 view["prerequisites"]，未命中/空表无副作用；
4. fail-open：查询表缺失或坏 JSON 一律返回空表（不阻断响应）。

运行：在仓库根 ``python -m pytest vendor/DeepTutor/tests/knowledge_cards/test_prereq_lookup.py -q``
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import pytest

from prereq_lookup import build_lookup, load_prereq_lookup, merge_prereq_into_view

# ---- fixtures：3 张数学卡 + 1 个外部节点（无卡）----------------------------- #

N1 = {"id": "m1", "name": "一元二次方程", "card_id": "math-100", "subject": "math",
      "grade": "九年级上", "grade_order": 9}
N2 = {"id": "m2", "name": "二次函数图象", "card_id": "math-101", "subject": "math",
      "grade": "九年级上", "grade_order": 9}
N3 = {"id": "m3", "name": "因式分解", "card_id": "math-102", "subject": "math",
      "grade": "八年级上", "grade_order": 8}
N4 = {"id": "m4", "name": "配方法", "card_id": "math-103", "subject": "math",
      "grade": "九年级上", "grade_order": 9}
NEXT = {"id": "ext1", "name": "外部参照节点", "card_id": "ext-1", "subject": "math"}

CARD_IDS = {"math-100", "math-101", "math-102", "math-103"}

# canonical 边方向（与 build_kgraph/card.prerequisites/curriculum_context 一致）：
# source/topicId = 主题节点，target/prerequisiteId = 它的先修
E_HARD = {"id": "e1", "type": "prerequisites_for", "source": "m1", "target": "m3",
          "strength": "hard", "review": "human_reviewed", "reason": "解方程需先会因式分解"}
E_SOFT = {"id": "e2", "type": "prerequisites_for", "source": "m1", "target": "m2",
          "strength": "unreviewed", "review": "seed", "reason": "图象辅助理解求根"}
E_EXT = {"id": "e3", "type": "prerequisites_for", "source": "m2", "target": "ext1",
         "strength": "unreviewed", "review": "seed", "reason": "外部节点无卡"}
E_WRONG_TYPE = {"id": "e4", "type": "illustrates", "source": "m2", "target": "m3",
                "strength": "hard", "review": "human_reviewed", "reason": "图示边"}
# math-101(二次函数图象) 的四条候选边：测排序与 ≤3 上限
E_CAP_HUMAN = {"id": "c1", "type": "prerequisites_for", "source": "m2", "target": "m4",
               "strength": "unreviewed", "review": "human_reviewed", "reason": "人审过的边"}
E_CAP_A = {"id": "c2", "type": "prerequisites_for", "source": "m2", "target": "m3",
           "strength": "hard", "review": "seed", "reason": "硬门槛 A"}
E_CAP_B = {"id": "c3", "type": "prerequisites_for", "source": "m2", "target": "m1",
           "strength": "unreviewed", "review": "seed", "reason": "排序垫底样本"}
E_CAP_D = {"id": "c4", "type": "prerequisites_for", "source": "m2", "target": "m2",
           "strength": "unreviewed", "review": "seed", "reason": "自环（也应入表，排序垫底）"}


def _all_nodes() -> list[dict]:
    return [dict(N1), dict(N2), dict(N3), dict(N4), dict(NEXT)]


class TestBuildLookup:
    def test_topic_card_receives_entries(self) -> None:
        out = build_lookup(_all_nodes(), [dict(E_HARD), dict(E_SOFT)], CARD_IDS)
        entries = out["entries"]
        assert set(entries.keys()) == {"math-100"}
        pr = entries["math-100"]
        assert len(pr) == 2
        assert pr[0]["id"] == "math-102" and pr[0]["name"] == "因式分解"  # hard 在前
        assert pr[1]["id"] == "math-101"

    def test_entry_fields_complete(self) -> None:
        out = build_lookup(_all_nodes(), [dict(E_HARD)], CARD_IDS)
        entry = out["entries"]["math-100"][0]
        assert entry["id"] == "math-102"
        assert entry["name"] == "因式分解"
        assert entry["strength"] == "hard"
        assert entry["review"] == "human_reviewed"
        assert entry["reason"] == "解方程需先会因式分解"

    def test_skips_unbacked_and_wrong_type(self) -> None:
        out = build_lookup(_all_nodes(), [dict(E_EXT), dict(E_WRONG_TYPE)], CARD_IDS)
        assert out["entries"] == {}

    def test_sort_and_cap_three(self) -> None:
        edges = [dict(E_CAP_HUMAN), dict(E_CAP_A), dict(E_CAP_B), dict(E_CAP_D)]
        out = build_lookup(_all_nodes(), edges, CARD_IDS)
        pr = out["entries"]["math-101"]
        assert len(pr) == 3
        assert pr[0]["id"] == "math-103"          # human_reviewed 优先
        assert pr[1]["id"] == "math-102"          # hard 次之
        # c3/c4 同级时按先修卡 id 字典序兜底：math-100 留下，math-101 被截断
        assert pr[2]["id"] == "math-100"
        assert all(e["id"] != "math-101" for e in pr)

    def test_deterministic_output(self) -> None:
        edges = [dict(E_HARD), dict(E_SOFT), dict(E_CAP_HUMAN), dict(E_CAP_A), dict(E_CAP_D)]
        a = json.dumps(build_lookup(_all_nodes(), edges, CARD_IDS), sort_keys=True)
        b = json.dumps(build_lookup(list(reversed(_all_nodes())), list(reversed(edges)), CARD_IDS),
                       sort_keys=True)
        assert a == b

    def test_meta_fields(self) -> None:
        out = build_lookup(_all_nodes(), [dict(E_HARD)], CARD_IDS, now="2026-12-20T00:00:00")
        assert out["version"] == 1
        assert out["generated_at"] == "2026-12-20T00:00:00"
        assert "prerequisites_for" in out["source"]


class TestMergePrereq:
    def _lookup(self) -> dict:
        return build_lookup(_all_nodes(), [dict(E_HARD), dict(E_SOFT)], CARD_IDS)

    def test_hit_overrides_prerequisites(self) -> None:
        view = {"id": "math-100", "title": "一元二次方程", "prerequisites": []}
        merged = merge_prereq_into_view(view, "math-100", self._lookup())
        assert len(merged["prerequisites"]) == 2
        assert merged["prerequisites"][0]["strength"] == "hard"

    def test_miss_keeps_original(self) -> None:
        view = {"id": "math-999", "prerequisites": [{"id": "authored-1"}]}
        merged = merge_prereq_into_view(view, "math-999", self._lookup())
        assert merged["prerequisites"] == [{"id": "authored-1"}]

    def test_empty_lookup_no_side_effect(self) -> None:
        view = {"id": "math-100", "prerequisites": []}
        merged = merge_prereq_into_view(view, "math-100", {})
        assert merged["prerequisites"] == []

    def test_merge_does_not_mutate_lookup(self) -> None:
        lookup = self._lookup()
        before = json.dumps(lookup, sort_keys=True)
        merge_prereq_into_view({"id": "math-100", "prerequisites": []}, "math-100", lookup)
        assert json.dumps(lookup, sort_keys=True) == before


class TestFailOpen:
    def test_missing_file_returns_empty(self, tmp_path: Path) -> None:
        assert load_prereq_lookup(tmp_path / "nope.json") == {}

    def test_bad_json_returns_empty(self, tmp_path: Path) -> None:
        p = tmp_path / "prereq-lookup.json"
        p.write_text("{not json", encoding="utf-8")
        assert load_prereq_lookup(p) == {}

    def test_good_json_roundtrip(self, tmp_path: Path) -> None:
        p = tmp_path / "prereq-lookup.json"
        p.write_text(json.dumps({"version": 1, "entries": {"math-100": [{"id": "x"}]}}),
                     encoding="utf-8")
        out = load_prereq_lookup(p)
        assert out["entries"]["math-100"][0]["id"] == "x"


@pytest.mark.parametrize("bad", [None, "not-a-dict", {"entries": "oops"}])
def test_build_rejects_bad_nodes(bad) -> None:
    assert build_lookup(bad, [], CARD_IDS) == {}
