"""复习结果回写（业务闭环修复：答对/答错必须推进调度，否则错题永远到期）。

规则（评审 P0-1）：
- 每次复习结果都经内核调度器 schedule_next 推进 RepetitionState（不重写调度）；
- 连续答对 MASTER_STREAK 次 → 置 RESOLVED 出队（"毕业"），is_due 不再命中；
- 答错 → 调度器自动缩短间隔、清连对计数，题回到队列；
- needs_review（判分歧义）的题在家长确认后走同一条回写路径。

2026-12-15 证据化增量：
- 单次复习额外记录 independent / hints_level：
  - 提示后完成不算独立答对，清零 independent_streak；
  - 同一道错题连续两次独立答对 + 一次复述通过 → correction_status=corrected 并毕业；
  - 复述「还没说清」清零计数，之后重新从独立答对开始。
- 旧调用（不传 independent）保持原有行为与 MASTER_STREAK=3 不变，旧测试兼容。

家长周报 / 学生结算页消费本模块返回的 next_review_at / mastered。
"""

from __future__ import annotations

import time
from typing import Any

from deeptutor.learning.models import KnowledgeType, RepetitionState
from deeptutor.learning.scheduler import SpacedRepetitionScheduler
from deeptutor.services.mistakes.models import Mistake, MistakeStatus
from deeptutor.services.mistakes.store import MistakeStore

# 连续答对多少次判"已攻克"（出队）。2 太激进、4 太拖沓，3 是复习天数的自然节奏。
MASTER_STREAK = 3
# 证据化订正门槛：两次独立答对 + 一次复述通过。
CORRECTION_STREAK = 2

# 掌握度估算的间隔锚点（天）：内核调度器的间隔档位上限，interval_index 映射到此。
_INTERVAL_ANCHORS = (1, 3, 7, 15, 30)

#: 深度错因 → 概率扣减（建模失败/推理断链是"会做"层面的洞，答对几次不等于补上）；
#: 中度错因扣减减半。概念混淆按中度计。
_DEEP_ERROR_TAGS = frozenset({"modeling_failure", "reasoning_break", "prerequisite_gap"})
_MID_ERROR_TAGS = frozenset({"concept_confusion", "transfer_difficulty", "hint_dependency"})


def _status_value(mistake: Any) -> str:
    status = getattr(mistake, "status", "")
    return str(getattr(status, "value", status) or "")


def estimate_mastery(mistake: Mistake) -> tuple[float, str]:
    """规则源掌握度估算，返回 (probability 0~1, 可读理由)。

    ① 错因两维加权——建模失败/推理断链/前置断层天然压低概率（"每步都对但不知下一步"
    不是答对几次就能消掉的洞）；② 理由用模板生成，零 token，家长端可直接展示
    "为什么判它未掌握"；③ masterySource 保留 ai 扩展位。
    """
    if _status_value(mistake) == MistakeStatus.RESOLVED.value:
        if str(getattr(mistake, "correction_status", "") or "") == "corrected":
            return 1.0, f"连续 {CORRECTION_STREAK} 次独立答对并通过复述，已订正。"
        return 1.0, f"连续 {MASTER_STREAK} 次到期复习都答对，已出队。"
    if _status_value(mistake) == MistakeStatus.ARCHIVED.value:
        return 0.0, "已归档，不参与掌握度统计。"

    streak = int(getattr(mistake, "master_streak", 0) or 0)
    independent_streak = int(getattr(mistake, "independent_streak", 0) or 0)
    interval_days = 0.0
    if getattr(mistake, "repetition", None) is not None:
        idx = max(0, min(mistake.repetition.interval_index, len(_INTERVAL_ANCHORS) - 1))
        interval_days = float(_INTERVAL_ANCHORS[idx])
    # 基础分：毕业进度（2/3 权重）+ 间隔档位（1/3 权重），底 0.15（新错题不判 0）
    base = 0.15 + 0.6 * (min(streak, MASTER_STREAK) / MASTER_STREAK) + 0.25 * (interval_days / 30.0)
    penalty = 0.0
    deep = [t for t in mistake.error_tags if t in _DEEP_ERROR_TAGS]
    mid = [t for t in mistake.error_tags if t in _MID_ERROR_TAGS]
    penalty += 0.15 * len(deep) + 0.07 * len(mid)
    if getattr(mistake, "needs_review", False):
        penalty += 0.2  # 判分都没定，不能往掌握方向报
    probability = round(min(0.98, max(0.02, base - penalty)), 2)

    reasons: list[str] = []
    if streak > 0:
        reasons.append(f"到期复习连对 {streak}/{MASTER_STREAK} 次")
    else:
        reasons.append("还没有到期复习记录" if getattr(mistake, "repetition", None) else "刚入库")
    if independent_streak > 0:
        retell = "复述已通过" if getattr(mistake, "retell_passed", False) else "待复述"
        reasons.append(f"独立答对 {independent_streak}/{CORRECTION_STREAK} 次（{retell}）")
    if interval_days >= 1:
        reasons.append(f"复习间隔已推进到 {interval_days:g} 天")
    for t in deep:
        reasons.append(f"「{_ERROR_TAG_ZH.get(t, t)}」类错误需要更多次验证")
    for t in mid:
        reasons.append(f"曾出现「{_ERROR_TAG_ZH.get(t, t)}」")
    if getattr(mistake, "needs_review", False):
        reasons.append("判分待家长确认")
    return probability, "；".join(reasons) + "。"


