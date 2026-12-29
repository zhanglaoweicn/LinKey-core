# -*- coding: utf-8 -*-
"""错题台账报告（T7.1/T7.2，2026-11-08）——从 /k12/parent/summary 的内联聚合拆出。

职责（对齐 TASKS WP7）：
- 数据汇总（T7.1）：按孩子聚合新增错题/错因标签分布（含建模失败、推理断链两维）、
  复习完成与毕业数、判分待确认数——与错题台账同源（MistakeStore），口径即台账本身；
- 日报生成（T7.2）：练习概览（PracticeLog.daily_summary）+ 错题维度 + 一句话小结，
  落盘 DEEPTUTOR_HOME/data/reports/daily-YYYY-MM-DD.json；后台线程每日定点生成。
- 周报（T7.3 的数据段）：7 天趋势 + 错因聚类 + 薄弱知识点 Top（按结构卡标题聚合）。

微信通道（T7.4）未接：日报先落本地、家长中心可见——通道接通后本模块的 dict
就是推送体，不重做聚合。
"""

from __future__ import annotations

import datetime as _dt
import os
import json
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any

from deeptutor.services.mistakes.models import Mistake, MistakeStatus
from deeptutor.services.mistakes.store import MistakeStore

#: 一句话小结里的错因中文名（与 VerdictBar.ERROR_TAG_LABEL 同口径，后端独立维护）
_TAG_ZH = {
    "concept_confusion": "概念混淆",
    "calculation": "计算失误",
    "misread": "审题偏差",
    "modeling_failure": "建模失败",
    "reasoning_break": "推理断链",
}

#: 深度错因优先级：小结里点名时先说"会做"层面的洞
_DEEP_FIRST = ("modeling_failure", "reasoning_break", "concept_confusion", "misread", "calculation")

REPORTS_SUBDIR = "data/reports"
#: 日报定点生成时刻（本地时）。桌面端傍晚用完即走，21:00 覆盖当日全量。
_DAILY_HOUR = 21


def _local_date(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).astimezone().strftime("%Y-%m-%d")


def _reports_dir() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    d = get_runtime_home() / REPORTS_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def _day_window(date_str: str) -> tuple[float, float]:
    day = _dt.datetime.strptime(date_str, "%Y-%m-%d").astimezone()
    return day.timestamp(), (day + _dt.timedelta(days=1)).timestamp()


# ── 错题维度聚合（T7.1：与台账同源，不另立口径）──────────────────────────────


def mistake_dimensions(child_id: str, start: float, end: float, store: MistakeStore | None = None) -> dict[str, Any]:
    """某时间窗内该孩子的错题维度：新增数、错因分布、薄弱结构 Top、待确认数。"""
    rows = [m for m in (store or MistakeStore()).list(child_id=child_id) if start <= m.created_at < end]
    tag_counts = Counter(tag for m in rows for tag in m.error_tags)
    structure_counts = Counter(
        m.structure_title for m in rows if m.structure_title
    )
    # 知识卡对齐聚合（Phase 7/L2）：命中内置卡的错题按卡标题统计——与讲题/
    # 课件同一套知识点口径；家长周报里"薄弱知识点"和 AI 的讲法名词一致。
    card_counts: Counter[str] = Counter()
    if any(m.card_id for m in rows):
        from deeptutor.services.knowledge_cards.store import get_card

        for m in rows:
            if not m.card_id:
                continue
            card = get_card(m.card_id)
            if card:
                card_counts[str(card.get("title") or m.card_id)] += 1
    return {
        "new_mistakes": len(rows),
        "error_tag_counts": {k: v for k, v in tag_counts.most_common()},
        "top_structures": [
            {"title": title, "count": count}
            for title, count in structure_counts.most_common(5)
        ],
        "top_cards": [
            {"title": title, "count": count}
            for title, count in card_counts.most_common(5)
        ],
        "pending_review": sum(1 for m in rows if m.needs_review),
    }


