"""未命中题目遥测（2026-12-03 Phase 7 / L3：冷启动数据回流）。

知识卡库覆盖不到的题目 = 扩卡的真实缺口清单。四条解题链路 + 对话解题
在"未命中内置卡"时把题干落到本地 JSONL，供离线分析：
    data/knowledge_cards/unmatched.jsonl

设计约束：
- **纯本地**：只写 DEEPTUTOR_HOME（单家庭桌面应用，题干不出本机）；
- **静默失败**：遥测故障绝不挡讲题/生成主链路；
- **会话内去重**：同一题干同链路一次对话里只记一次（内存 LRU）；
- **限量**：单条题干截断 200 字；文件超 2MB 轮转（unmatched.jsonl.1）。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections import OrderedDict
from pathlib import Path

logger = logging.getLogger(__name__)

_MAX_TEXT = 200
_ROTATE_BYTES = 2 * 1024 * 1024
_DEDUPE_KEEP = 256

_SEEN: "OrderedDict[str, None]" = OrderedDict()

_FIELDS = ("ts", "source", "band", "subject", "text_hash", "text")


def _path(path: str | os.PathLike | None = None) -> Path:
    if path:
        return Path(path)
    base = os.environ.get("DEEPTUTOR_HOME") or "."
    return Path(base) / "data" / "knowledge_cards" / "unmatched.jsonl"


def _seen_key(text: str, source: str) -> str:
    return hashlib.sha1(f"{source}::{text}".encode("utf-8")).hexdigest()


def log_unmatched(
    question_text: str,
    *,
    source: str = "",
    band: str = "",
    subject: str = "",
    path: str | os.PathLike | None = None,
) -> bool:
    """记录一条未命中题干。成功返回 True；静默失败返回 False。

    ``path`` 仅供测试注入；生产走 DEEPTUTOR_HOME/data/knowledge_cards/。
    """
    text = str(question_text or "").strip()
    if not text:
        return False
    key = _seen_key(text[:_MAX_TEXT], str(source or ""))
    if key in _SEEN:
        _SEEN.move_to_end(key)
        return False
    _SEEN[key] = None
    while len(_SEEN) > _DEDUPE_KEEP:
        _SEEN.popitem(last=False)
    try:
        target = _path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if target.is_file() and target.stat().st_size >= _ROTATE_BYTES:
                target.replace(target.with_suffix(".jsonl.1"))
        except OSError:  # noqa: BLE001 — 轮转失败不影响追加
            pass
        record = {
            "ts": round(time.time(), 3),
            "source": str(source or "")[:40],
            "band": str(band or "")[:20],
            "subject": str(subject or "")[:20],
            "text_hash": hashlib.sha1(text.encode("utf-8")).hexdigest()[:16],
            "text": text[:_MAX_TEXT],
        }
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return True
    except Exception:  # noqa: BLE001 — 遥测绝不挡主链路
        logger.debug("unmatched telemetry write failed", exc_info=True)
        return False


def read_unmatched(path: str | os.PathLike | None = None) -> list[dict]:
    """读回未命中清单（扩卡分析用）；损坏行跳过。"""
    target = _path(path)
    if not target.is_file():
        return []
    out: list[dict] = []
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


__all__ = ["log_unmatched", "read_unmatched"]
