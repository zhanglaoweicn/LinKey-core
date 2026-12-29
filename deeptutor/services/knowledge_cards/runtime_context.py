"""知识卡 → 生成链路口径注入（2026-12-03 Phase 5，四链路讲法同源）。

LinKey 四种解题链路共用同一张过审知识卡作"备课卡"：
- 对话解题：capabilities/k12_tutor/block.py 系统块注入（Phase 3，走本模块同款归类）；
- 动画解题（agents/math_animator）/ 画图解题（agents/visualize）：管线第一阶段
  （概念分析）注入本模块 ``teaching_block(mode="visual")``；
- 视频课件长尾生成（agents/video_lesson）：课稿撰写注入 ``mode="lesson"``。
- 画图解题通用路径（chat engine loop）：loop/pipeline.py 按能力名注入。

边界纪律（2026-12-03 Phase 6，"知识卡约束一切流程"）：
- **命中知识卡** → 注入卡口径块（讲法同源）；
- **未命中知识卡** → 不允许自由放飞，落 ``teaching_block`` 的**兜底教学边界块**
  （学段纪律/教材术语/不编造/覆盖声明）。AI 讲错方向会让学生学歪，
  所以"没卡"≠"没边界"。
- 对话解题的兜底边界由 k12_tutor prompts 承担（学段语域+苏格拉底纪律常驻），
  本模块只补生成链路的兜底。

红线与 digest.py 完全一致：**例题带答案，绝不注入任何生成块**。
归类失败绝不挡生成（宁缺毋滥，与讲题块同一纪律）。
"""

from __future__ import annotations

from typing import Any

_MAX_CHARS = 1400
_STEP_CAP = 6
_MISTAKE_CAP = 3

_VISUAL_FORM_CN = {
    "formula": "公式推导",
    "table": "表格对比",
    "flow": "流程图/箭头推进",
    "number_line": "数轴",
    "geometry": "几何图形/辅助线",
    "bar_model": "条形图/线段图",
    "vector": "向量/箭头组",
    "function_graph": "函数图像",
    "diagram": "示意图",
    "3d": "立体图",
}


def _text(v: Any) -> str:
    return str(v or "").strip()


def _question_only(question_text: str) -> str:
    """Strip hand-off wrappers ("请用图示…"/"题目："/错题上下文) before matching."""
    text = str(question_text or "").strip()
    if not text:
        return ""
    try:
        from deeptutor.services.question_text import extract_question_text

        return extract_question_text(text) or text
    except Exception:  # noqa: BLE001 — extraction is best-effort
        return text


def _card_band(card: dict[str, Any]) -> str:
    """从卡片 grade 文案（中文教材册次）归一化学段。无信息返回空串。"""
    grade = _text(card.get("grade"))
    if not grade:
        return ""
    if any(k in grade for k in ("必修", "高中", "高一", "高二", "高三")):
        return "senior_high"
    if any(k in grade for k in ("七年级", "八年级", "九年级", "初中")):
        return "junior"
    if any(k in grade for k in ("一年级", "二年级")):
        return "primary_low"
    if any(k in grade for k in ("三年级", "四年级", "五年级", "六年级", "小学")):
        return "primary_high"
    return ""


def grade_bridge(card: dict[str, Any], band: str) -> str:
    """Scaffold advanced cards without blocking enrichment or revision."""
    bands = ("primary_low", "primary_high", "junior", "senior_high")
    target = _card_band(card)
    if target in bands and band in bands and bands.index(target) > bands.index(band):
        return "\n知识卡高于学生当前学段。先用熟悉的具体例子解释新概念，补足前置步骤，不默认学生学过高学段公式。"
    return ""


def card_for_question(
    question_text: str,
    *,
    grade_band: str = "",
) -> dict[str, Any] | None:
    """题干 → 命中的知识卡（确定性 bigram 归类，零 token）。未命中返回 None。

    提供 grade_band 时优先同学段，未命中再从全库匹配，以支持跨学段复习和拓展。
    """
    text = _question_only(question_text)
    if not text:
        return None
    try:
        from deeptutor.services.knowledge_cards.match import match_question
        from deeptutor.services.knowledge_cards.store import list_cards

        cards = list_cards()
        band = str(grade_band or "").strip().lower()
        if band:
            same_band = [c for c in cards if _card_band(c) == band]
            if same_band:
                hits = match_question(text, cards=same_band, top_k=1, min_title=1)
                if hits:
                    return hits[0][0]
        # 同学段无命中再回退全库：允许学生跨学段问上一学段的题，
        # 但同段有命中时优先同段，避免高中题先命中初中同名卡。
        hits = match_question(text, cards=cards, top_k=1, min_title=1)
        if not hits:
            return None
        return hits[0][0]
    except Exception:  # noqa: BLE001 — 归类失败不能挡生成
        return None


