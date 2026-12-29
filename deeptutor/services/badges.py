"""成长徽章（2026-11-18，本地学习档案）。

不是积分/排行榜：徽章只记录行为——打卡节奏、错题复盘、方法稳定。
每个档案独立计算与持久化，不做跨档案比较。

存储：``<runtime home>/data/user/badges.json``
```
{"children": {"default": {"initialized": true,
                          "badges": {"streak_3": {"earned_at": 1690000000}}}}}
```

计算口径：
- 习惯族：打卡日期（连续/本月累计）
- 复盘族：错题本里是否已有题
- 方法族：错题毕业数 / 单题最长连对
首次计算（历史用户）只补发徽章、不产生“新解锁”提示，避免一次弹一堆。
"""

from __future__ import annotations

from datetime import date
import json
import time
from pathlib import Path
from typing import Any

_BADGES: tuple[dict[str, Any], ...] = (
    {
        "id": "first_checkin",
        "name": "启程",
        "family": "habit",
        "target": 1,
        "unit": "天",
        "description": "完成第一次学习打卡",
    },
    {
        "id": "streak_3",
        "name": "三日成习",
        "family": "habit",
        "target": 3,
        "unit": "天",
        "description": "连续 3 天完成学习打卡",
    },
    {
        "id": "streak_7",
        "name": "一周不断",
        "family": "habit",
        "target": 7,
        "unit": "天",
        "description": "连续 7 天完成学习打卡",
    },
    {
        "id": "month_10",
        "name": "稳定节奏",
        "family": "habit",
        "target": 10,
        "unit": "天",
        "description": "本月累计 10 天打卡（不要求连续）",
    },
    {
        "id": "first_mistake",
        "name": "开始复盘",
        "family": "review",
        "target": 1,
        "unit": "道",
        "description": "把第一道题收进错题本",
    },
    {
        "id": "first_mastered",
        "name": "第一枚方法勋章",
        "family": "method",
        "target": 1,
        "unit": "道",
        "description": "第一道错题复习毕业",
    },
    {
        "id": "mastered_3",
        "name": "错题清道夫",
        "family": "method",
        "target": 3,
        "unit": "道",
        "description": "累计 3 道错题复习毕业",
    },
    {
        "id": "master_streak_2",
        "name": "方法成型",
        "family": "method",
        "target": 2,
        "unit": "次",
        "description": "同一道错题到期复习连续答对 2 次",
    },
    {
        "id": "variant_first",
        "name": "同类首练",
        "family": "method",
        "target": 1,
        "unit": "道",
        "description": "第一次练同知识点变式",
    },
    {
        "id": "variant_6",
        "name": "同类六练",
        "family": "method",
        "target": 6,
        "unit": "道",
        "description": "累计完成 6 道同知识点变式",
    },
)


def _path() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    p = get_runtime_home() / "data" / "user" / "badges.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("children"), dict):
            migrated = False
            for entry in data["children"].values():
                if not isinstance(entry, dict) or not isinstance(entry.get("badges"), dict):
                    continue
                old = entry["badges"].pop("master_streak_3", None)
                if old is not None:
                    entry["badges"].setdefault("master_streak_2", old)
                    migrated = True
            if migrated:
                _save(data)
            return data
    except (OSError, ValueError):
        pass
    return {"children": {}}


def _save(data: dict[str, Any]) -> None:
    try:
        _path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _max_streak(days: list[str]) -> int:
    best = 0
    current = 0
    previous: date | None = None
    for raw in sorted(days):
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            continue
        if previous is not None and (day - previous).days == 1:
            current += 1
        else:
            current = 1
        previous = day
        best = max(best, current)
    return best


def _metrics(child_id: str) -> dict[str, int]:
    from deeptutor.services import checkin

    days = checkin.history(child_id)
    month_prefix = date.today().isoformat()[:7]
    month_days = sum(1 for d in days if d.startswith(month_prefix))
    max_streak = _max_streak(days)

    collected = 0
    resolved = 0
    max_master = 0
    variant_total = 0
    variant_correct = 0
    try:
        from deeptutor.services.mistakes.store import MistakeStore

        for mistake in MistakeStore().list(child_id=child_id):
            collected += 1
            status = getattr(mistake, "status", "")
            status_value = str(getattr(status, "value", status))
            if status_value == "resolved":
                resolved += 1
            try:
                max_master = max(max_master, int(getattr(mistake, "master_streak", 0) or 0))
            except (TypeError, ValueError):
                continue
    except Exception:  # noqa: BLE001 — 错题库异常不阻塞打卡徽章
        pass

    try:
        from deeptutor.services.practice_log import PracticeLog

        for event in PracticeLog()._all(child_id=child_id):
            if event.get("kind") != "variant_result":
                continue
            variant_total += 1
            if event.get("result") == "correct":
                variant_correct += 1
    except Exception:  # noqa: BLE001 — 变式日志异常不阻塞徽章
        pass

    return {
        "checkin_count": len(days),
        "month_days": month_days,
        "max_streak": max_streak,
        "collected": collected,
        "resolved": resolved,
        "max_master": max_master,
        "variant_total": variant_total,
        "variant_correct": variant_correct,
    }


def _current(badge_id: str, metrics: dict[str, int]) -> int:
    if badge_id == "first_checkin":
        return metrics["checkin_count"]
    if badge_id in {"streak_3", "streak_7"}:
        return metrics["max_streak"]
    if badge_id == "month_10":
        return metrics["month_days"]
    if badge_id == "first_mistake":
        return metrics["collected"]
    if badge_id == "first_mastered":
        return metrics["resolved"]
    if badge_id == "mastered_3":
        return metrics["resolved"]
    if badge_id == "master_streak_2":
        return metrics["max_master"]
    if badge_id == "variant_first":
        return metrics["variant_total"]
    if badge_id == "variant_6":
        return metrics["variant_total"]
    return 0


def evaluate(child_id: str = "default") -> dict[str, Any]:
    """计算该档案的徽章；新达成的徽章持久化并返回 new 列表。"""
    child = str(child_id or "default")
    data = _load()
    children = data.setdefault("children", {})
    entry = children.get(child)
    if not isinstance(entry, dict):
        entry = {"initialized": False, "badges": {}}
        children[child] = entry
    if not isinstance(entry.get("badges"), dict):
        entry["badges"] = {}
    initialized = bool(entry.get("initialized"))

    metrics = _metrics(child)
    now = int(time.time())
    new: list[str] = []
    items: list[dict[str, Any]] = []
    changed = not initialized

    for badge in _BADGES:
        current = _current(str(badge["id"]), metrics)
        target = int(badge["target"])
        earned_record = entry["badges"].get(badge["id"])
        earned = isinstance(earned_record, dict) and bool(earned_record.get("earned_at"))
        if not earned and current >= target:
            entry["badges"][badge["id"]] = {"earned_at": now}
            earned = True
            changed = True
            if initialized:
                new.append(str(badge["id"]))
        items.append(
            {
                **badge,
                "current": current,
                "earned": earned,
                "earned_at": int((earned_record or {}).get("earned_at") or now)
                if earned
                else 0,
            }
        )

    if changed or not initialized:
        entry["initialized"] = True
        _save(data)

    earned_count = sum(1 for item in items if item["earned"])
    return {
        "ok": True,
        "badges": items,
        "earned_count": earned_count,
        "total": len(items),
        "new": new,
        "metrics": metrics,
    }


__all__ = ["evaluate"]