def review_dimensions(
    child_id: str,
    start: float,
    end: float,
    home: str | os.PathLike | None = None,
) -> dict[str, int]:
    """某时间窗的复习完成度（PracticeLog review_result 事件：correct/wrong/mastered）。

    ``home`` 显式注入（测试隔离用）——此前这里总读全局 DEEPTUTOR_HOME，
    与 mistake_dimensions 的 home 口径不一致（2026-11-09 复盘：临时目录里
    刚写入的复习事件在这里被算成 0）。
    """
    from deeptutor.services.practice_log import PracticeLog

    events = PracticeLog(home=home)._all(since_ts=start, child_id=child_id)  # noqa: SLF001 — 同包聚合层
    reviews = [
        ev for ev in events
        if ev.get("kind") == "review_result" and start <= float(ev.get("ts") or 0) < end
    ]
    return {
        "reviews_done": len(reviews),
        "reviews_correct": sum(1 for ev in reviews if ev.get("result") == "correct"),
        "graduated": sum(1 for ev in reviews if ev.get("mastered") is True),
    }


# ── 日报（T7.2）───────────────────────────────────────────────────────────────


def one_liner(practice: dict[str, Any], mistakes: dict[str, Any], reviews: dict[str, int]) -> str:
    """一句话小结：模板生成，零 token。没学习就说没学习——不编造安慰。"""
    done = int(practice.get("problems_done") or 0) + reviews["reviews_done"]
    if done == 0 and mistakes["new_mistakes"] == 0:
        return "今天没有使用记录。"
    parts: list[str] = []
    rate = practice.get("mastery_rate")
    if done:
        head = f"练了 {done} 题"
        parts.append(f"{head}，正确率 {round(float(rate) * 100)}%" if isinstance(rate, (int, float)) else head)
    if reviews["graduated"]:
        parts.append(f"{reviews['graduated']} 道错题毕业")
    if mistakes["new_mistakes"]:
        deep = next((t for t in _DEEP_FIRST if mistakes["error_tag_counts"].get(t)), None)
        tail = f"，主要卡在「{_TAG_ZH[deep]}」" if deep else ""
        parts.append(f"新增 {mistakes['new_mistakes']} 道错题{tail}")
    if mistakes["pending_review"]:
        parts.append(f"{mistakes['pending_review']} 题待您确认判分")
    return "；".join(parts) + "。"


def daily_report(child_id: str = "default", date_str: str | None = None, home: str | os.PathLike | None = None) -> dict[str, Any]:
    """某日日报（现算）。结构 = 练习概览 + 错题维度 + 复习完成 + 小结。

    ``home`` 一律**参数传递**（不改进程环境变量）：改 env 会让同一进程里
    后续无关测试/请求读到别的孩子的台账（2026-11-09 复盘）。
    """
    date_str = date_str or _local_date(time.time())
    start, end = _day_window(date_str)
    from deeptutor.services.practice_log import PracticeLog

    practice = PracticeLog(home=home).daily_summary(date_str, child_id=child_id)
    mistakes = mistake_dimensions(child_id, start, end, store=MistakeStore(home=home))
    reviews = review_dimensions(child_id, start, end, home=home)
    return {
        "kind": "daily",
        "child_id": child_id,
        "date": date_str,
        "generated_at": time.time(),
        "practice": practice,
        "mistakes": mistakes,
        "reviews": reviews,
        "summary": one_liner(practice, mistakes, reviews),
    }


