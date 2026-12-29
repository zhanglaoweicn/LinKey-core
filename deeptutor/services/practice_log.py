"""练习事件日志（P0-3：学生端学习行为的最小落盘）。

JSONL 逐行追加（data-home/practice/events.jsonl），一行一个事件：
    {"ts": 1762000000.0, "kind": "problem_graded", "title": "...", "result": "wrong"}

事件种类：
- problem_graded  作业判分一次（/homework/grade）
- review_result   复习结果一次（review.record_review_result）
- focus_beat      学生端书桌心跳一分钟（/k12/practice/beat）

家长端 /api/k12/parent/summary 的 today / week / timeline 全部由此聚合。
诚实原则：没有事件的天不出数（家长端显示"无记录"而不是 0）；minutes 只统计
心跳，做题不折算时长（不臆造数据）。
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


def _local_date(ts: float) -> str:
    return datetime.fromtimestamp(ts).astimezone().strftime("%Y-%m-%d")


def _hhmm(ts: float) -> str:
    return datetime.fromtimestamp(ts).astimezone().strftime("%H:%M")


class PracticeLog:
    def __init__(self, home: str | os.PathLike | None = None) -> None:
        home_dir = Path(home or os.environ.get("DEEPTUTOR_HOME") or ".")
        self.dir = home_dir / "practice"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "events.jsonl"
        self._lock = threading.Lock()

    # ---- 写入 -----------------------------------------------------------------

    def log(self, kind: str, **fields: Any) -> None:
        event = {"ts": time.time(), "kind": kind, **fields}
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")

    # ---- 读取 -----------------------------------------------------------------

    def _all(
        self,
        *,
        since_ts: float | None = None,
        child_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        events: list[dict[str, Any]] = []
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    if since_ts is not None and float(ev.get("ts") or 0) < since_ts:
                        continue
                    # 旧事件没有 child_id：一律归到 default（历史数据就是默认档案）。
                    if child_id is not None and str(ev.get("child_id") or "default") != str(child_id):
                        continue
                    events.append(ev)
        except OSError:
            return []
        return events

    def _day_events(self, date_str: str, child_id: str | None = None) -> list[dict[str, Any]]:
        day = datetime.strptime(date_str, "%Y-%m-%d")
        start = day.astimezone().timestamp()
        return [
            ev for ev in self._all(since_ts=start, child_id=child_id)
            if _local_date(float(ev["ts"])) == date_str
        ]

    # ---- 聚合 -------------------------------------------------------------------

    def daily_summary(self, date_str: str, child_id: str | None = None) -> dict[str, Any]:
        """某天的今日概览。没有事件 → sessions=0、其余字段缺省（前端显示"未生成"）。"""
        events = self._day_events(date_str, child_id=child_id)
        if not events:
            return {"sessions": 0}

        beats = [ev for ev in events if ev.get("kind") == "focus_beat"]
        graded = [ev for ev in events if ev.get("kind") == "problem_graded"]
        reviews = [ev for ev in events if ev.get("kind") == "review_result"]

        summary: dict[str, Any] = {"sessions": max(1, _session_count(events))}
        if beats:
            summary["minutes"] = int(sum(float(ev.get("minutes") or 0) for ev in beats))
        if graded or reviews:
            summary["problems_done"] = len(graded) + len(reviews)
        judged = [ev for ev in graded + reviews if ev.get("result") in ("correct", "wrong")]
        if judged:
            correct = sum(1 for ev in judged if ev.get("result") == "correct")
            summary["mastery_rate"] = round(correct / len(judged), 4)

        # 轻事件计数（2026-11-06）：不算时长、不进时间线，只进家长端两个数字。
        deferred = [ev for ev in events if ev.get("kind") == "break_deferred"]
        if deferred:
            summary["breaks_deferred"] = len(deferred)
        blocked = [ev for ev in events if ev.get("kind") == "answer_blocked"]
        if blocked:
            summary["answer_requests_blocked"] = len(blocked)
        return summary

    def week_series(self, *, days: int = 7, child_id: str | None = None) -> list[dict[str, Any]]:
        """最近 N 天（含今天）逐日：{date, minutes, problems, mastery}；无事件的天只有 date。"""
        today = datetime.now().astimezone()
        out: list[dict[str, Any]] = []
        all_events = self._all(child_id=child_id)
        for offset in range(days - 1, -1, -1):
            date_str = (today - timedelta(days=offset)).strftime("%Y-%m-%d")
            day_events = [ev for ev in all_events if _local_date(float(ev.get("ts") or 0)) == date_str]
            if not day_events:
                out.append({"date": date_str})
                continue
            beats = [ev for ev in day_events if ev.get("kind") == "focus_beat"]
            done = [ev for ev in day_events if ev.get("kind") in ("problem_graded", "review_result")]
            judged = [ev for ev in done if ev.get("result") in ("correct", "wrong")]
            point: dict[str, Any] = {"date": date_str}
            if beats:
                point["minutes"] = int(sum(float(ev.get("minutes") or 0) for ev in beats))
            else:
                point["minutes"] = 0  # 有事件但没心跳：有记录、0 分钟（契约里的 zeroMarker 形态）
            if done:
                point["problems"] = len(done)
            if judged:
                correct = sum(1 for ev in judged if ev.get("result") == "correct")
                point["mastery"] = round(correct / len(judged), 4)
            out.append(point)
        return out

    def timeline_today(self, *, limit: int = 12, child_id: str | None = None) -> list[dict[str, Any]]:
        """今日时间线（倒序在前），按契约 ParentTimelineItem 结构。"""
        today = _local_date(time.time())
        events = [
            ev for ev in self._day_events(today, child_id=child_id)
            if ev.get("kind") in ("problem_graded", "review_result")
        ]
        items: list[dict[str, Any]] = []
        for ev in events[:limit]:
            result = ev.get("result")
            kind = "review" if ev.get("kind") == "review_result" else "homework"
            items.append({
                "at": _hhmm(float(ev["ts"])),
                "kind": kind,
                "title": str(ev.get("title") or "")[:24] or None,
                "result": result if result in ("correct", "wrong") else "partial",
                "duration_min": None,
                "mistake_ids": [ev["mistake_id"]] if ev.get("mistake_id") else None,
            })
        return items


def _session_count(events: list[dict[str, Any]]) -> int:
    """按 30 分钟间隔切会话（两个事件隔 30 分钟以上算新的一次学习）。"""
    times = sorted(float(ev["ts"]) for ev in events)
    sessions = 1
    for prev, cur in zip(times, times[1:]):
        if cur - prev > 30 * 60:
            sessions += 1
    return sessions
