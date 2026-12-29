"""Subject × grade-band solve playbooks.

Deterministic, always-injected strategy fragments for the K12 ``deep_solve``
chain.  Unlike LinKey's on-demand SKILL.md packages (``read_skill``), these
are selected by code from ``TeachingPolicy`` (explicit subject/grade_band →
question/card inference) and appended to the system prompt unconditionally —
the default K12 solve path disables every tool, so a model-initiated skill read
can never happen there.

Each subject file lives at ``prompts/<lang>/subjects/<subject>.md`` and holds
one ``## <grade_band>`` section per band.  Only the active band's section is
loaded so the prompt stays compact.  Missing files/sections fail open (empty
string) and must never block solving.
"""

from __future__ import annotations

from importlib import resources
import re

from deeptutor.services.teaching_policy import (
    TeachingPolicy,
    band_label,
    band_register_guidance,
    edition_guidance,
    normalize_subject,
)

PLAYBOOK_SUBJECTS: tuple[str, ...] = (
    "math",
    "physics",
    "chemistry",
    "biology",
    "geography",
    "chinese",
    "english",
    "history",
    "politics",
)
PLAYBOOK_BANDS: tuple[str, ...] = (
    "primary_low",
    "primary_high",
    "junior",
    "senior_high",
)

_SUBJECT_LABELS_EN = {
    "math": "Mathematics",
    "physics": "Physics",
    "chemistry": "Chemistry",
    "biology": "Biology",
    "geography": "Geography",
    "chinese": "Chinese Language",
    "english": "English",
    "history": "History",
    "politics": "Civics",
}

_SECTION_RE = re.compile(r"^##\s+(primary_low|primary_high|junior|senior_high)\s*$")


def _language(language: str) -> str:
    return "zh" if str(language or "").strip().lower().startswith("zh") else "en"


def _read_playbook_file(subject: str, language: str) -> str:
    for lang in (language, "zh") if language == "en" else (language,):
        try:
            path = (
                resources.files(__package__)
                .joinpath("prompts", lang, "subjects", f"{subject}.md")
            )
            return path.read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001 — missing resource fails open
            continue
    return ""


def _extract_section(text: str, grade_band: str) -> str:
    band = str(grade_band or "").strip().lower()
    if band not in PLAYBOOK_BANDS:
        return ""
    active = ""
    lines: list[str] = []
    for raw in str(text or "").splitlines():
        heading = _SECTION_RE.match(raw.strip())
        if heading:
            if active == band:
                break
            active = heading.group(1)
            lines = []
            continue
        if active == band:
            lines.append(raw)
    body = "\n".join(lines).strip()
    return body


def load_subject_playbook(
    subject: str, grade_band: str, language: str = "zh"
) -> str:
    """Return the active grade-band section for ``subject`` or ``""``."""
    subj = normalize_subject(subject)
    if subj not in PLAYBOOK_SUBJECTS:
        return ""
    lang = _language(language)
    text = _read_playbook_file(subj, lang)
    if not text:
        return ""
    return _extract_section(text, grade_band)


def diagnose_attempt(question: str, policy: TeachingPolicy, *, language: str = "zh") -> str:
    """Emit private teaching guidance only when the learner signals an attempt."""
    text = str(question or "")[:6000]
    zh = _language(language) == "zh"
    if not re.search(r"我(?:的答案|算得|算出|觉得|写成|做的|认为|选了|的解法)|哪里错|错在哪|帮我检查|my answer|i got|check my work", text, re.I):
        return ""
    if not zh:
        return "Verify the student's attempt first. Preserve correct steps. Explain the first supported discrepancy and ask for one independent check. Do not guess why it happened."
    guide = "先核对学生作答。保留正确步骤，只定位有证据的第一处偏差；若只给结果，不推断错误原因，先示范一步可自行完成的检查。"
    if policy.subject == "math":
        # Require one original equation and a separate, explicit proposed answer.
        parts = re.split(r"我(?:的答案|算得|算出|写成|认为)", text)
        if len(parts) == 2 and parts[0].count("=") == 1:
            answer = re.fullmatch(r"\s*(?:是|为|[:：])?\s*([a-zA-Z]\s*=\s*-?\d+(?:\.\d+)?)\s*[，。,.？?！!]*(?:对吗|哪里错了|错在哪)?[？?。]*\s*",parts[1])
            if answer:
                from deeptutor.agents.video_lesson.content_check import verify_equation_answer
                ok = verify_equation_answer(parts[0], answer[1])
                if ok is True:
                    guide += " 代入核对一致，肯定这个结果，再请学生说明理由，不虚构错误。"
                elif ok is False:
                    guide += " 代入核对不一致，展示原等式左右两边的值，让学生回查最后一个仍成立的等式。"
        elif re.search("分数|分母|分子", text):
            guide += " 用相同大小的整体检查每一份的大小，再核对分母和分子。"
    elif policy.subject in ("physics","chemistry"):
        guide += " 先查已知量、单位和适用条件，再核对数量关系，不把单位错误和概念错误混为一谈。"
    elif policy.subject in ("chinese","english","history","politics"):
        guide += " 引用题面中支持或限制该判断的短语，区分原文证据和个人推断。"
    else:
        guide += " 对照原图或材料逐项核对观察依据，不用猜测补齐数据。"
    if policy.grade_band.startswith("primary"):
        guide += " 只用短句，一次问一个问题，先让孩子指出图上或题中的依据。"
    return guide