def weekly_report(child_id: str = "default", home: str | os.PathLike | None = None) -> dict[str, Any]:
    """近 7 天周报数据段（T7.3 的数据底座）：趋势 + 错因聚类 + 薄弱点 Top + 环比。"""
    from deeptutor.services.practice_log import PracticeLog

    log = PracticeLog(home=home)
    store = MistakeStore(home=home)

    today = _dt.datetime.now().astimezone()
    days: list[dict[str, Any]] = []
    for offset in range(6, -1, -1):
        date_str = (today - _dt.timedelta(days=offset)).strftime("%Y-%m-%d")
        start, end = _day_window(date_str)
        days.append({
            "date": date_str,
            "practice": log.daily_summary(date_str, child_id=child_id),
            "mistakes": mistake_dimensions(child_id, start, end, store=store),
            "reviews": review_dimensions(child_id, start, end, home=home),
        })
    # 全周错因聚类 + 薄弱知识点（台账同源）
    week_start = _day_window(days[0]["date"])[0]
    week_mistakes = mistake_dimensions(child_id, week_start, time.time() + 1, store=store)
    prev_start, prev_end = _day_window((today - _dt.timedelta(days=13)).strftime("%Y-%m-%d"))
    prev_done = sum(
        int(log.daily_summary((today - _dt.timedelta(days=d)).strftime("%Y-%m-%d"), child_id=child_id).get("problems_done") or 0)
        for d in range(13, 6, -1)
    ) + review_dimensions(child_id, prev_start, prev_end, home=home)["reviews_done"]
    this_done = sum(d["reviews"]["reviews_done"] + int(d["practice"].get("problems_done") or 0) for d in days)
    return {
        "kind": "weekly",
        "child_id": child_id,
        "home": str(home) if home is not None else None,
        "generated_at": time.time(),
        "days": days,
        "error_tag_counts": week_mistakes["error_tag_counts"],
        "top_structures": week_mistakes["top_structures"],
        "top_cards": week_mistakes.get("top_cards", []),
        "trend": {"this_week_done": this_done, "last_week_done": prev_done,
                  "delta": this_done - prev_done},
    }


def save_daily_report(report: dict[str, Any]) -> Path:
    path = _reports_dir() / f"daily-{report['date']}-{report['child_id']}.json"
    path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    return path


def list_saved_reports(child_id: str = "default") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted(_reports_dir().glob(f"daily-*-{child_id}.json"), reverse=True):
        try:
            out.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


_scheduler_started = False
_scheduler_lock = threading.Lock()


def _scheduler_loop() -> None:
    """每日 21:00 后生成当日日报（已生成即跳过）。每小时醒来一次的低保真定点。"""
    while True:
        try:
            now = _dt.datetime.now().astimezone()
            if now.hour >= _DAILY_HOUR:
                report = daily_report(date_str=now.strftime("%Y-%m-%d"))
                has_activity = (
                    report["practice"].get("sessions")
                    or report["mistakes"]["new_mistakes"]
                    or report["reviews"]["reviews_done"]
                )
                if has_activity:  # 空学习日不落盘（家长端显示"未生成"，符合验收）
                    save_daily_report(report)
        except Exception:  # noqa: BLE001 — 日报生成失败静默重试，绝不影响主程序
            pass
        time.sleep(3600)


def ensure_daily_scheduler() -> None:
    """启动定点日报线程（幂等；桌面端进程内随路由模块加载启动）。"""
    global _scheduler_started
    with _scheduler_lock:
        if _scheduler_started:
            return
        _scheduler_started = True
    threading.Thread(target=_scheduler_loop, daemon=True, name="daily-report").start()


# ── V9 学习教练驾驶舱（对齐 prototype V9 DEMO，2026-11-08）──────────────────
# 设计红线与 DEMO 文案一致：围绕已有作业辅导、不额外增加作业；学习画像仅作
# 辅助判断，学生可随时纠正 AI 的诊断；不以刷题数量评价学生。


