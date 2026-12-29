"""Bounded lesson guidance. Never put learner identifiers or raw answers in prompts."""
from time import time

from deeptutor.services import curriculum_context


def next_step(correct, supported, band):
    if not correct:
        return {
            "primary_low": "先指一指图里变了的地方，再选一次。",
            "primary_high": "圈出题目中的条件，看看哪个选项和条件冲突。",
            "junior": "列出已知条件，找出刚才那一步用到的规律。",
            "senior_high": "核对模型的适用条件，找一个能排除所选项的反例。",
        }.get(band, "回看这一步，找出最关键的条件，再试一次。")
    if supported:
        return "收起提示，用自己的话说一遍理由，再独立试一道同类题。"
    return ("换一个例子，讲给同学听。" if band in ("primary_low", "primary_high")
            else "改变一个条件，预测结论是否仍然成立，并说明理由。")


def reviewed_prior(card_id, home=None):
    if not card_id or not curriculum_context.enabled():
        return ""
    try:
        for item in curriculum_context.prerequisites_of(card_id, include_unreviewed=False, home=home):
            title = str(item.get("name") or "").strip()
            if title and title != item.get("id"):
                return title[:40]
    except Exception:
        return ""
    return ""


def lesson_guidance(child_id, card_id, band, *, home=None):
    if not child_id or not card_id:
        return ""
    from deeptutor.services.k12_study.evidence import list_evidence
    try:
        rows = list_evidence(child_id, node_id=card_id, limit=30, home=home)
    except Exception:
        return ""
    recent = {}
    cutoff = time() - 14 * 86400
    for r in rows:
        if (r["source"] == "micro_lesson_checkpoint" and r["created_at"] >= cutoff
                and r["source_id"] and r["result"] in ("correct", "incorrect")):
            recent.setdefault(r["source_id"], r)
        if len(recent) >= 2:
            break
    if not recent:
        return ""
    last = next(iter(recent.values()))
    if last["result"] == "incorrect":
        prior = reviewed_prior(card_id, home)
        strategy = "先用一个短问题核对前置条件，给提示后留出重试时间，再示范关键一步。"
        if prior:
            strategy += f"可先复习「{prior}」。"
    elif last["hints_level"] or last["independence"] != "independent":
        strategy = "先让学生复述理由，再换一个同类例子，撤去提示后让学生独立尝试。"
    elif len(recent) >= 2 and all(r["result"] == "correct" and r["independence"] == "independent"
                                  and not r["hints_level"] for r in recent.values()):
        strategy = "保留关键推理，缩短重复演示。只改变一个条件，安排一道迁移题并解释差异。"
    else:
        strategy = "先简短回顾关键一步，再用不同例子检查理由。"
    action = next_step(last["result"] == "correct", bool(last["hints_level"]) or
                       last["independence"] != "independent", band)
    return f"【本次课件教学建议】{strategy}引导语参考：{action}不提历史记录，不推断掌握程度。"
