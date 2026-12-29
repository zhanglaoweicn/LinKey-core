"""MistakeStore —— 错题存储层（WP4 T4.2）。

JSON 文件落盘（data-home/mistakes/mistakes.json），进程内互斥锁保护；
图片等大文件放同目录（snapshot_path 存相对文件名）。CRUD + 过滤 + 导出。
数据量级：单家庭数百条——文件存储足够，不上数据库。
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from deeptutor.services.mistakes.models import Mistake, MistakeExport

# 每个请求都 new MistakeStore()——实例级锁挡不住跨实例并发（E 组修复，2026-11-07：
# 多 worker/多线程下 read-modify-write 全量覆盖会丢错题）。锁升级为**进程级按路径**；
# 跨进程仍靠 os.replace 原子替换兜底（单机桌面单进程是当前现实约束，已登记）。
_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.Lock] = {}


_CARD_ID_SUBJECT_RE = re.compile(
    r"^(?:sxp-)?(math|physics|chemistry|biology|geography|chinese|english|history|politics)-"
)


def _card_id_subject(card_id: str) -> str:
    """Return the subject encoded in a built-in card id, or ``""`` if unknown."""
    match = _CARD_ID_SUBJECT_RE.match(str(card_id or "").strip().lower())
    return match.group(1) if match else ""


def _repair_card_mapping(mistake: Mistake) -> bool:
    """Self-heal legacy mistakes whose card id belongs to another subject.

    Before the subject-locked alignment fix, a chemistry question could be
    linked to a math card by a broad keyword (e.g. "体积分数" → "分数"). When
    the encoded card subject clearly disagrees with the mistake subject, clear
    or re-align it; unknown id formats are left untouched.
    """
    subject = str(mistake.subject or "").strip().lower()
    card_subject = _card_id_subject(mistake.card_id)
    if not subject or subject == "other" or not card_subject:
        return False
    if (subject == "biology" and mistake.card_id == "sxp-biology-ff5d6c51de98"
            and "气孔导度" in mistake.question_text and "吸收量" in mistake.question_text):
        from deeptutor.services.knowledge_cards.store import get_card
        new = get_card("biology-s016")
        if new:
            old = (get_card(mistake.card_id) or {}).get("title")
            mistake.card_id = new["id"]
            mistake.knowledge_points = list(dict.fromkeys([new["title"]] + [p for p in mistake.knowledge_points if p != old]))
            return True
    if card_subject == subject:
        if not any(word in mistake.question_text for word in ("为什么", "说明", "解释")):
            return False
        from deeptutor.services.knowledge_cards.match import generic_prompt_overlap
        from deeptutor.services.knowledge_cards.store import get_card
        info = get_card(mistake.card_id) or {}
        old_title = str(info.get("title") or "")
        if not generic_prompt_overlap(mistake.question_text, old_title):
            return False
        replacement = align_card_id(mistake)
        if replacement == mistake.card_id:
            return False
        mistake.card_id = replacement
        mistake.knowledge_points = [kp for kp in mistake.knowledge_points if kp != old_title]
        return True
    new_id = align_card_id(mistake)
    mistake.card_id = new_id
    if new_id:
        try:
            from deeptutor.services.knowledge_cards.store import get_card

            info = get_card(new_id) or {}
            title = str(info.get("title") or info.get("name") or "").strip()
            mistake.knowledge_points = [title] if title else []
        except Exception:  # noqa: BLE001 — keep alignment even if title lookup fails
            mistake.knowledge_points = []
    else:
        mistake.knowledge_points = []
    return True


def align_card_id(mistake: Mistake) -> str:
    """错题 → 内置知识卡 id（2026-12-03 Phase 7 / L2 知识点对齐）。

    零 token 确定性归类；未命中返回空串——宁缺毋滥，与讲题块同一纪律。
    失败不阻塞入库（卡库缺失/损坏时错题照常落账）。
    """
    text = (mistake.question_text or "").strip()
    if not text:
        return ""
    try:
        from deeptutor.services.knowledge_cards.runtime_context import align_card_id as _align

        if mistake.subject == "biology" and "气孔导度" in text and "吸收量" in text:
            from deeptutor.services.knowledge_cards.store import get_card
            if get_card("biology-s016"):
                return "biology-s016"
        from deeptutor.services.biology_diagrams import topic
        from deeptutor.services.knowledge_cards.store import get_card
        bio = topic(text)
        if bio and get_card(bio):
            return bio
        return _align(text, mistake.subject)
    except Exception:  # noqa: BLE001 — 对齐失败不挡错题入库
        return ""


def _align_card_id(mistake: Mistake) -> None:
    if not mistake.card_id:
        mistake.card_id = align_card_id(mistake)


def _path_lock(path: Path) -> threading.Lock:
    key = str(path)
    with _LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = _PATH_LOCKS[key] = threading.Lock()
        return lock


class MistakeStore:
    def __init__(self, home: str | os.PathLike | None = None) -> None:
        home_dir = Path(home or os.environ.get("DEEPTUTOR_HOME") or ".")
        self.dir = home_dir / "mistakes"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "mistakes.json"
        self._lock = _path_lock(self.path)

    # ---- 存储 ---------------------------------------------------------------

    def _load(self) -> list[Mistake]:
        # A model call may have yielded to another store between get and update.
        # Always read the current file under the shared path lock.
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        return [Mistake.model_validate(m) for m in raw["mistakes"]]

    def _save(self, mistakes: list[Mistake]) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        payload = {"updated_at": time.time(), "mistakes": [m.model_dump(mode="json") for m in mistakes]}
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---- CRUD ----------------------------------------------------------------

    def add(self, mistake: Mistake) -> Mistake:
        _repair_card_mapping(mistake)
        _align_card_id(mistake)   # 知识卡对齐（Phase 7/L2）：所有入库来源统一走这里
        with self._lock:
            mistakes = self._load()
            mistakes.append(mistake)
            self._save(mistakes)
        return mistake

    def get(self, mistake_id: str) -> Mistake | None:
        with self._lock:
            for m in self._load():
                if m.id == mistake_id:
                    return m
        return None

    def update(self, mistake: Mistake, *, expected_revision: str | None = None) -> bool:
        """整体替换（按 id）。调用方先 get 再改字段后传入；自动 touch。"""
        with self._lock:
            mistakes = self._load()
            for i, m in enumerate(mistakes):
                if m.id == mistake.id:
                    if expected_revision is not None and (str(m.updated_at) != expected_revision or m.child_id != mistake.child_id):
                        return False
                    mistake.touch()
                    mistakes[i] = mistake
                    self._save(mistakes)
                    return True
        return False

    def delete(self, mistake_id: str) -> bool:
        with self._lock:
            mistakes = self._load()
            before = len(mistakes)
            mistakes = [m for m in mistakes if m.id != mistake_id]
            if len(mistakes) != before:
                self._save(mistakes)
                return True
        return False

    # ---- 查询 ------------------------------------------------------------------

    def list(
        self,
        *,
        child_id: str | None = None,
        status: str | None = None,
        error_tag: str | None = None,
        due_only: bool = False,
        repair: bool = True,
        now: float | None = None,
    ) -> list[Mistake]:
        with self._lock:
            items = list(self._load())
            repaired = False
            if repair:
                for mistake in items:
                    if _repair_card_mapping(mistake):
                        repaired = True
            if repaired:
                self._save(items)
        if child_id:
            items = [m for m in items if m.child_id == child_id]
        if status:
            items = [m for m in items if m.status == status]
        if error_tag:
            items = [m for m in items if error_tag in m.tag_values()]
        if due_only:
            items = [m for m in items if m.is_due(now)]
        items.sort(key=lambda m: m.created_at, reverse=True)
        return items

    def count_by_tag(self, *, child_id: str | None = None) -> dict[str, int]:
        """错因聚类计数（家长周报的"建模失败 8 次，集中在分数倍数关系"数据源）。"""
        counts: dict[str, int] = {}
        for m in self.list(child_id=child_id):
            for tag in m.tag_values():
                counts[tag] = counts.get(tag, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))

    # ---- 快照文件与导出 ----------------------------------------------------------

    def save_snapshot(self, mistake_id: str, filename: str, data: bytes) -> str:
        """保存高拍仪原图/裁切，返回相对文件名（存入 Mistake.snapshot_path）。"""
        safe = f"{mistake_id}-{Path(filename).name}"
        (self.dir / safe).write_bytes(data)
        return safe

    def read_snapshot(self, rel_path: str) -> bytes | None:
        p = self.dir / Path(rel_path).name
        return p.read_bytes() if p.exists() else None

    def export(self, *, child_id: str | None = None) -> MistakeExport:
        items = self.list(child_id=child_id)
        return MistakeExport(count=len(items), mistakes=items)