def render_solve_playbook(policy: TeachingPolicy, *, language: str = "zh") -> str:
    """Compose the compact subject × grade-band block for ``deep_solve``."""
    subject = normalize_subject(policy.subject)
    if subject not in PLAYBOOK_SUBJECTS:
        return ""
    body = load_subject_playbook(subject, policy.grade_band, language)
    if subject == "history" and language.startswith("zh"):
        body = (body or "") + "\n若题目涉及因果，先引用原文区分时间先后与因果证据，再检查其他解释。只有先后顺序时，应说明证据不足，不能断定存在或不存在因果。"
    if not body:
        return ""
    zh = _language(language) == "zh"
    register = band_register_guidance(policy.grade_band, language=language)
    edition = edition_guidance(policy, language=language)
    if zh:
        lines = [
            "【学科与学段解题策略（系统自动判定，须遵守）】",
            f"- 学科：{policy.subject_label}；题型：{policy.question_type_label}；"
            f"学段：{band_label(policy.grade_band, language=language)}",
        ]
        if register:
            lines.append(register)
        lines.append("审题时区分已知、目标和缺失条件。图文数值冲突且无法判定时，列出冲突的两个读数，只追问影响求解的一项。缺材料不编造，条件已足就直接讲。")
        level = {
            "primary_low": "先摆实物或画圈，再用一句话说明数量变化。不用字母方程。",
            "primary_high": "先用份数、线段图或算术说明关系，避免直接套用初中方程组、负数或函数。",
            "junior": "用课内定义、方程或几何性质说明依据，不用导数、极限或向量捷径。",
            "senior_high": "说明定理适用范围，分类后复核边界、增根与漏解，不借用大学结论。",
        }.get(policy.grade_band)
        if level and subject in {"math", "physics", "chemistry"}:
            lines.append(level)
        lines.append("完整讲解时，若有图，每步先点明对应的标记或对象，再说明变化，沿用原图字母与单位。计算末尾用不同于原推导的逆运算、估算或代入核查关键值；阅读题回到具体原句。提示模式不透露结论。")
        lines.append(body)
        lines.append("若附原题图，先核对转写的正负号、指数、对数底数及分母；以清晰原图为准。无法辨认时先请学生确认，不猜数值。")
        if policy.unit_guidance:
            lines.append(policy.unit_guidance)
        lines.append("- 先用题目中的一个条件说明第一步为什么成立；给出完整解答后，用代回、原文依据或反例检查结论。若条件不足，指出缺什么，不编造数据。")
        lines.append("- 选择题先独立算出结论再匹配选项，复核最后字母与推导一致。比较幂时统一指数并核对底数顺序，遇递减函数反向比较；化学计数检查每分子粒子数与物质的量。冲突时重算，无法确认就标记待复核。")
        if edition:
            lines.append("- " + edition)
        lines.append("- 若本题与上述学科/学段明显不符，以题面为准，不套用本策略。")
        return "\n".join(lines)
    subject_label = _SUBJECT_LABELS_EN.get(subject, subject)
    lines = [
        "[Subject & grade-band solving strategy (auto-determined; follow it)]",
        f"- Subject: {subject_label}; question type: {policy.question_type}; "
        f"grade band: {band_label(policy.grade_band, language=language)}",
    ]
    if register:
        lines.append(register)
    lines.append(body)
    if edition:
        lines.append("- " + edition)
    lines.append(
        "- If the question clearly does not match this subject/grade band, "
        "follow the question instead of this strategy."
    )
    return "\n".join(lines)


__all__ = [
    "PLAYBOOK_BANDS",
    "PLAYBOOK_SUBJECTS",
    "load_subject_playbook",
    "render_solve_playbook",
]