_ERROR_TAG_ZH = {
    "concept_confusion": "概念不清",
    "calculation": "计算不稳",
    "misread": "审题偏差",
    "modeling_failure": "方法选择错误",
    "reasoning_break": "步骤断裂",
    "expression_gap": "表达不清",
    "memory_decay": "记忆不牢",
    "transfer_difficulty": "迁移困难",
    "attention_start": "注意力或启动困难",
    "pretend_understand": "假装会了",
    "hint_dependency": "提示依赖",
    "prerequisite_gap": "前置知识断层",
}


def refresh_mastery(mistake: Mistake) -> None:
    """把规则源估算写回错题（入库与每次复习回写后调用）。"""
    probability, reason = estimate_mastery(mistake)
    mistake.mastery_probability = probability
    mistake.mastery_reason = reason
    mistake.mastery_source = "rule"


def _review_view(mistake: Any, state: Any, *, mastered: bool, independent: bool, hints_level: int) -> dict[str, Any]:
    return {
        "mistake_id": mistake.id,
        "status": _status_value(mistake),
        "mastered": mastered,
        "master_streak": int(getattr(mistake, "master_streak", 0) or 0),
        "independent_streak": int(getattr(mistake, "independent_streak", 0) or 0),
        "retell_passed": bool(getattr(mistake, "retell_passed", False)),
        "correction_status": str(getattr(mistake, "correction_status", "") or ""),
        "last_review_mode": str(getattr(mistake, "last_review_mode", "") or ""),
        "last_review_hint_level": int(getattr(mistake, "last_review_hint_level", 0) or 0),
        "independent": independent,
        "hints_level": hints_level,
        "next_review_at": getattr(state, "next_review_at", None),
        "mastery_probability": getattr(mistake, "mastery_probability", None),
        "mastery_reason": getattr(mistake, "mastery_reason", ""),
        "mastery_source": getattr(mistake, "mastery_source", "rule"),
    }


def record_review_result(
    store: MistakeStore,
    mistake_id: str,
    *,
    correct: bool,
    source: str = "review",
    clear_needs_review: bool = False,
    independent: bool = True,
    hints_level: int = 0,
) -> dict[str, Any] | None:
    """推进一道错题的复习调度。返回更新后的调度视图；题不存在返回 None。

    正确性由调用方（/homework/grade 或家长确认接口）判定，本函数只负责调度与状态。
    ``independent`` / ``hints_level`` 为 2026-12-15 增量参数，默认值等价旧行为。
    """
    mistake: Mistake | None = store.get(mistake_id)
    if mistake is None:
        return None

    hint_level = max(0, int(hints_level or 0))
    independent = bool(independent) and hint_level == 0
    scheduler = SpacedRepetitionScheduler(interval_sequences={KnowledgeType.PROCEDURE: [1, 3, 7, 15]})
    now0 = time.time()
    was_due = mistake.repetition is None or now0 >= mistake.repetition.next_review_at
    state = mistake.repetition or RepetitionState(next_review_at=now0)
    state = scheduler.schedule_next(state, KnowledgeType.PROCEDURE, is_correct=correct)

    # 毕业进度自记，两道闸门防"连刷毕业"：
    # ① 题必须真到期（was_due）；② 调度器必须把到期时间推到未来——内核的
    # "同会话重复答题"分支不推迟 deadline，next_review_at 仍是过去，靠 ② 拦住。
    # 答错清零重来。提示后完成不计数且清零，避免"看过提示也算掌握"。
    counted = correct and was_due and state.next_review_at > now0
    if correct:
        if counted and independent:
            mistake.master_streak += 1
        elif not independent:
            mistake.master_streak = 0
    else:
        mistake.master_streak = 0

    prior_independent = int(getattr(mistake, "independent_streak", 0) or 0)
    if counted and correct and independent:
        mistake.independent_streak = prior_independent + 1
    elif correct and independent:
        # Early rehearsal neither advances nor erases a spaced review.
        mistake.independent_streak = prior_independent
    else:
        mistake.independent_streak = 0
    if not correct or not independent:
        mistake.retell_passed = False
    else:
        mistake.retell_passed = bool(getattr(mistake, "retell_passed", False))
    mistake.correction_status = str(getattr(mistake, "correction_status", "") or "")
    mistake.last_review_mode = "independent" if independent else "assisted"
    mistake.last_review_hint_level = hint_level
    mistake.last_review_at = now0

    corrected = (
        mistake.independent_streak >= CORRECTION_STREAK
        and bool(mistake.retell_passed)
    )
    if corrected:
        mistake.correction_status = "corrected"
    # 复述门槛：即使旧连对计数走到 MASTER_STREAK，没有复述通过也不算订正；
    # corrected 路径 = 两次独立答对 + 复述通过。
    mastered = corrected or (
        mistake.master_streak >= MASTER_STREAK and bool(mistake.retell_passed)
    )
    if mastered:
        mistake.status = MistakeStatus.RESOLVED
    if clear_needs_review:
        mistake.needs_review = False
    mistake.repetition = state
    refresh_mastery(mistake)
    store.update(mistake)

    # 练习事件落盘（家长端 today/week/timeline 的数据源）；失败不阻塞回写
    try:
        from deeptutor.services.practice_log import PracticeLog

        PracticeLog().log(
            "review_result",
            child_id=mistake.child_id,
            mistake_id=mistake.id,
            title=(mistake.question_text or "")[:24],
            result="correct" if correct else "wrong",
            mastered=mastered,
            source=source,
            independent=independent,
            hints_level=hint_level,
            corrected=corrected,
        )
    except Exception:  # noqa: BLE001 —— 统计埋点失败不影响主流程
        pass

    return _review_view(mistake, state, mastered=mastered, independent=independent, hints_level=hint_level)