def coach_dashboard(child_id: str = "default", home: str | os.PathLike | None = None) -> dict[str, Any]:
    """书桌首页「我的学习状态」聚合。全部数据来自真实台账（PracticeLog +
    MistakeStore + 掌握度概率），无任何演示数据；无记录的字段如实给零/空。
    ``home`` 显式注入（测试隔离用）；不传 = DEEPTUTOR_HOME 常规解析。"""
    from deeptutor.services.practice_log import PracticeLog

    log = PracticeLog(home=home)
    store = MistakeStore(home=home)
    now = time.time()
    week_start = now - 7 * 86400
    prev_start = now - 14 * 86400

    def _week_done(start: float, end: float) -> tuple[int, float]:
        events = log._all(since_ts=start)  # noqa: SLF001 — 同包聚合层（home 已注入）
        judged = [
            ev for ev in events
            if ev.get("kind") in ("problem_graded", "review_result")
            and start <= float(ev.get("ts") or 0) < end
            and ev.get("result") in ("correct", "wrong")
        ]
        correct = sum(1 for ev in judged if ev.get("result") == "correct")
        return len(judged), (correct / len(judged)) if judged else 0.0

    # 上界留一个 epsilon：Windows 的 time.time() 粒度可达 ~15ms，同一 tick
    # 内写入的事件 ts 可能**恰好等于** now；严格 `ts < now` 会把刚发生的
    # 一次判分/复习整批漏掉（2026-11-09 真机：首页"本周完成"偶发归零）。
    this_done, this_rate = _week_done(week_start, now + 1e-3)
    _, prev_rate = _week_done(prev_start, week_start)

    mistakes = store.list(child_id=child_id)
    window = [m for m in mistakes if m.created_at >= week_start]

    # 掌握度概率聚合（estimate_mastery 的落库值优先，缺的现算）
    from deeptutor.services.mistakes.review import estimate_mastery

    struct_mastered: dict[str, float] = {}
    struct_total: dict[str, int] = {}
    for m in mistakes:
        if not m.structure_title:
            continue
        prob = m.mastery_probability
        if prob is None:
            prob = estimate_mastery(m)[0]
        struct_total[m.structure_title] = struct_total.get(m.structure_title, 0) + 1
        struct_mastered[m.structure_title] = max(struct_mastered.get(m.structure_title, 0.0), prob)
    mastered_kp = sum(1 for v in struct_mastered.values() if v >= 0.75)
    pending_kp = sum(1 for v in struct_mastered.values() if v < 0.45)
    repeat_errors = sum(1 for c in struct_total.values() if c >= 2)

    # 错因占比（窗口内）+ 诊断三步模板
    tag_counts = Counter(tag for m in window for tag in m.error_tags)
    total_tags = sum(tag_counts.values()) or 1
    error_mix = [
        {"tag": _TAG_ZH.get(t, t), "count": c, "pct": round(c / total_tags * 100)}
        for t, c in tag_counts.most_common()
    ]

    def _pct(tag: str) -> int:
        return round(tag_counts.get(tag, 0) / total_tags * 100)

    diagnosis = [
        {
            "step": "知识理解",
            "detail": "能识别题目考查的知识点" if _pct("concept_confusion") < 30 else "概念辨析还不够稳，讲解时先回到定义",
            "status": "基本掌握" if _pct("concept_confusion") < 30 else "需要巩固",
        },
        {
            "step": "解题策略",
            "detail": (
                "知道从哪个条件入手，但需要提示"
                if _pct("reasoning_break") + _pct("modeling_failure") > 25
                else "能自己找到入手条件"
            ),
            "status": "需要引导" if _pct("reasoning_break") + _pct("modeling_failure") > 25 else "基本掌握",
        },
        {
            "step": "过程规范",
            "detail": "符号与计算步骤要再细心一点" if _pct("calculation") >= 30 else "计算过程稳定",
            "status": "重点关注" if _pct("calculation") >= 30 else "基本掌握",
        },
    ]

    # 「老师的发现」：占比最高的错因 + 最常错的结构（模板，零 token）
    top_tag = error_mix[0]["tag"] if error_mix else ""
    top_struct = max(struct_total.items(), key=lambda kv: kv[1])[0] if struct_total else ""
    if top_struct and struct_total.get(top_struct, 0) >= 2:
        insight = f"你最近在「{top_struct}」上错了 {struct_total[top_struct]} 次。建议这次先把这一步的依据说出来，再动笔算。"
    elif top_tag:
        insight = f"最近的错误里「{top_tag}」占了不少。这类错改正一次，后面的题会顺很多。"
    else:
        insight = "这周还没有需要特别提醒的地方，按自己的节奏做作业就行。"

    weekly = weekly_report(child_id, home=home) if (window or this_done) else None
    return {
        "stats": {
            "independent_rate": round(this_rate * 100),
            "rate_delta": round((this_rate - prev_rate) * 100),
            "mastered_kp": mastered_kp,
            "pending_kp": pending_kp,
            "repeat_errors": repeat_errors,
            "this_week_done": this_done,
        },
        "diagnosis": diagnosis,
        "insight": insight,
        "error_mix": error_mix,
        "top_structures": weekly["top_structures"] if weekly else [],
        "trend": weekly["trend"] if weekly else None,
    }


