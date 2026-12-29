"""Daily learning report: structured facts + one self-contained HTML page.

The report is generated from the structured session event stream and evidence
ledger (plus the existing practice log / mistake ledger where available).  It
never guesses missing breakdowns: sections say "无分段记录" when the data is
not there.  Student and parent wording share one data source and toggle purely
in CSS/JS; the file has no external links.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from html import escape
import json
import os
import time
from typing import Any

from deeptutor.services.k12_study import sessions as _sessions
from deeptutor.services.k12_study import evidence as _evidence
from deeptutor.services.k12_study.store import json_dumps

BANNED_WORDS = ("未通过", "不及格", "落后", "表现差", "粗心", "其他孩子", "同龄", "排名")


def _local_date(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time()).astimezone().strftime("%Y-%m-%d")


def _day_window(date_str: str) -> tuple[float, float]:
    day = datetime.strptime(date_str, "%Y-%m-%d").astimezone()
    return day.timestamp(), (day + timedelta(days=1)).timestamp()


def _practice_summary(child_id: str, date_str: str, home: str | None) -> dict[str, Any]:
    try:
        from deeptutor.services.practice_log import PracticeLog

        return PracticeLog(home=home).daily_summary(date_str, child_id=child_id) or {}
    except Exception:  # noqa: BLE001 — report remains useful without practice log
        return {}


def _active_mistakes(child_id: str, home: str | None) -> list[Any]:
    try:
        from deeptutor.services.mistakes.models import MistakeStatus
        from deeptutor.services.mistakes.store import MistakeStore

        return [
            m
            for m in MistakeStore(home=home).list(child_id=child_id)
            if m.status == MistakeStatus.ACTIVE
        ]
    except Exception:  # noqa: BLE001
        return []


def _child_name(child_id: str) -> str:
    try:
        from deeptutor.services import profiles

        profile = profiles.get(child_id)
        if profile and str(profile.get("name") or "").strip():
            return str(profile["name"]).strip()
    except Exception:  # noqa: BLE001
        pass
    return "学习档案"


def _event_answer_stats(events: list[dict[str, Any]]) -> dict[str, Any]:
    answers = [ev for ev in events if ev.get("kind") == "answer"]
    retells = [ev for ev in events if ev.get("kind") == "retell"]
    asks = [ev for ev in events if ev.get("kind") == "ask"]
    ahas = [ev for ev in events if ev.get("kind") == "aha"]
    stucks = [ev for ev in events if ev.get("kind") == "stuck"]
    independent = 0
    hinted = 0
    correct = 0
    self_reported = 0
    for ev in answers:
        payload = ev.get("payload") or {}
        if payload.get("self_reported") is True:
            # 自评答案可以出现在记录里，但不计入“独立答对”等硬指标。
            self_reported += 1
            continue
        is_correct = payload.get("correct") is True
        hint_level = int(payload.get("hint_level") or payload.get("hints_level") or 0)
        if is_correct:
            correct += 1
            if hint_level > 0:
                hinted += 1
            else:
                independent += 1
    retell_counts = {"full": 0, "partial": 0, "none": 0}
    for ev in retells:
        quality = str((ev.get("payload") or {}).get("quality") or "partial")
        if quality not in retell_counts:
            quality = "partial"
        retell_counts[quality] += 1
    ask_types = Counter(
        str((ev.get("payload") or {}).get("qType") or "concept") for ev in asks
    )
    return {
        "answers": len(answers),
        "self_reported_answers": self_reported,
        "correct": correct,
        "independent_correct": independent,
        "hinted_completed": hinted,
        "retell": retell_counts,
        "ask_count": len(asks),
        "ask_types": dict(ask_types),
        "aha_count": len(ahas),
        "stuck_count": len(stucks),
        "aha_details": [
            str((ev.get("payload") or {}).get("detail") or "").strip()[:120]
            for ev in ahas
            if str((ev.get("payload") or {}).get("detail") or "").strip()
        ],
        "answer_events": answers,
    }


def _duration_minutes(sessions: list[dict[str, Any]], practice: dict[str, Any]) -> int | None:
    if isinstance(practice.get("minutes"), (int, float)):
        return int(round(float(practice["minutes"])))
    seconds = 0.0
    for session in sessions:
        start, end = session.get("started_at"), session.get("ended_at")
        if isinstance(start, (int, float)) and isinstance(end, (int, float)) and end > start:
            seconds += float(end) - float(start)
    return int(round(seconds / 60)) if seconds > 0 else None


def _time_by_subject(
    sessions: list[dict[str, Any]],
    events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    minutes: Counter[str] = Counter()
    answers: Counter[str] = Counter()
    for session in sessions:
        subject = str(session.get("subject") or "未分类")
        start, end = session.get("started_at"), session.get("ended_at")
        if isinstance(start, (int, float)) and isinstance(end, (int, float)) and end > start:
            minutes[subject] += round((float(end) - float(start)) / 60, 1)
    for ev in events:
        if ev.get("kind") == "answer":
            subject = str(ev.get("subject") or "未分类")
            answers[subject] += 1
    subjects = list(dict.fromkeys([*minutes.keys(), *answers.keys()]))
    out: list[dict[str, Any]] = []
    for subject in subjects:
        out.append({
            "subject": subject,
            "minutes": round(minutes[subject], 1) if subject in minutes else None,
            "answers": int(answers.get(subject, 0)),
        })
    out.sort(key=lambda row: (-float(row.get("minutes") or 0), -int(row.get("answers") or 0)))
    return out[:6]


def _highlights(
    events: list[dict[str, Any]],
    nodes: list[dict[str, Any]],
    evidence_in_day: list[dict[str, Any]],
    stats: dict[str, Any],
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for detail in stats.get("aha_details") or []:
        out.append({
            "text": f"想通了「{detail}」",
            "basis": "今天的学习事件里，由学习者自己复述出来的",
        })
        if len(out) >= 1:
            break
    independent = int(stats.get("independent_correct") or 0)
    if independent:
        slow = None
        for ev in stats.get("answer_events") or []:
            payload = ev.get("payload") or {}
            if payload.get("correct") is True and int(payload.get("hint_level") or 0) == 0:
                try:
                    seconds = float(payload.get("seconds") or 0)
                except (TypeError, ValueError):
                    seconds = 0
                if seconds >= 45:
                    slow = (seconds, payload)
                    break
        if slow:
            out.append({
                "text": f"想了约 {round(slow[0])} 秒，没要提示，自己答对 1 题",
                "basis": "作答记录：正确且本轮未使用提示",
            })
        else:
            out.append({
                "text": f"独立答对 {independent} 题（没有使用提示）",
                "basis": "作答记录：正确且提示等级为 0",
            })
    retell_full = int((stats.get("retell") or {}).get("full") or 0)
    if retell_full:
        out.append({
            "text": f"合上答案，把 {retell_full} 次要点讲清楚了",
            "basis": "复述记录：完整",
        })
    touched_ids = {str(ev.get("node_id") or "") for ev in evidence_in_day if ev.get("counts_as_evidence")}
    verified = [n for n in nodes if str(n.get("node_id")) in touched_ids and int(n.get("mastery_level") or 0) >= 3]
    if verified:
        titles = "、".join(f"「{n.get('title') or n.get('node_id')}」" for n in verified[:2])
        out.append({
            "text": f"{titles}拿到了独立复测证据",
            "basis": "知识点证据账本：独立达标并通过复述",
        })
    # De-duplicate by text and cap at three, as the report specification says.
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for item in out:
        if item["text"] in seen:
            continue
        seen.add(item["text"])
        result.append(item)
        if len(result) >= 3:
            break
    return result


def _next_steps(
    nodes: list[dict[str, Any]],
    touched_ids: set[str],
    mistakes: list[Any],
    has_data: bool,
) -> list[dict[str, str]]:
    steps: list[dict[str, str]] = []
    pending = [
        n
        for n in nodes
        if int(n.get("mastery_level") or 0) in (1, 2)
        or n.get("evidence_state") == "pending_retest"
    ]
    # Prefer a node touched today, otherwise the least advanced pending node.
    pending.sort(key=lambda n: (str(n.get("node_id")) not in touched_ids, -float(n.get("updated_at") or 0)))
    if pending:
        node = pending[0]
        title = str(node.get("title") or node.get("node_id") or "这个知识点")
        steps.append({
            "action": f"给「{title}」做一组 5 题复测，再合上答案复述一遍依据。",
            "why": "这个知识点已有练习记录，还没有拿到独立复测证据。",
            "material": "错题本 / 今日训练 / 知识点微课",
        })
    if mistakes and len(steps) < 2:
        counts = Counter(
            str((getattr(m, "structure_title", "") or (getattr(m, "knowledge_points", None) or [""])[0] or "").strip())
            for m in mistakes
        )
        name = next((k for k, _ in counts.most_common() if k), "")
        if name:
            steps.append({
                "action": f"从错题本选 2 道「{name}」同类题，独立做完后再讲一遍思路。",
                "why": "错题本里还有待复习的同类问题，提取练习比重复看答案更稳。",
                "material": "错题本",
            })
    if not steps and has_data:
        steps.append({
            "action": "明天先独立做 2 道今天的同类题，再合上讲一遍方法。",
            "why": "用提取练习收住今天的理解，比只重看一遍更可靠。",
            "material": "错题本 / 今日训练",
        })
    return steps[:2]


def build_daily_report(
    child_id: str = "default",
    date_str: str | None = None,
    *,
    home: str | None = None,
) -> dict[str, Any]:
    clean_child = str(child_id or "default").strip() or "default"
    target_date = date_str or _local_date()
    start, end = _day_window(target_date)
    sessions = _sessions.sessions_between(clean_child, start, end, home=home)
    events = _sessions.events_between(clean_child, start, end, home=home)
    day_evidence = _sessions.evidence_between(clean_child, start, end, home=home)
    practice = _practice_summary(clean_child, target_date, home)
    mastery = _evidence.list_mastery(clean_child, home=home)
    nodes = mastery["nodes"]
    mistakes = _active_mistakes(clean_child, home)

    practice_has = any(
        key in practice
        for key in ("minutes", "problems_done", "mastery_rate", "breaks_deferred", "answer_requests_blocked")
    )
    has_data = bool(sessions or events or day_evidence or practice_has)
    stats = _event_answer_stats(events)
    practice_problems = int(practice.get("problems_done") or 0)
    minutes = _duration_minutes(sessions, practice)
    by_subject = _time_by_subject(sessions, events)
    touched_ids = {
        str(ev.get("node_id") or "")
        for ev in [*day_evidence, *events]
        if str(ev.get("node_id") or "")
    }
    verified_nodes = [n for n in nodes if int(n.get("mastery_level") or 0) >= 3]
    pending_nodes = [
        n for n in nodes
        if int(n.get("mastery_level") or 0) in (1, 2) or n.get("evidence_state") == "pending_retest"
    ]
    touched_nodes = [n for n in nodes if str(n.get("node_id")) in touched_ids]
    highlights = _highlights(events, nodes, day_evidence, stats)
    if not highlights and practice_problems:
        highlights = [{
            "text": f"完成了 {practice_problems} 题练习",
            "basis": "既有练习记录（今日题数）",
        }]
    next_steps = _next_steps(nodes, touched_ids, mistakes, has_data)
    warnings: list[str] = []
    if minutes is not None and 0 < minutes < 15:
        warnings.append("今天时间不长，时间短不代表没进展，先保持住节奏。")
    if minutes is not None and minutes > 90:
        warnings.append("今天学得比较久，休息也是学习的一部分，明天可以安排得轻一点。")
    if not has_data:
        summary = "今天还没有学习记录。"
        parent_note = "今天还没有学习记录。可以问问孩子想从哪道题开始，不需要额外加量。"
    else:
        parts: list[str] = []
        if minutes is not None and minutes > 0:
            parts.append(f"学习约 {minutes} 分钟")
        verified_answers = max(
            int(stats.get("answers") or 0) - int(stats.get("self_reported_answers") or 0),
            0,
        )
        answered_total = max(verified_answers, practice_problems)
        if answered_total:
            parts.append(f"完成 {answered_total} 题")
        if int(stats.get("independent_correct") or 0):
            parts.append(f"独立答对 {stats['independent_correct']} 道")
        retell_full = int((stats.get("retell") or {}).get("full") or 0)
        if retell_full:
            parts.append(f"复述通过 {retell_full} 次")
        if not parts:
            parts.append("今天有学习记录")
        summary = "，".join(parts) + "。"
        retell_total = sum((stats.get("retell") or {}).values())
        parent_bits = [summary.rstrip("。")]
        if retell_total:
            parent_bits.append(f"复述记录 {retell_total} 次")
        if verified_nodes:
            parent_bits.append(f"已有 {len(verified_nodes)} 个知识点拿到复测证据")
        parent_note = "；".join(parent_bits) + "。家长只需要按下面的下一步留一道题，不必代讲。"

    return {
        "kind": "daily",
        "child_id": clean_child,
        "child_name": _child_name(clean_child),
        "date": target_date,
        "generated_at": time.time(),
        "has_data": has_data,
        "summary": summary,
        "parent_note": parent_note,
        "highlights": highlights,
        "time": {
            "minutes": minutes,
            "detail_available": minutes is not None,
            "by_subject": by_subject,
        },
        "knowledge": {
            "touched_today": touched_nodes[:8],
            "verified": verified_nodes[:8],
            "pending": pending_nodes[:8],
            "counts": mastery.get("counts") or {},
        },
        "learning": {
            "ask_count": stats["ask_count"],
            "ask_types": stats["ask_types"],
            "answer_count": stats["answers"],
            "self_reported_answers": stats["self_reported_answers"],
            "practice_problems": practice_problems,
            "independent_correct": stats["independent_correct"],
            "hinted_completed": stats["hinted_completed"],
            "retell": stats["retell"],
            "aha_count": stats["aha_count"],
            "stuck_count": stats["stuck_count"],
        },
        "next_steps": next_steps,
        "warnings": warnings,
        "source_counts": {
            "sessions": len(sessions),
            "events": len(events),
            "evidence": len(day_evidence),
            "practice": {"sessions": int(practice.get("sessions") or 0)},
        },
    }


def _esc(value: Any) -> str:
    return escape(str(value or ""), quote=True)


def render_report_html(report: dict[str, Any]) -> str:
    """Render the report as a self-contained single-file HTML (no external URLs)."""
    student = _esc(report.get("child_name") or "学习档案")
    date_str = _esc(report.get("date") or "")
    has_data = bool(report.get("has_data"))
    highlights = report.get("highlights") or []
    time_info = report.get("time") or {}
    knowledge = report.get("knowledge") or {}
    learning = report.get("learning") or {}
    next_steps = report.get("next_steps") or []
    warnings = report.get("warnings") or []

    def list_items(items: list[str]) -> str:
        if not items:
            return "<p class='muted'>今天没有足够的具体记录，先如实留空。</p>"
        return "<ul>" + "".join(f"<li>{_esc(item)}</li>" for item in items) + "</ul>"

    highlight_html = (
        "<ul class='highlights'>"
        + "".join(
            f"<li><strong>{_esc(item.get('text'))}</strong>"
            f"<span class='basis'>依据：{_esc(item.get('basis'))}</span></li>"
            for item in highlights
        )
        + "</ul>"
        if highlights
        else "<p class='muted'>今天还没有足够的具体行为记录，暂不写空泛表扬。</p>"
    )

    if time_info.get("detail_available"):
        minutes_text = (
            "不到 1 分钟" if int(time_info.get("minutes") or 0) <= 0
            else f"{time_info.get('minutes')} 分钟"
        )
        by_subject = time_info.get("by_subject") or []
        subject_rows = "；".join(
            f"{_esc(row.get('subject') or '未分类')}"
            + (f" {row.get('minutes')} 分钟" if row.get("minutes") is not None else "")
            + (f" · {row.get('answers')} 题" if row.get("answers") else "")
            for row in by_subject[:5]
        )
        time_html = (
            f"<p><strong>总时长：</strong>{_esc(minutes_text)}</p>"
            + (f"<p class='muted'>分布：{subject_rows}</p>" if subject_rows else "")
        )
    else:
        time_html = (
            "<p><strong>总时长：</strong>今天没有记录到有效计时。</p>"
            "<p class='muted'>没有分段计时就不编一个数字；答题记录见下方。</p>"
        )

    touched = knowledge.get("touched_today") or []
    verified = knowledge.get("verified") or []
    pending = knowledge.get("pending") or []
    if touched:
        knowledge_html = "<ul>" + "".join(
            f"<li>{_esc(n.get('title') or n.get('node_id'))}"
            f" <span class='chip'>{_esc('L' + str(int(n.get('mastery_level') or 0)))}</span>"
            f" <span class='muted'>{_esc(n.get('evidence_state') or '')}</span></li>"
            for n in touched
        ) + "</ul>"
    elif verified or pending:
        knowledge_html = (
            f"<p class='muted'>今天没有新触碰的知识点；当前已验证 {len(verified)} 个，待复测 {len(pending)} 个。</p>"
        )
    else:
        knowledge_html = "<p class='muted'>还没有知识点级证据记录。</p>"

    retell = learning.get("retell") or {}
    learning_html = (
        "<div class='grid'>"
        f"<div class='stat'><b>{int(learning.get('answer_count') or 0)}</b><span>作答</span></div>"
        f"<div class='stat'><b>{int(learning.get('independent_correct') or 0)}</b><span>独立答对</span></div>"
        f"<div class='stat'><b>{int(learning.get('hinted_completed') or 0)}</b><span>提示后完成</span></div>"
        f"<div class='stat'><b>{int(retell.get('full') or 0)}</b><span>复述通过</span></div>"
        f"<div class='stat'><b>{int(learning.get('aha_count') or 0)}</b><span>自己讲通</span></div>"
        "</div>"
    )

    if next_steps:
        steps_html = "<ol class='steps'>" + "".join(
            f"<li><strong>{_esc(step.get('action'))}</strong>"
            f"<span class='muted'>为什么：{_esc(step.get('why'))} · 用得上：{_esc(step.get('material'))}</span></li>"
            for step in next_steps
        ) + "</ol>"
    else:
        steps_html = "<p class='muted'>今天还没有学习记录，明天可以从一道题开始；这里先不发布任务。</p>"

    warnings_html = "".join(f"<p class='notice'>{_esc(w)}</p>" for w in warnings)
    body_content = (
        f"""
        <header>
          <div>
            <p class="eyebrow">{date_str} · 学情报告</p>
            <h1>{student}的今日学情</h1>
            <p class="lead student-only">{_esc(report.get("summary") or "")}</p>
            <p class="lead parent-only">{_esc(report.get("parent_note") or "")}</p>
          </div>
          <button id="viewToggle" type="button" aria-label="切换学生版或家长版">切到家长版</button>
        </header>
        {warnings_html}
        <section>
          <h2>一、今天值得说的事</h2>
          {highlight_html}
        </section>
        <section>
          <h2>二、时间和劲头花在哪</h2>
          {time_html}
        </section>
        <section>
          <h2>三、知识地图动了哪几格</h2>
          {knowledge_html}
        </section>
        <section>
          <h2>四、怎么学的</h2>
          {learning_html}
          <p class="muted">独立答对、提示后完成和复述分开统计；看过课件不等于掌握。</p>
        </section>
        <section>
          <h2>五、明天怎么接着来</h2>
          {steps_html}
        </section>
        <footer>学习记录仅保存在这台电脑上。报告由结构化记录生成，不用于与他人比较或完整能力评估。</footer>
        """
        if has_data
        else f"""
        <header>
          <div>
            <p class="eyebrow">{date_str} · 学情报告</p>
            <h1>{student}的今日学情</h1>
            <p class="lead">{_esc(report.get("summary") or "今天还没有学习记录。")}</p>
          </div>
        </header>
        <section>
          <h2>今天还没有学习记录</h2>
          <p class="muted">没有学习行为就不生成空报告，也不编造进步。明天可以从一道题或一次复述开始。</p>
          {steps_html}
        </section>
        <footer>学习记录仅保存在这台电脑上。</footer>
        """
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{student} · {date_str} 学情报告</title>
<style>
:root {{ color-scheme: light; --ink:#22211f; --muted:#6d6a64; --line:#e6e1d8; --card:#faf8f4; --accent:#d9583b; --teal:#2f8a77; }}
* {{ box-sizing: border-box; }}
body {{ margin:0; padding:24px; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif; color:var(--ink); background:#fff; line-height:1.65; }}
main {{ max-width: 860px; margin: 0 auto; }}
header {{ display:flex; justify-content:space-between; gap:16px; align-items:flex-start; border-bottom:1px solid var(--line); padding-bottom:16px; }}
h1 {{ margin:4px 0 8px; font-size:24px; }}
h2 {{ font-size:16px; margin:0 0 10px; }}
section {{ background:var(--card); border:1px solid var(--line); border-radius:14px; padding:16px 18px; margin-top:14px; }}
.eyebrow {{ margin:0; color:var(--muted); font-size:12px; letter-spacing:.08em; }}
.lead {{ margin:0; font-size:15px; }}
.muted {{ color:var(--muted); font-size:12.5px; }}
.basis {{ display:block; color:var(--muted); font-size:12px; margin-top:2px; }}
ul, ol {{ margin:0; padding-left:20px; }}
li {{ margin:6px 0; }}
.steps li span {{ display:block; }}
.grid {{ display:flex; flex-wrap:wrap; gap:10px; margin-bottom:8px; }}
.stat {{ background:#fff; border:1px solid var(--line); border-radius:10px; padding:8px 14px; min-width:92px; }}
.stat b {{ display:block; font-size:20px; }}
.stat span {{ color:var(--muted); font-size:12px; }}
.chip {{ display:inline-block; font-size:11px; border:1px solid var(--line); border-radius:999px; padding:0 7px; }}
.notice {{ background:#fff5e8; border:1px solid #f0d4ae; border-radius:10px; padding:8px 12px; font-size:12.5px; }}
button {{ border:1px solid var(--line); background:#fff; border-radius:999px; padding:7px 14px; cursor:pointer; color:var(--ink); font-size:12.5px; }}
footer {{ margin:18px 0 10px; color:var(--muted); font-size:11.5px; text-align:center; }}
body[data-view="student"] .parent-only {{ display:none; }}
body[data-view="parent"] .student-only {{ display:none; }}
@media print {{ button {{ display:none; }} body {{ padding:0; }} section {{ break-inside:avoid; }} }}
</style>
</head>
<body data-view="student">
<main>
{body_content}
</main>
<script>
(function () {{
  var body = document.body;
  var btn = document.getElementById('viewToggle');
  if (!btn) return;
  btn.addEventListener('click', function () {{
    var parent = body.getAttribute('data-view') !== 'parent';
    body.setAttribute('data-view', parent ? 'parent' : 'student');
    btn.textContent = parent ? '切到学生版' : '切到家长版';
  }});
}})();
</script>
</body>
</html>"""


__all__ = [
    "BANNED_WORDS",
    "build_daily_report",
    "render_report_html",
]