def record_retell_result(
    store: MistakeStore,
    mistake_id: str,
    *,
    passed: bool,
) -> dict[str, Any] | None:
    """记录一次复述检查；只有先独立做对过才允许检查复述。

    passed=True: 记 retell_passed；若已有两次独立答对则直接订正毕业。
    passed=False: 「还没说清」清零独立连对与复述标记，之后需要重新独立做对。
    """
    mistake: Mistake | None = store.get(mistake_id)
    if mistake is None:
        return None
    if _status_value(mistake) != MistakeStatus.ACTIVE.value:
        raise ValueError("这道题已经不在错题本，不需要再复述")
    now0 = time.time()
    independent_streak = int(getattr(mistake, "independent_streak", 0) or 0)
    mistake.last_review_at = now0
    if not passed:
        mistake.independent_streak = 0
        mistake.retell_passed = False
        mistake.last_review_mode = "retell_unclear"
        # 「还没说清」之后安排明天再试，避免当天反复刷。
        repetition = getattr(mistake, "repetition", None)
        if repetition is not None:
            repetition.next_review_at = max(float(repetition.next_review_at or 0), now0 + 86400)
        refresh_mastery(mistake)
        store.update(mistake)
        try:
            from deeptutor.services.practice_log import PracticeLog

            PracticeLog().log(
                "retell_result",
                child_id=mistake.child_id,
                mistake_id=mistake.id,
                title=(mistake.question_text or "")[:24],
                result="unclear",
            )
        except Exception:  # noqa: BLE001
            pass
        return _review_view(
            mistake,
            getattr(mistake, "repetition", None),
            mastered=False,
            independent=True,
            hints_level=0,
        )

    if independent_streak < 1:
        raise ValueError("先独立做对一次，再检查复述")
    mistake.retell_passed = True
    mistake.last_review_mode = "retell"
    corrected = independent_streak >= CORRECTION_STREAK
    if corrected:
        mistake.correction_status = "corrected"
        mistake.status = MistakeStatus.RESOLVED
    refresh_mastery(mistake)
    store.update(mistake)
    try:
        from deeptutor.services.practice_log import PracticeLog

        PracticeLog().log(
            "retell_result",
            child_id=mistake.child_id,
            mistake_id=mistake.id,
            title=(mistake.question_text or "")[:24],
            result="passed",
            corrected=corrected,
        )
    except Exception:  # noqa: BLE001
        pass
    return _review_view(
        mistake,
        getattr(mistake, "repetition", None),
        mastered=corrected or _status_value(mistake) == MistakeStatus.RESOLVED.value,
        independent=True,
        hints_level=0,
    )


def pending_grading(store: MistakeStore, *, child_id: str = "default") -> list[Mistake]:
    """判分歧义待家长确认的错题（ACTIVE 且 needs_review），按创建时间倒序。"""
    return [
        m for m in store.list(child_id=child_id, status="active")
        if m.needs_review
    ]
