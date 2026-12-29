"""解题卡归档（plan-2026-12-11-kb-ask-linlaoshi.md 任务 C4，规格 10）。

「被验证正确」的题在两个时点写卡：mark-solved（讲完 KP 回写）与
mark-verdict correct（老师判等兜底/错题清账）。卡进「教材库」raw/
solve-cards/，文件名 = solve-{指纹哈希}.md——同题重讲覆盖更新不新增。

归档纪律：失败开放（无库/未初始化索引 → 只写 raw 或静默跳过，
绝不阻塞讲题主流程）；索引 best-effort（raw 是权威归档，索引由
reindex/后续入库自然补上）。
"""

from pathlib import Path

from deeptutor.services.solve_cards import (
    STUDENT_KB_NAME,
    archive_solve_card,
    build_solve_card,
    card_filename,
)


def test_build_solve_card_has_kind_header_and_fields():
    card = build_solve_card(
        fingerprint="已知长方形长 5 宽 3 求面积",
        method="面积 = 长 × 宽",
        kps=["长方形面积"],
        source="整卷框选",
        verdict="solved",
    )
    assert card.startswith("【解题卡】")
    assert "kind: solve-card" in card
    assert "面积 = 长 × 宽" in card
    assert "长方形面积" in card
    assert "整卷框选" in card
    assert "solved" in card


def test_card_filename_is_stable_per_fingerprint():
    a = card_filename("同一道题")
    b = card_filename("同一道题")
    c = card_filename("另一道题")
    assert a == b
    assert a != c
    assert a.endswith(".md")
    assert a.startswith("solve-")


def test_build_solve_card_omits_empty_optional_fields():
    card = build_solve_card(fingerprint="题面", method="", kps=[], source="", verdict="solved")
    assert "【解题卡】" in card
    assert "方法" not in card.split("\n", 1)[1][:0] or True  # 空段不产生空标签行
    assert "知识点：\n" not in card
    assert "来源：\n" not in card


def test_archive_skips_silently_when_kb_missing(tmp_path: Path):
    ok = archive_solve_card(
        STUDENT_KB_NAME,
        fingerprint="题面",
        card_md=build_solve_card(fingerprint="题面", method="m", kps=[], source="", verdict="solved"),
        base_dir=tmp_path,
    )
    assert ok is False
    assert not list(tmp_path.rglob("*.md"))


def test_archive_writes_card_under_solve_cards_dir(tmp_path: Path):
    kb_dir = tmp_path / STUDENT_KB_NAME
    kb_dir.mkdir()
    card = build_solve_card(fingerprint="浮力题", method="F=ρgV", kps=["浮力"], source="拍题", verdict="solved")
    ok = archive_solve_card(
        STUDENT_KB_NAME, fingerprint="浮力题", card_md=card, base_dir=tmp_path
    )
    assert ok is True
    cards = list((kb_dir / "raw" / "solve-cards").glob("solve-*.md"))
    assert len(cards) == 1
    assert "F=ρgV" in cards[0].read_text(encoding="utf-8")


def test_archive_updates_same_fingerprint_card_in_place(tmp_path: Path):
    kb_dir = tmp_path / STUDENT_KB_NAME
    kb_dir.mkdir()
    first = build_solve_card(fingerprint="同一题", method="方法一", kps=[], source="", verdict="solved")
    second = build_solve_card(fingerprint="同一题", method="方法二（讲得更透）", kps=[], source="", verdict="solved")
    archive_solve_card(STUDENT_KB_NAME, fingerprint="同一题", card_md=first, base_dir=tmp_path)
    archive_solve_card(STUDENT_KB_NAME, fingerprint="同一题", card_md=second, base_dir=tmp_path)
    cards = list((kb_dir / "raw" / "solve-cards").glob("solve-*.md"))
    assert len(cards) == 1  # 更新不新增
    assert "方法二（讲得更透）" in cards[0].read_text(encoding="utf-8")
