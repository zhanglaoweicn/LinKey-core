"""辅导对话疑似错题入库（T2.5 mark_confusion 的 WP4 消费端）。

与批改入库（grading.ingest_graded_mistake）的差异：
- source=TUTOR_DIALOGUE：这是辅导对话里**观察到**的困惑信号（学生说不会/卡住），
  不是一次批改判定——没有"孩子的作答 vs 正确答案"的对错结论；
- needs_review=True：标成“判分待确认”，家长可以在家长视图改判；
  但**不再阻塞复习**——孩子可以先练，首次复习结果会把 needs_review 清掉。
  本产品面向“家长不懂也不会教”的场景，不能把家长的数学判断变成训练门槛。
"""

from __future__ import annotations

from typing import Any

from deeptutor.services.mistakes.models import ErrorTag, Mistake, MistakeSource, MistakeStatus
from deeptutor.services.mistakes.store import MistakeStore


def _coerce_confusion_bbox(raw: list[float] | tuple[float, ...] | None) -> list[int] | None:
    """溯源 bbox 收口（与 grading._coerce_source_bbox 同规则，避免循环 import 复制一份）。"""
    from deeptutor.services.mistakes.grading import _coerce_source_bbox

    return _coerce_source_bbox(raw)

VALID_CONFUSION_TAGS = frozenset(t.value for t in ErrorTag)


def ingest_confusion_event(
    store: MistakeStore,
    *,
    question_text: str,
    reason: str,
    question_latex: str = "",
    child_answer: str = "",
    child_id: str = "default",
    grade_band: str = "",
    subject: str = "",
    knowledge_points: list[str] | None = None,
    options: dict[str, str] | None = None,
    source_bbox: list[float] | tuple[float, ...] | None = None,
    source_page_id: str = "",
    needs_review: bool = True,
) -> Mistake:
    """把一条 mark_confusion 事件写成错题台账里的一笔疑似记录。"""
    tag = reason if reason in VALID_CONFUSION_TAGS else ErrorTag.CONCEPT_CONFUSION.value
    # 学段缺省时按当前学习档案补齐，而不是把所有错题硬标成小学。
    if not str(grade_band or "").strip():
        try:
            from deeptutor.services import profiles

            grade_band = profiles.grade_band_for(profiles.resolve(child_id))
        except Exception:  # noqa: BLE001 — 档案缺失不挡入库
            grade_band = ""
    # 同题去重（2026-11-18）：口述卡/画布收题可能对同一道题重复提交——
    # 旧实现每次都 add，错题本会出现两条一模一样的题，训练也会练两遍。
    # 复用批改入库的 bigram 查重；命中只补空缺字段，不新增。
    try:
        from deeptutor.services.mistakes.grading import _find_duplicate_mistake

        duplicate = _find_duplicate_mistake(store, question_text, child_id or "default")
    except Exception:  # noqa: BLE001 — 查重失败宁可多录，不可漏录
        duplicate = None
    if duplicate is not None:
        changed = False
        if not duplicate.wrong_answer and child_answer:
            duplicate.wrong_answer = str(child_answer)[:200]
            changed = True
        if not duplicate.options and options:
            duplicate.options = {
                str(k): str(v) for k, v in options.items() if str(v).strip()
            }
            changed = True
        if not duplicate.source_page_id and source_page_id:
            duplicate.source_page_id = str(source_page_id)[:120]
            changed = True
        if not duplicate.source_bbox:
            bbox = _coerce_confusion_bbox(source_bbox)
            if bbox:
                duplicate.source_bbox = bbox
                changed = True
        if not str(duplicate.grade_band or "").strip() and str(grade_band or "").strip():
            duplicate.grade_band = str(grade_band)
            changed = True
        if not needs_review and duplicate.needs_review:
            # 学生这次明确说“不会做”，比之前的“疑似”更强；清掉待确认。
            duplicate.needs_review = False
            changed = True
        if changed:
            store.update(duplicate)
        return duplicate
    # 图谱锚定（P1）：未显式给知识点时，按题干匹配已装图谱的概念——
    # 未装图谱/无命中保持空表（空 = 未锚定，展示「待归因」，不造假）
    try:
        from deeptutor.services.mistakes.knowledge_points import classify

        subject, _ = classify(subject, question_text, [])
    except Exception:  # noqa: BLE001 — 归组失败不阻塞入库
        pass
    points = list(knowledge_points or [])
    if not points:
        try:
            from deeptutor.services.k12_graph import anchor_knowledge_points

            # 学科信号已知时交给匹配器锁定同科，避免“体积分数”误配到
            # 数学“分数”卡这种跨科锚定。
            points = anchor_knowledge_points(question_text, str(subject or ""))
        except Exception:  # noqa: BLE001 — 锚定失败不阻塞入库
            points = []
    try:
        from deeptutor.services.mistakes.knowledge_points import classify

        subject, points = classify(subject, question_text, points)
    except Exception:  # noqa: BLE001 — 归组失败不阻塞入库
        pass
    mistake = Mistake(
        child_id=child_id or "default",
        grade_band=str(grade_band or ""),
        subject=subject or "other",
        question_text=question_text,
        question_latex=question_latex,
        wrong_answer=child_answer,
        correct_answer="",          # 没有判定就没有正确答案——空是诚实的值
        error_tags=[tag],
        knowledge_points=points,
        source=MistakeSource.TUTOR_DIALOGUE,
        status=MistakeStatus.ACTIVE,
        # 学生明确说“不会做”时由调用方传 False（直接进错题本）；
        # 辅导对话里的“疑似没懂”仍默认 True，家长可改判。
        needs_review=bool(needs_review),
        repetition=None,            # 不自动排复习（与批改入库的关键差异）
        options={str(k): str(v) for k, v in (options or {}).items() if str(v).strip()},
        teacher_verdict="unknown",  # 学生自报=老师没判；诚实缺省
        # mistake_analysis 留空：这里只有卡住信号没有错因叙述，空 = 诚实
        source_bbox=_coerce_confusion_bbox(source_bbox),
        source_page_id=str(source_page_id or "")[:120],
    )
    # 掌握度初始估算（rule 源；needs_review 扣减生效——判分未定不往掌握方向报）
    from deeptutor.services.mistakes.review import refresh_mastery

    refresh_mastery(mistake)
    store.add(mistake)
    return mistake


def confusion_event_payload(mistake: Mistake) -> dict[str, Any]:
    """下行事件体（k12.confusion）。schema 见 docs/k12/k12-events.md。

    P2 消费 1（诊断回溯）：图谱锚定的前置链作为 `prereqs` 附带发货——
    家长确认队列直接能看到"先补什么"；图谱不可用时字段缺席（不阻塞）。
    """
    payload: dict[str, Any] = {
        "type": "k12.confusion",
        "mistake_id": mistake.id,
        "child_id": mistake.child_id,
        "error_tag": mistake.error_tags[0] if mistake.error_tags else "",
        "question_text": mistake.question_text,
        "needs_review": mistake.needs_review,
    }
    try:
        from deeptutor.services.k12_graph import prereq_gap_event

        gap = prereq_gap_event(mistake.child_id, mistake.question_text, mistake.knowledge_points)
        if gap is not None:
            payload["prereqs"] = gap["prereqs"]
    except Exception:  # noqa: BLE001
        pass
    return payload
