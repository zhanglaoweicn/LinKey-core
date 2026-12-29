"""解题卡归档（plan 任务 C4 / 规格 10：解题结果进知识库）。

 LinKey 知识库归拢口径的内容轨第二层：教材（家长收进）之外，
 **解题卡**由系统在「被验证正确」的时点自动写——mark-solved（讲完
 KP 回写）与 mark-verdict correct（老师判等兜底，顺带把错题本里相似
 题置 resolved）。卡进学生「教材库」的 ``raw/solve-cards/``，供
 问林老师 rag 相似题召回（"这题和你周二讲对的那道同类"）与未来
 靶向卷统计「已掌握题型」。

设计纪律：
- **指纹即幂等**：文件名 = ``solve-{sha1[:12]}.md``，同题重讲覆盖
  更新不新增——去重在卡层做，不赌底层入库去重。
- **失败开放**：库不存在/不可写/索引失败一律静默（返回 False），
  绝不阻塞讲题主流程；raw 文件是权威归档，索引由 reindex 自然补上。
- **只写卡不碰结构轨**：错题台账/掌握度走 DB（确定性查询），卡是
  内容轨，两条轨互不污染（归拢口径铁律）。
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

STUDENT_KB_NAME = "教材库"
_CARDS_SUBDIR = Path("raw") / "solve-cards"


def card_filename(fingerprint: str) -> str:
    """Stable per-fingerprint filename — the dedupe mechanism itself."""
    digest = hashlib.sha1(fingerprint.strip().encode("utf-8")).hexdigest()[:12]
    return f"solve-{digest}.md"


def build_solve_card(
    *,
    fingerprint: str,
    method: str,
    kps: list[str],
    source: str,
    verdict: str,
) -> str:
    """Render one Markdown card. kind 标记让弹层列表可区分教材与卡。"""
    lines = ["【解题卡】", "kind: solve-card", f"判定：{verdict}"]
    lines.append(f"日期：{datetime.now().strftime('%Y-%m-%d')}")
    lines.append(f"题面：{fingerprint.strip()}")
    method = (method or "").strip()
    if method:
        lines.append(f"方法：{method}")
    kps = [kp for kp in (kps or []) if str(kp).strip()]
    if kps:
        lines.append(f"知识点：{'、'.join(kps)}")
    source = (source or "").strip()
    if source:
        lines.append(f"来源：{source}")
    return "\n".join(lines) + "\n"


def archive_solve_card(
    kb_name: str,
    *,
    fingerprint: str,
    card_md: str,
    base_dir: Path | str | None = None,
) -> bool:
    """Write/update one card under ``<kb>/raw/solve-cards/``.

    Returns True when the card file is on disk (written or updated),
    False when archived nowhere — callers treat False as silent skip.
    Indexing is deliberately NOT triggered here: a fresh card lands in
    raw and enters the index on the next ingest/reindex cycle, keeping
    the hot path free of embedding calls.
    """
    try:
        root = Path(base_dir) if base_dir is not None else _default_base_dir()
        kb_dir = root / kb_name
        if not kb_dir.exists():
            logger.info("solve-card skip: KB '%s' does not exist", kb_name)
            return False
        cards_dir = kb_dir / _CARDS_SUBDIR
        cards_dir.mkdir(parents=True, exist_ok=True)
        target = cards_dir / card_filename(fingerprint)
        target.write_text(card_md, encoding="utf-8")
        return True
    except Exception:  # noqa: BLE001 — 归档失败绝不阻塞讲题
        logger.warning("solve-card archive failed", exc_info=True)
        return False


def _default_base_dir() -> Path:
    from deeptutor.knowledge.add_documents import DEFAULT_BASE_DIR

    return Path(DEFAULT_BASE_DIR)
