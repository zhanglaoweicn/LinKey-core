"""Systematic teaching plan: exam point → key points → plain breakdown → follow-ups → recommendations.

Deterministic and local-first. It joins existing assets (knowledge cards,
structure hints, curriculum graph, lessons and practice) without claiming that
cloud lessons are available when the feature flag is off.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
import os
import re
from typing import Any

from deeptutor.services.answer_verification import suggest_followups

_STEP_LINE_RE = re.compile(r"^\s*(?:第?\s*\d+\s*[.、．:：)）]|[（(]\s*\d+\s*[）)]|[-*•])\s*(.+)$")


def _clean(text: Any, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


def _card_for_question(question_text: str, subject: str = "") -> dict[str, Any] | None:
    try:
        from deeptutor.services.knowledge_cards.match import match_question
        from deeptutor.services.knowledge_cards.store import list_cards
        from deeptutor.services.question_text import extract_question_text

        question_text = extract_question_text(question_text) or question_text
        subj = str(subject or "").strip().lower()
        cards = list_cards()
        # A unique chapter heading can be missed by token overlap scoring.
        heading = question_text.strip().rstrip("？?。")
        if 3 <= len(heading) <= 80:
            exact = [c for c in cards
                     if (subj in ("", "other", "unknown") or c.get("subject") == subj)
                     and str(c.get("title") or "").split("：", 1)[0].strip() == heading]
            if len(exact) == 1:
                return exact[0]
        if subj and subj not in ("other", "unknown"):
            same = [c for c in cards if str(c.get("subject") or "") == subj]
            if same:
                hits = match_question(question_text, cards=same, top_k=1, min_title=1)
                if hits:
                    return hits[0][0]
        hits = match_question(question_text, cards=cards, top_k=1, min_title=1)
        return hits[0][0] if hits else None
    except Exception:  # noqa: BLE001 — matching is best effort
        return None


def _get_card(card_id: str, home: str | os.PathLike | None = None) -> dict[str, Any] | None:
    if not card_id:
        return None
    try:
        from deeptutor.services.knowledge_cards.store import get_card

        card = get_card(card_id, home=home)
        return card if isinstance(card, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _solution_steps(solution_text: str, steps: list[Any] | None, max_steps: int = 6) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if isinstance(steps, list):
        for index, step in enumerate(steps[:max_steps], start=1):
            if isinstance(step, dict):
                claim = _clean(step.get("claim") or step.get("title") or step.get("step"), 120)
                expression = _clean(step.get("expression") or step.get("formula"), 120)
                result = _clean(step.get("result") or step.get("detail"), 120)
            else:
                text = _clean(step, 200)
                if "｜" in text:
                    claim, rest = text.split("｜", 1)
                    expression, result = _clean(claim, 80), _clean(rest, 140)
                    claim = ""
                elif "|" in text:
                    claim, rest = text.split("|", 1)
                    expression, result = _clean(claim, 80), _clean(rest, 140)
                    claim = ""
                else:
                    claim, expression, result = "", "", text
            if claim or expression or result:
                out.append({
                    "index": str(index),
                    "claim": claim,
                    "expression": expression,
                    "result": result,
                    "formal": "；".join(part for part in (claim, expression, result) if part),
                })
        if out:
            return out
    for line in str(solution_text or "").splitlines():
        raw = line.strip()
        if len(raw) < 4:
            continue
        match = _STEP_LINE_RE.match(raw)
        body = _clean(match.group(1) if match else raw, 180)
        if not body:
            continue
        out.append({
            "index": str(len(out) + 1),
            "claim": body[:60],
            "expression": "",
            "result": body,
            "formal": body,
        })
        if len(out) >= max_steps:
            break
    return out


def _related_ids(card_id: str, card: dict[str, Any], home: str | os.PathLike | None = None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen = {card_id}
    try:
        from deeptutor.services import curriculum_context as cc

        for rel, rows in (
            ("prerequisite", cc.prerequisites_of(card_id, depth=2, include_unreviewed=False, home=home)),
            ("successor", cc.successors_of(card_id, depth=1, include_unreviewed=False, home=home)),
        ):
            for row in rows or []:
                if row.get("review") not in ("human_reviewed", "ai_reviewed"):
                    continue
                rid = str(row.get("id") or "").strip()
                if rid and rid not in seen:
                    seen.add(rid)
                    out.append({"id": rid, "name": str(row.get("name") or rid), "relation": rel})
    except Exception:  # noqa: BLE001
        pass
    return out[:8]


def _lesson_availability(card_id: str, home: str | os.PathLike | None = None) -> dict[str, Any]:
    try:
        from deeptutor.services.feature_flags import feature_enabled

        enabled = feature_enabled("knowledge_micro_lessons", home)
    except Exception:  # noqa: BLE001
        enabled = False
    local_file = False
    try:
        from deeptutor.services.knowledge_cards.store import builtin_lesson_file

        local_file = builtin_lesson_file(card_id, home) is not None
    except Exception:  # noqa: BLE001
        local_file = False
    if not enabled:
        return {
            "card_id": card_id,
            "has_lesson": bool(local_file),
            "availability": "paused",
            "note": "知识点动画微课当前暂停（本地/云端入口关闭）；可先看知识卡步骤与练习。",
        }
    if local_file:
        return {
            "card_id": card_id,
            "has_lesson": True,
            "availability": "local",
            "note": "本地知识点微课可用",
        }
    return {
        "card_id": card_id,
        "has_lesson": False,
        "availability": "available_if_cloud",
        "note": "本地无内置微课；如已配置云端微课可在知识点页查看。",
    }


def _mistake_count(card_id: str, child_id: str, home: str | os.PathLike | None = None) -> int:
    try:
        from deeptutor.services.mistakes.store import MistakeStore

        return sum(
            1 for m in MistakeStore(home=home).list(child_id=child_id)
            if str(getattr(m, "card_id", "") or "") == card_id
        )
    except Exception:  # noqa: BLE001
        return 0


def _practice_for(card: dict[str, Any] | None, card_id: str, child_id: str, home: str | os.PathLike | None = None) -> list[dict[str, Any]]:
    if not isinstance(card, dict):
        return []
    rows: list[dict[str, Any]] = []
    for example in (card.get("example_problems") or [])[:3]:
        if isinstance(example, dict):
            question = _clean(example.get("question") or example.get("stem"), 180)
            if question:
                rows.append({
                    "card_id": card_id,
                    "title": _clean(card.get("title"), 60),
                    "question": question,
                    "answer_hidden": True,
                    "source": "card.example_problems",
                })
        elif str(example or "").strip():
            rows.append({
                "card_id": card_id,
                "title": _clean(card.get("title"), 60),
                "question": _clean(example, 180),
                "answer_hidden": True,
                "source": "card.example_problems",
            })
    return rows


def _mastery_evidence(card: dict[str, Any] | None) -> list[str]:
    if not isinstance(card, dict):
        return []
    return [
        _clean(item, 240)
        for item in (card.get("mastery_evidence") or [])[:5]
        if _clean(item, 240)
    ]


def _card_diagnostic(card: dict[str, Any] | None) -> dict[str, Any] | None:
    """Expose card v3 diagnostic guidance without fabricating missing fields.

    ``response_levels.full`` and ``diagnostic.prompt`` originate from the
    card's example and are intended for the post-explanation/teaching view,
    not for the in-solution hint digest.
    """
    if not isinstance(card, dict):
        return None
    raw = card.get("diagnostic")
    if not isinstance(raw, dict):
        return None
    levels_raw = raw.get("response_levels") if isinstance(raw.get("response_levels"), dict) else {}
    levels = {
        key: _clean(levels_raw.get(key), 500)
        for key in ("gap", "partial", "full")
        if _clean(levels_raw.get(key), 500)
    }
    patterns: list[dict[str, Any]] = []
    for index, item in enumerate(raw.get("error_patterns") or []):
        if not isinstance(item, dict):
            continue
        pattern = _clean(item.get("pattern"), 240)
        if not pattern:
            continue
        patterns.append({
            "id": str(item.get("id") or f"diag_{index + 1}"),
            "pattern": pattern,
            "kind": str(item.get("kind") or "misconception"),
            "revealed_by": _clean(item.get("revealed_by"), 240),
            "next_move": _clean(item.get("next_move"), 240),
            "reteach_prerequisite_id": item.get("reteach_prerequisite_id"),
        })
    probes = [
        _clean(item, 240)
        for item in (raw.get("probe_deeper") or [])[:4]
        if _clean(item, 240)
    ]
    if not (levels or patterns or probes or _clean(raw.get("prompt"), 400)):
        return None
    return {
        "prompt": _clean(raw.get("prompt"), 400),
        "response_levels": levels,
        "error_patterns": patterns[:4],
        "probe_deeper": probes,
        "poe_task": _clean(raw.get("poe_task"), 300) or None,
    }


@lru_cache(maxsize=2)
def _chapter_index(path: Path, modified: int):
    rows = json.loads(path.read_text("utf8"))["points"]
    return {r["id"]: " · ".join(dict.fromkeys(
        str(x).strip() for x in (r.get("book_label"), r.get("chapter"),
        r.get("section") if (r.get("section") or "") not in (r.get("chapter") or "") else "") if x
    )) for r in rows}


def _location(card, home):
    from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir
    try:
        root = _resolve_knowledge_subdir("k12", home)
        if root:
            path = root / "index.json"
            label = _chapter_index(path, path.stat().st_mtime_ns).get(card["id"])
            if label:
                return label
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return _clean(card.get("chapter"))


# Supplemental practice for cards with only one worked example.
# Keep the answer key separate from the student-facing prompt.
_TRANSFER = {
    "math-019": ("点 A(-2, 3) 向右平移 5 个单位再向下平移 4 个单位，新坐标是什么？", "(3, -1)"),
    "math-027": ("一共买 10 支笔，单价分别为 2 元和 5 元，共花 32 元。两种笔各买了几支？", "2 元笔 6 支，5 元笔 4 支"),
    "math-031": ("要了解全校学生每天阅读时长，只问图书馆里的人合理吗？怎样改进抽样？", "有选择偏差，可分年级随机抽样"),
    "math-032": ("将 3、5、6、8、9 按 [0,5) 和 [5,10) 分组，两个组的频数分别是多少？", "1 和 4"),
    "math-042": ("A(0, 1)、B(4, 2)，P 在 x 轴上。用轴对称求 PA + PB 的最小值。", "5"),
    "math-048": ("解方程 x/(x-2) = 2/(x-2)。去分母得到的值能代回吗？", "x=2 使分母为零，原方程无解"),
    "math-058": ("甲方案每次 5 元，乙方案先付 12 元后每次 3 元。使用几次时总费用相同？", "6 次"),
    "math-060": ("甲组 4、5、6，乙组 1、5、9。哪组更稳定？用极差说明。", "甲组，极差 2 小于 8"),
    "math-064": ("把 y=x²-6x+11 配方，写出顶点及最小值。", "(x-3)²+2，顶点 (3,2)，最小值 2"),
    "physics-004": ("小车前 60 米用 10 秒，后 60 米用 20 秒。全程平均速度是多少？为什么不能直接平均两段速度？", "4 米每秒，两段用时不同"),
    "biology-s061": ("草、兔、鹰组成的食物链中，谁是生产者？按能量流动方向写出食物链。", "草，草→兔→鹰"),
    "chemistry-020": ("森林防火隔离带主要破坏了燃烧的哪个条件？", "移除可燃物，使燃烧难以蔓延"),
}


def _review_card(card, related, home):
    """Versioned display model over existing cards. Never write to the source."""
    raw = card.get("diagnostic") or {}
    if not isinstance(raw, dict) or not str(raw.get("prompt") or "").strip():
        return None
    check = raw["prompt"].strip()
    prerequisites = {r["id"]: r["name"] for r in related if r["relation"] == "prerequisite"}
    errors = []
    for item in (_card_diagnostic(card) or {}).get("error_patterns", []):
        if item.get("next_move"):
            errors.append({"pattern": item["pattern"], "hint": item["next_move"],
                           "prerequisite": prerequisites.get(str(item.get("reteach_prerequisite_id")), "")})
    levels = raw.get("response_levels")
    from deeptutor.services.card_practice import VARIANTS, PROBES
    cid = card["id"]
    pair = next(((str(ex["question"]).strip(), str(ex.get("answer") or "").strip())
                 for ex in card.get("example_problems") or []
                 if isinstance(ex, dict) and str(ex.get("question") or "").strip() not in ("", check)), None)
    variant = pair is None and cid in VARIANTS
    question, answer = pair or _TRANSFER.get(cid) or VARIANTS.get(cid, ("", ""))
    result = {"version": 2, "location": _location(card, home), "check": check,
              "answer": str(levels.get("full") or "") if isinstance(levels, dict) else "",
              "errors": errors, "transfer": question, "transfer_answer": answer, "variant": variant}
    if cid in PROBES:
        prompt, choices, correct, feedback, contrast = PROBES[cid]
        result.update(probe=dict(prompt=prompt, choices=choices, correct=correct, feedback=feedback),
                      contrast=contrast)
    return result


def build_teaching_plan(
    question_text: str,
    solution_text: str = "",
    *,
    subject: str = "",
    grade_band: str = "",
    child_id: str = "default",
    steps: list[Any] | None = None,
    standard_answer: str = "",
    home: str | os.PathLike | None = None,
    include_recommendations: bool = True,
) -> dict[str, Any]:
    """Build exam-point/key-point/plain-step plan + post-explanation recommendations."""
    question = str(question_text or "").strip()
    if not question and not solution_text:
        return {"ok": False, "error": "question_text 或 solution_text 必填"}
    card = _card_for_question(question, subject=subject) if question else None
    card_id = str((card or {}).get("id") or "")
    if not card_id and question:
        try:
            from deeptutor.services.knowledge_cards.runtime_context import align_card_id

            card_id = align_card_id(question, subject)
        except Exception:  # noqa: BLE001
            card_id = ""
        if card_id and card is None:
            card = _get_card(card_id, home)
    if not card and card_id:
        card = _get_card(card_id, home)

    structure: dict[str, Any] | None = None
    if question:
        try:
            from deeptutor.services.mistakes.structure import structure_hint

            structure = structure_hint(question, subject=subject, kp_label=str((card or {}).get("title") or ""))
        except Exception:  # noqa: BLE001
            structure = None

    title = _clean((card or {}).get("title") or (structure or {}).get("title"), 80)
    definition = _clean((card or {}).get("definition"), 320)
    exam_point = {
        "matched": bool(card_id or structure),
        "card_id": card_id,
        "title": title or "未定位到知识卡",
        "one_liner": _clean((structure or {}).get("one_liner"), 160),
        "definition": definition,
        "subject": str((card or {}).get("subject") or subject or ""),
        "grade": str((card or {}).get("grade") or ""),
        "chapter": str((card or {}).get("chapter") or ""),
        "source": "card+structure" if (card and structure) else ("card" if card else ("structure" if structure else "none")),
    }
    key_points = [_clean(k, 140) for k in ((card or {}).get("key_points") or []) if _clean(k, 140)]
    if not key_points and structure and structure.get("one_liner"):
        key_points = [_clean(structure.get("one_liner"), 140)]
    if not key_points and definition:
        key_points = [definition]

    formal_steps = _solution_steps(solution_text, steps)
    card_steps = [
        {
            "title": _clean((s or {}).get("step") if isinstance(s, dict) else s, 80),
            "plain": _clean((s or {}).get("detail") if isinstance(s, dict) else s, 220),
        }
        for s in ((card or {}).get("teaching_steps") or [])[:6]
        if isinstance(s, (dict, str)) and ((isinstance(s, dict) and (s.get("step") or s.get("detail"))) or (isinstance(s, str) and s.strip()))
    ]
    breakdown: list[dict[str, Any]] = []
    count = max(len(formal_steps), len(card_steps), 1)
    for index in range(count):
        formal = formal_steps[index] if index < len(formal_steps) else {}
        plain = card_steps[index] if index < len(card_steps) else {}
        breakdown.append({
            "index": index + 1,
            "title": plain.get("title") or formal.get("claim") or f"第 {index + 1} 步",
            "plain": plain.get("plain") or formal.get("formal") or formal.get("result") or "按题目条件逐步推导",
            "formal": formal.get("formal") or "",
            "self_check": "这一步用了哪个条件/公式？如果去掉这个条件，结论还成立吗？",
        })
    traps = []
    for trap in (card or {}).get("common_mistakes") or []:
        if isinstance(trap, dict):
            text = _clean(trap.get("wrong") or trap.get("trap"), 140)
            fix = _clean(trap.get("why") or trap.get("fix"), 180)
            if text:
                traps.append({"trap": text, "fix": fix})
        elif str(trap or "").strip():
            traps.append({"trap": _clean(trap, 140), "fix": ""})
    for trap in (structure or {}).get("traps") or []:
        if isinstance(trap, dict) and trap.get("trap"):
            traps.append({"trap": _clean(trap.get("trap"), 140), "fix": _clean(trap.get("fix"), 180)})
    coverage_check = [_clean(item, 140) for item in ((structure or {}).get("coverage_check") or []) if _clean(item, 140)]

    mastery_evidence = _mastery_evidence(card)
    diagnostic = _card_diagnostic(card)
    followups = [
        item for item in suggest_followups(
            question,
            solution_text,
            subject=subject or exam_point["subject"],
            steps=[s for s in formal_steps],
        )
        if isinstance(item, dict)
    ]
    seen_prompts = {str(item.get("prompt") or "").strip() for item in followups}
    for index, probe in enumerate((diagnostic or {}).get("probe_deeper") or [], start=1):
        if len(followups) >= 6:
            break
        text = _clean(probe, 220)
        if text and text not in seen_prompts:
            followups.append({
                "id": f"card_probe:{index}",
                "label": "本考点追问",
                "prompt": text,
                "focus": "card_probe",
            })
            seen_prompts.add(text)
    plan: dict[str, Any] = {
        "ok": True,
        "exam_point": exam_point,
        "key_points": key_points[:5],
        "mastery_evidence": mastery_evidence,
        "diagnostic": diagnostic,
        "breakdown": breakdown,
        "traps": traps[:4],
        "coverage_check": coverage_check[:4],
        "followups": followups[:6],
        "standard_answer_present": bool(str(standard_answer or "").strip()),
    }
    if include_recommendations:
        related = _related_ids(card_id, card or {}, home) if card_id else []
        lessons: list[dict[str, Any]] = []
        practice: list[dict[str, Any]] = []
        if card and card_id:
            plan["review_card"] = _review_card(card, related, home)
        candidates = ([{"id": card_id, "name": title, "relation": "current"}] if card_id else []) + related
        for candidate in candidates[:6]:
            cid = candidate["id"]
            ccard = card if cid == card_id else _get_card(cid, home)
            lesson = _lesson_availability(cid, home)
            lesson.update({
                "title": _clean((ccard or {}).get("title") or candidate.get("name"), 70),
                "relation": candidate.get("relation", ""),
            })
            lessons.append(lesson)
            practice.extend(_practice_for(ccard, cid, child_id, home)[:2])
        # Include related mistakes count without exposing answers.
        practice_meta = []
        for row in practice[:6]:
            row = dict(row)
            row["mistake_count"] = _mistake_count(row["card_id"], child_id, home)
            practice_meta.append(row)
        next_steps = []
        if exam_point["matched"]:
            next_steps.append("先用自己的话复述考点和关键步骤，再进入练习。")
        if practice_meta:
            next_steps.append("完成 2–3 道同考点练习；答错会自动进入错题本闭环。")
        if lessons and all(l.get("availability") == "paused" for l in lessons):
            next_steps.append("知识点动画微课当前暂停；可先看知识卡/解析，待恢复后再看动画课。")
        plan["recommendations"] = {
            "lessons": lessons,
            "practice": practice_meta,
            "next_steps": next_steps,
            "note": "推荐只引用已匹配的知识卡/图谱关系；无匹配时不编造课程。",
        }
    return plan


__all__ = ["build_teaching_plan"]
