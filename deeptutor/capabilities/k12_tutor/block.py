"""K12 学生模式系统块 —— LinKey 学生画像 × ai-study-desk guardrails 的接缝。

激活条件:turn 请求的 config_overrides 携带 ``k12_tutor: true``(前端在
学生画像开启时随 start_turn 注入,见 web/lib/student-profile.ts)。

本模块刻意不走 modules/manifests 打包体系:量级不足以立独立 wheel,
且要避开 prepare_runtime 的 26-wheel 数量校验——以 pipeline 内缝线的
方式注入系统块,文件保持自包含(仅标准库 + deeptutor.capabilities 协议)。
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from deeptutor.capabilities.k12_tutor.profile import read_grade_band
from deeptutor.capabilities.k12_tutor.prompts import build_system_block
from deeptutor.capabilities.protocol import PromptBlock

#: error_tags → 家长/孩子看得懂的错因名。
_ERROR_TAG_CN = {
    "concept_confusion": "概念混淆",
    "calculation": "计算失误",
    "misread": "审题失误",
    "modeling_failure": "建模失败",
    "reasoning_break": "推理断裂",
}


def k12_tutor_requested(overrides: dict[str, Any] | None) -> bool:
    """turn 的 config_overrides 是否要求 K12 学生辅导纪律。"""
    return bool((overrides or {}).get("k12_tutor"))


def child_memory_digest(child_id: str) -> str:
    """Public learner-profile block for full-solve prompts (no Socratic gate)."""
    return _child_memory_digest(child_id)


def _child_memory_digest(child_id: str) -> str:
    """从错题台账生成"孩子画像"注入块（2026-11-21 memory 接入）。

    与上游工具式 memory（per-workspace、需模型主动 read_memory）不同，
    这里做**确定性注入**：每轮讲题把该 child 的错因分布、常错知识点、
    最近错题压成一小段提示，模型讲题时自然使用。数据按 child_id 隔离，
    多档案家庭不会互相污染；无错题时返回空串（新用户保持干净）。
    """
    if not child_id:
        return ""
    try:
        from deeptutor.services.mistakes.models import MistakeStatus
        from deeptutor.services.mistakes.store import MistakeStore

        items = [
            m
            for m in MistakeStore().list(child_id=child_id)
            if m.status == MistakeStatus.ACTIVE
        ]
        if not items:
            extra = _tutor_study_profile_lines(child_id)
            if not extra:
                return ""
            return "【这个孩子的学习档案（讲题时自然用上，不要一次全部罗列）】\n" + extra
        tag_counts = Counter(t for m in items for t in (m.error_tags or []))
        kp_counts = Counter(k for m in items for k in (m.knowledge_points or []))
        recent = [
            (m.question_text or "").strip()[:36]
            for m in sorted(items, key=lambda x: x.updated_at or 0, reverse=True)[:3]
            if (m.question_text or "").strip()
        ]
        lines = [
            "【这个孩子的学习档案（讲题时自然用上，不要一次全部罗列）】",
            f"- 错题本里还有 {len(items)} 道待订正。",
        ]
        if tag_counts:
            lines.append(
                "- 主要错因："
                + "、".join(
                    f"{_ERROR_TAG_CN.get(k, k)}{v}次" for k, v in tag_counts.most_common(3)
                )
                + "。"
            )
        if kp_counts:
            lines.append(
                "- 常错知识点：" + "、".join(k for k, _ in kp_counts.most_common(3)) + "。"
            )
        if recent:
            lines.append("- 最近做错的题：" + "；".join(recent) + "。")
        lines.append(
            "- 画像只用于调整提示力度、选例和检查步骤。直接从本题切入，不要复述个人记录。"
            "禁止声称学生之前做错过、反复出错或推断其过去的错因；相似知识点、"
            "汇总标签和掌握度都不能证明本题的错误历史。不要因此跳过审题。"
        )
        extra = _tutor_study_profile_lines(child_id)
        if extra:
            lines.append(extra)
        return "\n".join(lines)
    except Exception:  # noqa: BLE001 — 画像失败不能挡讲题
        return ""


def _tutor_study_profile_lines(child_id: str) -> str:
    """Practice bank + study plan lines from the unified child profile.

    Appended only when those new records exist, so a brand-new learner still
    gets an empty digest and existing mistake-only behaviour is unchanged.
    """
    if not child_id:
        return ""
    try:
        from deeptutor.services.tutor_study.profile import build_profile

        profile = build_profile(child_id)
        lines: list[str] = []
        bank = profile.get("bank") or {}
        if bank.get("total"):
            lines.append(
                f"- 练习题库 {bank['total']} 题，已掌握 {bank.get('mastered', 0)} 题，待复习 {bank.get('due', 0)} 题。"
            )
        objective = (profile.get("plan") or {}).get("next")
        if objective:
            lines.append(f"- 当前学习计划下一步：{objective.get('title')}。")
        return "\n".join(lines)
    except Exception:  # noqa: BLE001
        return ""


def _knowledge_card_digest(question_text: str, student_band: str = "") -> str:
    """按题目文本归类内置知识卡，返回"标准口径"注入块（2026-12-03 Phase 3）。

    内置库走**目录命中**（确定性 bigram 匹配，零 token、毫秒级），不是 RAG。
    摘要只含定义/关键点/常见错法/讲法顺序——例题带答案，绝不进讲题块
    （见 services/knowledge_cards/digest.py 的红线说明）。归类失败返回空串，
    讲题回退自由发挥链路：宁可不归类，不可错归类。

    Phase 7（2026-12-03）：
    - L3：未命中落遥测（缺口清单回流扩卡，静默失败）；
    - L4：命中卡学段高于学生档位时，追加超纲警示行。
    """
    text = str(question_text or "").strip()
    if not text:
        return ""
    try:
        from deeptutor.services.question_text import extract_question_text

        text = extract_question_text(text) or text
    except Exception:  # noqa: BLE001 — extraction is best-effort
        pass
    try:
        from deeptutor.services.knowledge_cards.digest import card_digest
        from deeptutor.services.knowledge_cards.match import match_question

        hits = match_question(text, top_k=1, min_title=1)
        if not hits:
            _log_unmatched_telemetry(text, student_band)
            return ""
        card, score = hits[0]
        digest = card_digest(card)
        if not digest:
            return ""
        warning = ""
        if student_band:
            try:
                from deeptutor.services.knowledge_cards.runtime_context import (
                    band_conflict_warning,
                )

                warning = band_conflict_warning(card, student_band)
            except Exception:  # noqa: BLE001
                warning = ""
        head = f"（已按题干归类到知识点卡 {card['id']}，命中分 {score:.0f}）\n{digest}"
        try:
            from deeptutor.services.curriculum_context import format_lesson_kg_context

            kg_block = format_lesson_kg_context(str(card.get("id") or ""), language="zh", tutor_recap=True)
            if kg_block:
                head = f"{head}\n\n{kg_block}"
        except Exception:  # noqa: BLE001 — 图谱上下文失败不能挡讲题
            pass
        return f"{head}\n{warning}" if warning else head
    except Exception:  # noqa: BLE001 — 归类失败不能挡讲题
        return ""


def _log_unmatched_telemetry(text: str, band: str) -> None:
    """未命中遥测（Phase 7/L3）——静默失败，绝不挡讲题。"""
    try:
        from deeptutor.services.knowledge_cards.telemetry import log_unmatched

        log_unmatched(text, source="chat", band=band)
    except Exception:  # noqa: BLE001
        pass


def k12_tutor_system_block(
    overrides: dict[str, Any] | None, question_text: str = ""
) -> PromptBlock | None:
    """学段语域 + 苏格拉底纪律 + 反抄答案红线 + 孩子画像 + 知识点口径的系统块;未激活返回 None。"""
    if not k12_tutor_requested(overrides):
        return None
    child_id = str((overrides or {}).get("child_id") or "")
    band = str((overrides or {}).get("grade_band") or "")
    if not band:
        # 多档案场景优先按孩子自己的学段（profiles 台账），再退回全局档位。
        try:
            if child_id:
                from deeptutor.services import profiles as _profiles

                band = _profiles.grade_band_for(child_id)
        except Exception:  # noqa: BLE001
            band = ""
        band = band or read_grade_band()
    content = build_system_block(band)
    memory = _child_memory_digest(child_id)
    if memory:
        content = f"{content}\n\n{memory}"
    card_block = _knowledge_card_digest(question_text, student_band=band)
    if card_block:
        content = f"{content}\n\n{card_block}"
    else:
        # Phase 6（2026-12-03）：没卡 ≠ 没边界。未命中内置卡时明确教学纪律，
        # 防止模型自由发挥引入超纲方法/野路子技巧把学生教歪。
        content = (
            f"{content}\n\n"
            "【知识卡覆盖说明】本题未命中内置知识点库：按上述纪律讲，术语符号与"
            "国家课程标准教材一致；确需超出学段的方法时必须先声明「你现在还没学，"
            "课本要求的方法是……」，优先给课内方法；不确定的结论不编造。"
        )
    return PromptBlock(name="k12_tutor", content=content)


__all__ = ["child_memory_digest", "k12_tutor_requested", "k12_tutor_system_block"]
