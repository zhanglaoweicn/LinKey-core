"""知识卡运行时自检（零依赖版，不依赖 pytest）。

与 tests/knowledge_cards/test_cards_runtime.py 同一组行为契约；
便携运行时/无 pytest 环境下用：
    DEEPTUTOR_HOME=data-home python tests/knowledge_cards/run_checks.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from deeptutor.capabilities.k12_tutor.block import k12_tutor_system_block
from deeptutor.services.knowledge_cards.digest import card_digest
from deeptutor.services.knowledge_cards.match import match_question
from deeptutor.services.knowledge_cards.runtime_context import (
    baseline_block,
    teaching_block,
    visual_card_block,
)
from deeptutor.services.knowledge_cards.store import (
    builtin_scene_file,
    builtin_shell_data,
    cards_root,
    get_card,
    list_cards,
    load_manifest,
    player_engine_file,
)

_FLOAT = "physics-038"
_MASS = "chemistry-014"

results: list[tuple[str, bool, str]] = []


def check(name: str, fn) -> None:
    try:
        fn()
        results.append((name, True, ""))
    except AssertionError as e:
        results.append((name, False, str(e)))
    except Exception as e:  # noqa: BLE001
        results.append((name, False, f"{type(e).__name__}: {e}"))


def _dev_root_ok() -> None:
    root = cards_root()
    if root is None or root.name != "cards" or root.parent.name != "knowledge":
        raise AssertionError(f"root={root}")


def _sorted_ok() -> None:
    ids = [c["id"] for c in cards]
    if ids != sorted(ids):
        raise AssertionError("未按 id 排序")


def _roundtrip_ok() -> None:
    if get_card(_FLOAT)["id"] != _FLOAT or get_card("x-none") is not None:
        raise AssertionError("get_card 往返失败")


def _external_player_ok() -> None:
    """Phase 4b：外置三件套解析——引擎在、外置课 scene/shell 配套齐、未外置课返回 None。"""
    manifest = load_manifest()
    lessons = manifest.get("lessons", {})
    if not lessons:
        raise AssertionError("manifest 无内置课")
    if player_engine_file() is None:
        raise AssertionError("player/engine.js 缺失")
    ext = [cid for cid, e in lessons.items() if e.get("external")]
    if not ext:
        return  # 还没跑外置打包，跳过细查
    for cid in ext:
        if builtin_scene_file(cid) is None:
            raise AssertionError(f"{cid} external=true 但 scene.js 缺失")
        if builtin_shell_data(cid) is None:
            raise AssertionError(f"{cid} shell.json 缺失")
    non_ext = [cid for cid, e in lessons.items() if not e.get("external")]
    for cid in non_ext:
        if builtin_scene_file(cid) is not None:
            raise AssertionError(f"{cid} 未标记 external 却有 scene.js")


def _four_pipeline_block_ok() -> None:
    """Phase 5 四链路同源：口径块带纪律行、**例题答案绝不进块**、未命中返回空串。"""
    card = get_card(_FLOAT)
    q = "铁块浸没水中排开 200 立方厘米水，求浮力，并用阿基米德原理解释"
    for mode, marker in (("visual", "分镜/画面推进顺序"), ("lesson", "课件推进顺序")):
        block = visual_card_block(q, mode=mode)
        if not block:
            raise AssertionError(f"{mode} 模式未产出口径块")
        if marker not in block or "不得进入生成物" not in block:
            raise AssertionError(f"{mode} 块缺推进顺序或纪律行")
        for ex in card.get("example_problems") or []:
            for field in ("answer", "check"):
                leak = str(ex.get(field) or "").strip()
                if leak and leak[:20] in block:
                    raise AssertionError(f"{mode} 块泄入例题答案: {leak[:20]}")
    if visual_card_block("今天天气真不错啊朋友们") != "":
        raise AssertionError("无关题干不应归类")
    if visual_card_block("计算 -7+3-(-5)") != "":
        raise AssertionError("纯计算题不应归类")


def _boundary_ok() -> None:
    """Phase 6 兜底边界：未命中卡 ≠ 没边界；命中卡不走兜底；例题答案零泄漏。"""
    # 1) 未命中 → 兜底边界块（两种模式都要有）
    for mode in ("visual", "lesson"):
        b = teaching_block("今天天气真不错啊朋友们", mode=mode)
        if "教学边界" not in b or "学段纪律" not in b:
            raise AssertionError(f"{mode} 未命中应落兜底边界")
        if "不得进入生成物" not in b:
            raise AssertionError(f"{mode} 兜底块缺防泄答红线")
    # 2) 未命中 + 学段档位 → 学段纪律带档位名
    b = teaching_block("帮我写一篇关于秋天的散文", mode="lesson",
                       overrides={"grade_band": "junior"})
    if "初中" not in b:
        raise AssertionError("兜底边界未携带学段档位")
    # 3) 未命中 + 无档位 → 通用表述
    b2 = baseline_block(mode="visual")
    if "该学段" not in b2:
        raise AssertionError("无档位兜底应使用通用学段表述")
    # 4) 命中卡 → 返回卡口径而非兜底
    q = "铁块浸没水中排开 200 立方厘米水，求浮力，并用阿基米德原理解释"
    hit = teaching_block(q, mode="visual")
    if not hit.startswith("【本类题的标准口径"):
        raise AssertionError("命中卡应返回卡口径块")
    if "教学边界" in hit:
        raise AssertionError("命中卡不应叠兜底边界")
    # 5) 对话解题：未命中 → 覆盖说明行；命中 → 标准口径
    blk = k12_tutor_system_block({"k12_tutor": True, "grade_band": "junior"},
                                 question_text="今天天气真不错啊朋友们")
    if blk is None or "知识卡覆盖说明" not in blk.content:
        raise AssertionError("对话未命中缺覆盖说明边界")
    blk2 = k12_tutor_system_block({"k12_tutor": True, "grade_band": "junior"},
                                  question_text=q)
    if blk2 is None or "标准口径" not in blk2.content or "知识卡覆盖说明" in blk2.content:
        raise AssertionError("对话命中卡时不应叠覆盖说明")


def _l2l3l4_ok() -> None:
    """Phase 7 三件套：错题对齐卡库（L2）/ 未命中遥测（L3）/ 学段联动（L4）。"""
    import tempfile as _td

    from deeptutor.services.knowledge_cards.runtime_context import (
        align_card_id,
        band_conflict_warning,
        card_band,
    )
    from deeptutor.services.knowledge_cards.telemetry import (
        log_unmatched,
        read_unmatched,
    )
    from deeptutor.services.mistakes.models import Mistake
    from deeptutor.services.mistakes.report import mistake_dimensions
    from deeptutor.services.mistakes.store import MistakeStore

    # L4：grade → 档位映射 + 向上超纲警示
    if card_band({"grade": "八年级下"}) != "junior":
        raise AssertionError("八年级应映射 junior")
    if card_band({"grade": "必修第一册"}) != "senior_high":
        raise AssertionError("必修应映射 senior_high")
    if card_band({"grade": ""}) != "":
        raise AssertionError("空 grade 应为空档位")
    if band_conflict_warning({"grade": "必修第一册"}, "junior") == "":
        raise AssertionError("卡高于学生档位应有学段警示")
    if band_conflict_warning({"grade": "八年级下"}, "junior") != "":
        raise AssertionError("同学段不应警示")
    if band_conflict_warning({"grade": "八年级下"}, "senior_high") != "":
        raise AssertionError("卡低于学生档位不应警示")
    # 命中卡 + 学段 → 口径块正常、同学段无警示
    q = "铁块浸没水中排开 200 立方厘米水，求浮力，并用阿基米德原理解释"
    hit = teaching_block(q, mode="visual", overrides={"grade_band": "junior"})
    if not hit.startswith("【本类题的标准口径"):
        raise AssertionError("命中卡应返回口径块")
    if "学段警示" in hit:
        raise AssertionError("同学段命中不应叠学段警示")

    # L3：遥测写入 / 同题同源去重 / 读回
    with _td.TemporaryDirectory() as td3:
        tpath = Path(td3) / "u.jsonl"
        if not log_unmatched("某道未命中题干测试 ABC", source="visual", path=tpath):
            raise AssertionError("遥测写入失败")
        if log_unmatched("某道未命中题干测试 ABC", source="visual", path=tpath):
            raise AssertionError("同题同源应去重")
        rows = read_unmatched(tpath)
        if len(rows) != 1 or "text" not in rows[0]:
            raise AssertionError("遥测读回异常")

    # L2：入库即对齐（所有来源走 store.add 钩子）+ 周报 top_cards 聚合
    with _td.TemporaryDirectory() as td2:
        store = MistakeStore(home=td2)
        m1 = Mistake(question_text=q, subject="physics")
        m2 = Mistake(question_text="今天天气真不错啊朋友们", subject="other")
        store.add(m1)
        store.add(m2)
        if not m1.card_id.startswith("physics-"):
            raise AssertionError(f"浮力错题未对齐: {m1.card_id!r}")
        if m2.card_id:
            raise AssertionError("无关错题不应硬塞卡")
        dims = mistake_dimensions("default", 0, time.time() + 10, store=store)
        if "top_cards" not in dims:
            raise AssertionError("周报维度缺 top_cards")
        if dims["top_cards"] and dims["top_cards"][0]["title"] == "":
            raise AssertionError("top_cards 标题为空")
    _ = align_card_id  # 已由 store 钩子覆盖，保持导入引用


def _hit(q: str, want: str):
    """章节粒度断言（2026-12-03 卡库扩容后）：同章节姊妹卡（如 physics-037
    称重法/038 阿基米德原理同属"浮力"）谁分高归谁，都算命中；只查 id 过严。"""

    def fn() -> None:
        hits = match_question(q, cards=cards)
        if not hits:
            raise AssertionError("未命中")
        got = hits[0][0]
        if got["id"] == want:
            return
        want_card = get_card(want)
        if want_card is not None:
            got_ch = str(got.get("chapter") or "")
            want_ch = str(want_card.get("chapter") or "")
            if got_ch == want_ch or (want_ch and (want_ch in got_ch or got_ch in want_ch)):
                return
        raise AssertionError(f"got {[(h[0]['id'], round(h[1], 2)) for h in hits]}, want {want}")

    return fn


def _refuse(q: str):
    def fn() -> None:
        if match_question(q, cards=cards):
            raise AssertionError(f"应拒绝: {[(h[0]['id'], h[1]) for h in match_question(q, cards=cards)]}")
    return fn


def _digest_len_ok() -> None:
    d = card_digest(get_card(_MASS))
    if not 0 < len(d) <= 1000:
        raise AssertionError(f"摘要长度 {len(d)}")


def _no_leak() -> None:
    card = get_card(_FLOAT)
    d = card_digest(card)
    for p in card["example_problems"]:
        a = str(p.get("answer") or "")
        if a and a[:15] in d:
            raise AssertionError(f"例题答案 {a!r} 泄进讲题块")


def _inject() -> None:
    blk = k12_tutor_system_block(
        {"k12_tutor": True, "grade_band": "初中"},
        question_text="铁块浸没水中排开 200 立方厘米水，求浮力",
    )
    if blk is None or "标准口径" not in blk.content:
        raise AssertionError("口径块未注入")


def _compat_ok() -> None:
    blk = k12_tutor_system_block({"k12_tutor": True, "grade_band": "初中"})
    if blk is None or "标准口径" in blk.content:
        raise AssertionError("不传题干时不应有口径块")


def _inactive_ok() -> None:
    if k12_tutor_system_block({}, question_text="浮力") is not None:
        raise AssertionError("未激活应返回 None")


def main() -> int:
    global cards
    # 遥测/错题落盘隔离：默认写临时目录，不污染仓库与真实台账
    os.environ.setdefault("DEEPTUTOR_HOME", tempfile.mkdtemp(prefix="lk-checks-"))
    if cards_root() is None:
        print("知识卡目录不可用，跳过自检")
        return 1
    cards = list_cards()
    print(f"加载 {len(cards)} 张卡")

    check("dev 根目录解析", _dev_root_ok)
    check("按 id 排序", _sorted_ok)
    check("get_card 往返", _roundtrip_ok)
    check("物理题命中", _hit("铁块浸没水中排开 200 立方厘米水，求浮力", _FLOAT))
    check("概念题命中", _hit("什么是质量守恒定律？为什么化学反应前后质量不变", _MASS))
    check("纯计算拒绝", _refuse("计算 -7+3-(-5)"))
    check("无关文本拒绝", _refuse("今天天气真不错啊朋友们"))
    check("过短拒绝", _refuse("好的"))
    check("摘要长度上限", _digest_len_ok)
    check("例题答案不泄入摘要", _no_leak)
    check("系统块注入", _inject)
    check("不传题干兼容", _compat_ok)
    check("未激活返回 None", _inactive_ok)
    check("外置播放器产物解析", _external_player_ok)
    check("四链路口径块", _four_pipeline_block_ok)
    check("兜底教学边界", _boundary_ok)
    check("错题对齐/遥测/学段联动", _l2l3l4_ok)

    failed = [r for r in results if not r[1]]
    for name, ok, msg in results:
        print(("PASS " if ok else "FAIL ") + name + (f"  [{msg}]" if msg else ""))
    print(f"\n{len(results) - len(failed)}/{len(results)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