def align_card_id(question_text: str, subject: str = "") -> str:
    """题干 → 内置知识卡 id（错题本对齐等场景用）。未命中返回空串。

    ``subject`` 提供时只在同学科卡内归类；同学科没有可靠命中就返回空串——
    跨科回退曾把化学“体积分数”配到数学“分数”卡，宁缺毋滥。
    """
    text = _question_only(question_text)
    if not text:
        return ""
    try:
        from deeptutor.services.knowledge_cards.match import match_question
        from deeptutor.services.knowledge_cards.store import list_cards

        subj = str(subject or "").strip().lower()
        if subj and subj not in ("other", "unknown"):
            same = [c for c in list_cards() if str(c.get("subject") or "") == subj]
            if not same:
                return ""
            hits = match_question(text, cards=same, top_k=1, min_title=1)
            return str(hits[0][0]["id"]) if hits else ""
        hits = match_question(text, top_k=1, min_title=1)
        if hits:
            return str(hits[0][0]["id"])
        return ""
    except Exception:  # noqa: BLE001 — 对齐失败返回空串
        return ""


def _steps_lines(card: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for i, s in enumerate((card.get("teaching_steps") or [])[:_STEP_CAP], 1):
        if isinstance(s, dict):
            head, detail = _text(s.get("step")), _text(s.get("detail"))
            out.append(f"{i}. {head}：{detail}" if head and detail else f"{i}. {head or detail}")
        else:
            out.append(f"{i}. {_text(s)}")
    return [x for x in out if x.strip() and x.strip() != "."]


def _mistakes_lines(card: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for m in (card.get("common_mistakes") or [])[:_MISTAKE_CAP]:
        if isinstance(m, dict):
            parts = [_text(v) for v in m.values() if _text(v)]
            line = "——".join(parts[:3]) if parts else ""
        else:
            line = _text(m)
        if line:
            out.append(f"- {line}")
    return out


def _clamp(text: str) -> str:
    if len(text) <= _MAX_CHARS:
        return text
    cut = text[:_MAX_CHARS].rsplit("\n", 1)[0]
    return cut + "\n- （口径卡过长，已截断）"


def visual_card_block(
    question_text: str,
    *,
    mode: str = "visual",
    student_band: str = "",
) -> str:
    """题干 → 生成链路口径块。

    - ``mode="visual"``（动画/画图）：讲法步骤即分镜顺序，另给可视化形式偏好；
    - ``mode="lesson"``（视频课件）：讲法步骤即课件推进顺序；
    - ``mode="solve"``（完整解题讲解）：讲法步骤即讲解顺序，禁止套用卡片例题。
    - ``student_band``：学生学段档位（Phase 7/L4）——卡学段高于学生时追加超纲警示。
    未命中知识卡返回空串——生成回退兜底教学边界，宁可不归类，不可错归类。
    """
    card = card_for_question(question_text, grade_band=student_band)
    if not card:
        return ""
    title, definition = _text(card.get("title")), _text(card.get("definition"))
    if not title or not definition:
        return ""
    if mode == "visual":
        label = "分镜/画面推进顺序"
    elif mode == "solve":
        label = "讲解顺序"
    else:
        label = "课件推进顺序"
    lines = [f"【本类题的标准口径（内置知识点库 {card['id']}：{title}）】"]
    if mode == "visual":
        lines.append(f"- 定义/法则（画面要表达的核心）：{definition}")
    elif mode == "solve":
        lines.append(f"- 定义/法则：{definition}")
    else:
        lines.append(f"- 一句话定义：{definition}")
    key_points = [_text(k) for k in (card.get("key_points") or []) if _text(k)]
    if key_points:
        lines.append("- 关键点：" + "；".join(key_points[:3]))
    mastery = [_text(item) for item in (card.get("mastery_evidence") or []) if _text(item)]
    if mastery:
        lines.append("- 掌握证据：" + "；".join(mastery[:3]))
    steps = _steps_lines(card)
    if steps:
        lines.append(f"- {label}（按此顺序推进，不要跳步）：\n" + "\n".join(steps))
    mistakes = _mistakes_lines(card)
    if mistakes:
        lines.append("- 学生最常错：\n" + "\n".join(mistakes))
        if mode == "visual":
            lines.append(
                "- 画面纪律：不要把上述错误画法当作正确示范呈现；"
                "若安排「先错后纠」桥段，纠错动作必须显式（打叉、标红、擦除重画）。"
            )
        elif mode == "solve":
            lines.append(
                "- 讲解纪律：不要把上述易错做法当作正确方法讲授；需要对比时明确标出错误点。"
            )
    if mode == "visual":
        forms = [
            _VISUAL_FORM_CN.get(str(v).strip(), str(v).strip())
            for v in (card.get("visual_needs") or [])
            if _text(v)
        ]
        forms = [f for f in forms if f][:4]
        if forms:
            lines.append("- 可视化形式偏好：" + "、".join(forms))
    if mode == "solve":
        lines.append(
            "- 以上口径来自内置知识点库：术语、符号、讲法顺序必须与口径一致，"
            "不扩展超纲内容；本块不含例题，须按本题条件独立求解，"
            "不要把卡片中的例题结论套到本题。"
        )
    else:
        lines.append(
            "- 以上口径来自内置知识点库：术语、符号、讲法顺序必须与口径一致，"
            "不扩展超纲内容；本块不含例题（例题与答案不得进入生成物）。"
        )
    warning = band_conflict_warning(card, student_band) if student_band else ""
    if warning:
        lines.append(warning)
    return _clamp("\n".join(lines))


_BAND_LABEL_FALLBACK = {
    "primary_low": "小学低年级(1-2 年级)",
    "primary_high": "小学高年级(3-6 年级)",
    "junior": "初中(7-9 年级)",
    "senior_high": "高中(10-12 年级)",
}

#: 学段档位序（Phase 7/L4 学段联动）：卡学段高于学生档位 = 超纲冲突。
_BAND_RANK = {"primary_low": 0, "primary_high": 1, "junior": 2, "senior_high": 3}

#: 卡上 grade 字段（"八年级下"/"必修第一册"/…）→ 学段档位。
_GRADE_TO_BAND: tuple[tuple[str, str], ...] = (
    ("选择性必修", "senior_high"),
    ("必修", "senior_high"),
    ("高中", "senior_high"),
    ("九年级", "junior"),
    ("八年级", "junior"),
    ("七年级", "junior"),
    ("初中", "junior"),
    ("六年级", "primary_high"),
    ("五年级", "primary_high"),
    ("四年级", "primary_high"),
    ("三年级", "primary_low"),
    ("二年级", "primary_low"),
    ("一年级", "primary_low"),
    ("小学", "primary_high"),
)


def card_band(card: dict[str, Any]) -> str:
    """解析卡上学段档位；无法识别返回空串。"""
    grade = str((card or {}).get("grade") or "")
    for key, band in _GRADE_TO_BAND:
        if key in grade:
            return band
    return ""


def band_conflict_warning(card: dict[str, Any], student_band: str) -> str:
    """卡学段高于学生档位时的超纲警示行（Phase 7/L4）；无冲突返回空串。

    只拦"向上超纲"（卡在学生之上）——学生问低于自己档位的题是正常复习，
    不需要警示。档位无法识别（含"初中"这类中文档位）时不判定、不误报。
    """
    card_rank = _BAND_RANK.get(card_band(card), -1)
    student_rank = _BAND_RANK.get(str(student_band or ""), -1)
    if card_rank < 0 or student_rank < 0 or card_rank <= student_rank:
        return ""
    card_label = _BAND_LABEL_FALLBACK.get(card_band(card), "更高学段")
    student_label = _BAND_LABEL_FALLBACK.get(str(student_band or ""), "当前学段")
    return (
        f"- 学段警示：本知识点卡标注为{card_label}内容，当前学生为{student_label}。"
        "讲解须用学生学段的语言；涉及超纲公式/方法必须先声明「你现在还没学」，"
        "并优先给出课内可用的替代方法。"
    )


def grade_band_from(overrides: dict[str, Any] | None) -> str:
    """从 turn 覆盖参数解析学生学段档位（child_id 优先，再全局档位）。

    与 capabilities/k12_tutor/block.py 的解析顺序一致；取不到返回空串。
    """
    band = str((overrides or {}).get("grade_band") or "").strip()
    if band:
        return band
    child_id = str((overrides or {}).get("child_id") or "")
    if child_id:
        try:
            from deeptutor.services import profiles as _profiles

            band = _profiles.grade_band_for(child_id)
        except Exception:  # noqa: BLE001 — 画像失败不挡讲题
            band = ""
        if band:
            return band
    try:
        from deeptutor.capabilities.k12_tutor.profile import read_grade_band

        return str(read_grade_band() or "")
    except Exception:  # noqa: BLE001
        return ""


def _kgraph_dir():
    """Locate the curated kgraph directory; None when unavailable."""
    import json
    import os
    from pathlib import Path

    candidates = []
    env = os.environ.get("DEEPTUTOR_KGRAPH_DIR", "").strip()
    if env:
        candidates.append(Path(env))
    try:
        from deeptutor.services.knowledge_cards.store import _resolve_knowledge_subdir

        resolved = _resolve_knowledge_subdir("kgraph")
        if resolved is not None:
            candidates.append(resolved)
    except Exception:  # noqa: BLE001
        pass
    try:
        from deeptutor.runtime.home import get_runtime_home

        candidates.append(get_runtime_home() / "knowledge" / "kgraph")
    except Exception:  # noqa: BLE001
        pass
    candidates.append(Path.cwd() / "knowledge" / "kgraph")
    for cand in candidates:
        if (cand / "nodes.json").is_file() and (cand / "edges.json").is_file():
            try:
                json.loads((cand / "nodes.json").read_text(encoding="utf-8"))
                json.loads((cand / "edges.json").read_text(encoding="utf-8"))
                return cand
            except (OSError, ValueError):
                continue
    return None


def prerequisite_lesson_block(
    card_id: str,
    *,
    language: str = "zh",
    max_chars: int = 900,
) -> str:
    """Bounded kgraph prerequisite/reverse-edge summary for lesson micro-lessons.

    Used by pre-generated knowledge micro-lessons and runtime knowledge micro
    lessons. Missing graph/card data fails open (returns an empty string), so
    lesson generation is never blocked by graph hygiene.
    """
    import json

    cid = str(card_id or "").strip()
    if not cid:
        return ""
    root = _kgraph_dir()
    if root is None:
        return ""
    try:
        nodes = json.loads((root / "nodes.json").read_text(encoding="utf-8"))
        edges = json.loads((root / "edges.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return ""
    node_by_id = {
        str(n.get("id")): n for n in nodes if isinstance(n, dict) and n.get("id")
    }
    if cid not in node_by_id:
        return ""
    prereq_ids: list[str] = []
    next_ids: list[str] = []
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        topic = str(edge.get("topicId") or "")
        prereq = str(edge.get("prerequisiteId") or "")
        if topic == cid and prereq and prereq not in prereq_ids:
            prereq_ids.append(prereq)
        if prereq == cid and topic and topic not in next_ids:
            next_ids.append(topic)
    # Fall back to the card's own prerequisites if the graph edge is not built yet.
    try:
        from deeptutor.services.knowledge_cards.store import get_card

        card = get_card(cid) or {}
        for item in card.get("prerequisites") or []:
            pid = str(item or "").strip()
            if pid and pid not in prereq_ids:
                prereq_ids.append(pid)
    except Exception:  # noqa: BLE001
        card = {}

    def card_summary(pid: str) -> tuple[str, str]:
        title = ""
        definition = ""
        try:
            from deeptutor.services.knowledge_cards.store import get_card

            c = get_card(pid) or {}
            title = str(c.get("title") or "").strip()
            definition = str(c.get("definition") or "").strip()
        except Exception:  # noqa: BLE001
            pass
        node = node_by_id.get(pid) or {}
        if not title:
            title = str(node.get("name") or pid).strip()
        return title or pid, definition

    prior_lines: list[str] = []
    for pid in prereq_ids[:4]:
        title, definition = card_summary(pid)
        short_def = definition[:90].rstrip("。；;，, ") + ("…" if len(definition) > 90 else "")
        prior_lines.append(f"- [{pid}] {title}" + (f"：{short_def}" if short_def else ""))
    next_lines: list[str] = []
    for tid in next_ids[:4]:
        node = node_by_id.get(tid) or {}
        title = str(node.get("name") or "").strip()
        if not title:
            title, _ = card_summary(tid)
        next_lines.append(f"- [{tid}] {title}")

    # 内置图/卡两头有缺时，用课程知识图谱（数学/物理）补候选先修/后续；
    # 只补空缺方向，不覆盖已有人审/卡片关系。来源标注 [ref:…] 便于提示词区分。
    taxonomy_used = False
    if not prior_lines or not next_lines:
        try:
            from deeptutor.services.curriculum_taxonomy import (
                taxonomy_prerequisite_for_card,
            )

            tax_prior, tax_next, _ = taxonomy_prerequisite_for_card(card or {})
            if not prior_lines and tax_prior:
                prior_lines = tax_prior
                taxonomy_used = True
            if not next_lines and tax_next:
                next_lines = tax_next
                taxonomy_used = True
        except Exception:  # noqa: BLE001 — 补充参考失败不挡课件生成
            taxonomy_used = False

    zh = str(language or "zh").lower().startswith("zh")
    NL = chr(10)
    chunks: list[str] = []
    if prior_lines:
        if zh:
            chunks.append(
                "【先修知识回顾（kgraph）】" + NL
                + "本课开场先用开场白或第一幕快速回顾以下先修知识，并明确点出它们与本课的连接：" + NL
                + NL.join(prior_lines)
            )
        else:
            chunks.append(
                "[Prerequisite review (kgraph)]" + NL
                + "Open the lesson by briefly reviewing these prior topics and naming how each connects to this one:" + NL
                + NL.join(prior_lines)
            )
    if next_lines:
        if zh:
            chunks.append(
                "【后续知识承接（kgraph）】" + NL
                + "结尾用一句话点明本课是以下后续知识的基础，自然收束：" + NL
                + NL.join(next_lines)
            )
        else:
            chunks.append(
                "[Follow-up connection (kgraph)]" + NL
                + "Close by naming how this lesson prepares these later topics:" + NL
                + NL.join(next_lines)
            )
    if not chunks:
        try:
            from deeptutor.services.curriculum_context import format_lesson_kg_context

            return format_lesson_kg_context(cid, language=language, max_chars=max_chars)
        except Exception:  # noqa: BLE001
            return ""
    try:
        from deeptutor.services.curriculum_context import format_lesson_kg_context

        kg_v2_block = format_lesson_kg_context(cid, language=language)
        if kg_v2_block:
            chunks.append(kg_v2_block)
    except Exception:  # noqa: BLE001 — 图谱 v2 上下文失败不能挡课件
        pass
    if zh:
        chunks.append(
            "- 约束：开场回顾与结尾承接要自然融入对应幕的旁白和画面，不要挤占主体讲解；"
            "先修关系来自知识卡整理（未审核，仅供学习顺序参考），若与知识卡口径冲突以知识卡为准。"
        )
        if taxonomy_used:
            chunks.append(
                "- 补充说明：标注 [ref:…] 的先修/后续来自数学/物理课程知识图谱（未审核），"
                "仅作导入衔接线索；与知识卡口径冲突时以知识卡为准。"
            )
    else:
        chunks.append(
            "- Keep both the opening recap and closing connection inside the corresponding scene narration; "
            "do not let them crowd out the main explanation. Edges come from card prerequisites (unreviewed, "
            "learning-order reference); if they conflict with the card, follow the card."
        )
        if taxonomy_used:
            chunks.append(
                "- Supplemental note: entries tagged [ref:...] come from the curriculum taxonomy "
                "(unreviewed) and are only opening/closing hints; follow the card when they conflict."
            )
    text = (NL + NL).join(chunks)
    if len(text) > max_chars:
        text = text[:max_chars].rsplit(NL, 1)[0]
    return text


def baseline_block(
    *, mode: str = "visual", grade_band: str = "", has_taxonomy: bool = False
) -> str:
    """未命中知识卡时的兜底教学边界块（Phase 6：没卡 ≠ 没边界）。

    生成链路没有对话解题那套常驻学段纪律——未命中卡时此前完全自由发挥，
    超纲公式、野路子技巧、编造结论都会直接进动画/课件，学生照着学歪。
    本块用最低限度的硬纪律兜住方向，不模拟具体讲法（讲法自由留给模型）。
    ``has_taxonomy`` 表示随后附有数学/物理课程图谱范围参考，覆盖声明相应
    说明其“未命中内置卡、仅作补充参考”，避免与补充块自相矛盾。
    """
    band_label = _BAND_LABEL_FALLBACK.get(grade_band, "")
    band_line = (
        f"只使用{band_label}学生应学的公式、定理与方法；"
        if band_label
        else "只使用该学段学生应学的公式、定理与方法；"
    )
    if mode == "visual":
        product = "分镜/画面"
    elif mode == "solve":
        product = "讲解"
    else:
        product = "课件"
    if has_taxonomy:
        coverage = (
            f"- 覆盖声明：本题未命中内置知识卡，下面仅补充了课程知识图谱的范围参考；"
            f"{product}仍按通用讲法制作，且补充参考不得覆盖教材与知识卡口径。"
        )
    else:
        coverage = (
            f"- 覆盖声明：本题不在内置知识点库覆盖内，{product}按通用讲法制作；"
            "若题目明显超出内置库范围（超学段太远、非 K12 数理生化内容），"
            "开头用一句话说明「这道题超出内置知识点范围，以下按一般讲法讲解」。"
        )
    closing = (
        "- 按本题条件独立求解，不把任何旧例题答案当作本题结论；本边界块优先级高于任何风格偏好。"
        if mode == "solve"
        else "- 例题与答案不得进入生成物；本边界块优先级高于任何风格偏好。"
    )
    lines = [
        "【教学边界（本题未命中内置知识点库——以下为强制纪律，防止教歪）】",
        "- 学段纪律：" + band_line
        + "若确需超出该学段的方法，必须先说一句「这个方法你现在还没学，"
        "课本要求的方法是……」，并优先给课内方法。",
        "- 术语与符号必须与国家课程标准教材一致；不把江湖口诀、野路子技巧"
        "当作唯一方法讲授。",
        "- 不确定的定理、数据、结论一律不编造：宁可不讲，不可讲错；"
        "对有把握的内容才展开。",
        coverage,
        closing,
    ]
    return "\n".join(lines)


def teaching_block(
    question_text: str,
    *,
    mode: str = "visual",
    overrides: dict[str, Any] | None = None,
) -> str:
    """生成链路统一入口：命中卡 → 卡口径；未命中 → 兜底边界 + 图谱补充参考。

    四条生成链路（动画/画图通用/画图 manim/视频课件）都应调用本函数，
    而不是直接调 ``visual_card_block``——保证"没卡"也有边界。
    未命中同时落未命中遥测（Phase 7/L3：缺口清单回流扩卡，静默失败）。
    """
    clean_question = _question_only(question_text)
    band = grade_band_from(overrides)
    card = card_for_question(clean_question, grade_band=band)
    if card:
        return visual_card_block(
            clean_question, mode=mode, student_band=band
        )
    try:
        from deeptutor.services.knowledge_cards.telemetry import log_unmatched

        log_unmatched(clean_question, source=mode, band=band)
    except Exception:  # noqa: BLE001 — 遥测失败不挡生成
        pass
    taxonomy = ""
    try:
        from deeptutor.services.curriculum_taxonomy import taxonomy_block

        taxonomy = taxonomy_block(clean_question, mode=mode)
    except Exception:  # noqa: BLE001 — 补充参考失败不挡生成
        taxonomy = ""
    base = baseline_block(mode=mode, grade_band=band, has_taxonomy=bool(taxonomy))
    if taxonomy:
        return base + "\n\n" + taxonomy
    return base


__all__ = [
    "card_for_question",
    "visual_card_block",
    "baseline_block",
    "teaching_block",
    "prerequisite_lesson_block",
    "grade_band_from",
    "align_card_id",
    "card_band",
    "band_conflict_warning",
]
