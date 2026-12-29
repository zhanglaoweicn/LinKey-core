"""学习打卡（2026-11-16）：每日一次、连续天数、月历数据 + 名言警句。

存储：``<runtime home>/data/user/checkins.json``
──────────────
{"checkins": {"2026-11-16": {"ts": <epoch>, "quote": "…"}}}

设计口径：
- 每日一次幂等——同一天重复打卡返回已打标记与同一句名言（不重复计天）。
- streak 按自然日连续计算（今天打没打都从"今天或昨天"往前数，防止
  今天还没打卡就显示断掉——孩子早上打开应用时 streak 不应清零）。
- 名言警句从内置池按 (child_id + date) 稳定散列选取——同一天同一句，
  无需 LLM（打卡是高频行为，绝不该为一句鼓励消耗 token）。
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

_QUOTES = [
    "不积跬步，无以至千里。——荀子",
    "业精于勤，荒于嬉。——韩愈",
    "读书破万卷，下笔如有神。——杜甫",
    "宝剑锋从磨砺出，梅花香自苦寒来。",
    "纸上得来终觉浅，绝知此事要躬行。——陆游",
    "知之者不如好之者，好之者不如乐之者。——孔子",
    "千里之行，始于足下。——老子",
    "锲而不舍，金石可镂。——荀子",
    "黑发不知勤学早，白首方悔读书迟。——颜真卿",
    "少年易老学难成，一寸光阴不可轻。——朱熹",
    "学而不思则罔，思而不学则殆。——孔子",
    "天才就是百分之一的灵感加百分之九十九的汗水。——爱迪生",
    "书籍是人类进步的阶梯。——高尔基",
    "科学没有国界，科学家却有国界。——巴甫洛夫",
    "路漫漫其修远兮，吾将上下而求索。——屈原",
    "会当凌绝顶，一览众山小。——杜甫",
    "长风破浪会有时，直挂云帆济沧海。——李白",
    "天行健，君子以自强不息。——《周易》",
    "专心致志，以事其业。——韩愈",
    "好奇心是学业的种子。——爱因斯坦",
    "每天进步一点点，积累就是奇迹。",
    "你现在偷的每一个懒，都是给未来挖的坑。",
    "坚持不是长跑，是一次次把今天过好。",
    "把不会的题吃掉，你就又长大了一岁。",
    "今天的你，比昨天的你多懂了一道题。",
    "错题不可怕，可怕的是不再看它一眼。",
    "写下来的错，比想过的对更有价值。",
    "慢慢来，比较快。",
    "复习是记忆的影子，走一遍就深一分。",
    "把简单的事做到极致，就是了不起。",
]


def _data_path() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    d = get_runtime_home() / "data" / "user"
    d.mkdir(parents=True, exist_ok=True)
    return d / "checkins.json"


def _load() -> dict[str, Any]:
    """读取打卡；兼容旧版全局结构并迁移到按档案分桶（2026-11-18）。

    旧：{"checkins": {"2026-11-16": {...}}}
    新：{"version": 2, "children": {"default": {"2026-11-16": {...}}}}
    """
    p = _data_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            children = data.get("children")
            if isinstance(children, dict):
                return data
            legacy = data.get("checkins")
            if isinstance(legacy, dict):
                migrated = {"version": 2, "children": {"default": legacy}}
                _save(migrated)
                return migrated
    except (OSError, ValueError):
        pass
    return {"version": 2, "children": {}}


def _save(data: dict[str, Any]) -> None:
    _data_path().write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _today_key() -> str:
    return date.today().isoformat()


def _pick_quote(child_id: str, day: str) -> str:
    digest = hashlib.sha256(f"{child_id}|{day}".encode("utf-8")).hexdigest()
    return _QUOTES[int(digest[:8], 16) % len(_QUOTES)]


def _streak(checkins: dict[str, Any]) -> int:
    """连续天数：从今天（已打卡）或昨天（今天未打卡）往前数。"""
    today = date.today()
    start = today if today.isoformat() in checkins else today - timedelta(days=1)
    count = 0
    day = start
    while day.isoformat() in checkins:
        count += 1
        day -= timedelta(days=1)
    return count


def _bucket(data: dict[str, Any], child_id: str) -> dict[str, Any]:
    child = str(child_id or "default")
    children = data.setdefault("children", {})
    bucket = children.get(child)
    if not isinstance(bucket, dict):
        bucket = {}
        children[child] = bucket
    return bucket


def history(child_id: str = "default") -> list[str]:
    """该档案的全部打卡日期（升序），供徽章计算最长连续/累计天数。"""
    return sorted(_bucket(_load(), child_id).keys())


_NOTE_LIMIT = 80


def _clean_note(note: Any) -> str:
    """一句感想：折叠空白，最多 80 字；空串表示不写。"""
    return " ".join(str(note or "").split())[:_NOTE_LIMIT]


def status(child_id: str = "default") -> dict[str, Any]:
    data = _load()
    checkins = _bucket(data, child_id)
    today = _today_key()
    month_prefix = today[:7]
    today_entry = checkins.get(today) or {}
    return {
        "ok": True,
        "today": today,
        "checked_today": today in checkins,
        "today_quote": today_entry.get("quote") or _pick_quote(child_id, today),
        "today_note": today_entry.get("note") or "",
        "streak": _streak(checkins),
        "total": len(checkins),
        "month_days": sorted(d for d in checkins if d.startswith(month_prefix)),
        "recent_days": sorted(
            [d for d in checkins if d >= (date.today() - timedelta(days=120)).isoformat()]
        ),
    }


def save_note(child_id: str = "default", note: Any = "") -> dict[str, Any]:
    """给今天的打卡补一句感想；只能写已经完成的打卡。"""
    data = _load()
    checkins = _bucket(data, child_id)
    today = _today_key()
    entry = checkins.get(today)
    if not isinstance(entry, dict):
        return {**status(child_id), "ok": False, "error": "not_checked_in"}
    cleaned = _clean_note(note)
    if cleaned:
        entry["note"] = cleaned
        entry["note_ts"] = int(time.time())
    else:
        entry.pop("note", None)
        entry.pop("note_ts", None)
    _save(data)
    return {**status(child_id), "ok": True, "today_note": cleaned}


def check_in(child_id: str = "default", note: Any = None) -> dict[str, Any]:
    data = _load()
    checkins = _bucket(data, child_id)
    today = _today_key()
    already = today in checkins
    if not already:
        entry: dict[str, Any] = {
            "ts": int(time.time()),
            "quote": _pick_quote(child_id, today),
        }
        cleaned = _clean_note(note)
        if cleaned:
            entry["note"] = cleaned
            entry["note_ts"] = int(time.time())
        checkins[today] = entry
        _save(data)
    elif note is not None:
        # 打卡幂等；同一天再次提交时可一并补/改一句感想
        entry = checkins.get(today)
        if isinstance(entry, dict):
            cleaned = _clean_note(note)
            if cleaned:
                entry["note"] = cleaned
                entry["note_ts"] = int(time.time())
            else:
                entry.pop("note", None)
                entry.pop("note_ts", None)
            _save(data)
    result = status(child_id)
    return {
        **result,
        "already": already,
        "quote": result.get("today_quote") or _pick_quote(child_id, today),
    }