def weekly_report_html(child_id: str = "default") -> str:
    """周报自包含 HTML（演示⑪："导出本周摘要 · 本机 HTML"——exam_report.py 范式）。

    内容边界按合规口径：只含聚合数字、薄弱结构标题与一句建议——
    不含逐题过程、题目照片（与家长中心 summary 同一份数据源，微信与本机同源）。"""
    import html as _html

    w = weekly_report(child_id)
    t = w["trend"]
    esc = lambda x: _html.escape(str(x))  # noqa: E731

    days_rows = "".join(
        f"<tr><td>{esc(d['date'])}</td>"
        f"<td>{int(d['practice'].get('problems_done') or 0) + d['reviews']['reviews_done']}</td>"
        f"<td>{d['reviews']['reviews_correct']}</td>"
        f"<td>{d['mistakes']['new_mistakes']}</td>"
        f"<td>{d['reviews']['graduated']}</td></tr>"
        for d in w["days"]
    )
    tag_rows = "".join(
        f"<span class='tag'>{esc(e['tag'])} {e['count']} 次 · {e['count'] * 100 // max(1, sum(x['count'] for x in w['error_tag_counts'].values()))}%</span>"
        if False else f"<span class='tag'>{esc(e['tag'])} × {e['count']}</span>"
        for e in [{"tag": k, "count": v} for k, v in w["error_tag_counts"].items()]
    ) or "<span class='muted'>本周没有新错因记录</span>"
    struct_rows = "".join(
        f"<tr><td>{esc(s['title'])}</td><td>{s['count']} 次</td></tr>"
        for s in w["top_structures"]
    ) or "<tr><td class='muted'>本周没有需要特别关注的薄弱结构</td></tr>"

    delta = t.get("delta") or 0
    delta_txt = f"较上周 {'+' if delta >= 0 else ''}{delta} 题"
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>学习周报 · {esc(w['generated_at'] and time.strftime('%Y-%m-%d'))}</title><style>
body{{margin:0;font:14px/1.7 "Microsoft YaHei UI",sans-serif;background:#efece3;color:#1c2420;padding:32px}}
.card{{max-width:760px;margin:0 auto;background:#fbf9f2;border:1px solid #ded8ca;border-radius:14px;padding:26px 30px}}
h1{{font:500 24px/1.4 "Noto Serif SC",serif;margin:6px 0 4px}}h2{{font-size:15px;margin:22px 0 10px}}
.muted{{color:#687066;font-size:12px}}table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:left;padding:9px 8px;border-bottom:1px solid #ded8ca}}th{{color:#687066;font-weight:500}}
.tag{{display:inline-block;padding:4px 10px;margin:3px 4px 0 0;border-radius:999px;background:#f2e8d2;color:#806426;font-size:12px}}
.insight{{border-left:3px solid #806426;background:#f2e8d2;border-radius:8px;padding:12px 14px;margin:12px 0;font-size:13px}}
.big{{font:600 34px monospace;color:#1d5bd8}}
</style></head><body><div class="card">
<p class="muted">WEEKLY · 家长学习周报 · 本机生成（不含照片与逐题过程）</p>
<h1>这一周：{t['this_week_done']} 题完成，{delta_txt}</h1>
<p class="muted">不以刷题数量评价——重点看下面"弱在哪、下一步是什么"。</p>
<h2>每日完成</h2>
<table><thead><tr><th>日期</th><th>完成</th><th>答对</th><th>新增错题</th><th>毕业出队</th></tr></thead>
<tbody>{days_rows}</tbody></table>
<h2>错因聚类</h2><div>{tag_rows}</div>
<h2>薄弱结构（按错题台账聚合）</h2>
<table><tbody>{struct_rows}</tbody></table>
<div class="insight"><b>一句话建议：</b>薄弱结构 Top1 优先——把那一类的错题在纸上重做一遍，比加练新题有效。</div>
<p class="muted">生成于 {esc(time.strftime('%Y-%m-%d %H:%M'))} · 本机数据，未上传</p>
</div></body></html>"""
