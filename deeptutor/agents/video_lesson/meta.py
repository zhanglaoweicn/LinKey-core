"""Video lesson metadata: subject classification + a small sidecar file.

The courseware library only scanned ``lesson.html`` for its title, so every
lesson looked alike and had no subject. This module adds a lightweight
sidecar (``artifacts/meta.json``) with the title, source question, subject and
duration, and a keyword classifier that also works for lessons generated
before the sidecar existed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# 顺序即优先级：化学/物理/生物的专有词更具体，先于数学的通用词。
_SUBJECT_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "chemistry",
        (
            "化学", "乙酸乙酯", "氢氧化", "离子", "氧化", "还原", "化合物", "元素",
            "分子", "原子", "价层", "NaOH", "HCN", "氚", "制备", "溶液", "反应",
            "摩尔", "有机物", "燃烧", "物质的量", "盐酸", "硫酸", "稀释", "浓度", "酸碱", "滴定",
        ),
    ),
    (
        "physics",
        (
            "物理", "受力", "电场", "磁场", "磁通量", "磁感线", "线圈", "磁感应强度",
            "电流", "电阻", "电压", "加速度", "速度",
            "浮力", "压强", "光学", "折射", "反射", "自感", "电路", "牛顿", "能量",
            "机械波", "电磁", "动量", "功和能", "安培力", "洛伦兹", "欧姆", "楞次",
            "杠杆", "力臂", "支点", "滑轮", "力矩", "匀速", "变速运动", "交变电流", "变压器", "光电效应", "波长", "透镜",
        ),
    ),
    (
        "biology",
        (
            "生物", "细胞", "遗传", "光合", "呼吸作用", "生态", "蛋白质", "DNA", "基因", "酶",
            "神经", "突触", "反射", "递质", "动作电位", "静息电位", "膜电位", "内环境",
            "激素", "免疫", "反射弧", "兴奋", "传导", "体液", "血糖", "体温调节",
            "植物细胞", "动物细胞", "细胞壁", "细胞膜", "细胞液", "原生质", "液泡",
            "叶绿体", "线粒体", "核糖体", "高尔基体", "内质网", "细胞核", "细胞器",
            "质壁分离", "吸水", "失水", "选择透过性", "糖类", "脂质", "核酸", "有丝分裂",
            "萌发", "发芽", "传粉", "蒸腾", "减数分裂", "染色体", "生态系统", "群落", "种群",
        ),
    ),
    (
        "geography",
        ("地理", "降水量", "气温曲线", "降水", "等高线", "经纬网", "半球", "经纬", "气候", "洋流", "季风", "地球", "区域", "地形", "人口"),
    ),
    ("history", ("史料", "史实", "历史事件", "历史故事", "历史小故事", "公元前", "朝代", "年表")),
    ("politics", ("道德与法治", "法定义务", "公民权利", "公共秩序", "宪法", "志愿服务", "社会责任")),
    ("chinese", ("论证", "论据", "词语", "词义", "读句子", "语文", "文言", "古诗", "阅读", "作文", "修辞", "诗歌", "散文")),
    ("english", ("英语", "定语从句", "宾语从句", "先行词", "一般过去时", "现在完成时", "grammar", "sentence", "tense", "单词", "听力", "完形")),
    (
        "math",
        (
            "数学", "几何", "四边形", "三角形", "向量", "勾股", "方程", "函数",
            "数列", "导数", "概率", "直线", "椭圆", "抛物线", "单项式", "多项式",
            "坐标", "面积", "体积", "倾斜角", "集合", "不等式", "圆锥曲线",
            "凑十", "退位减法", "进位加法", "分母", "约分", "通分", "计算", "绝对值", "化简", "求值", "根式", "√", "幂",
        ),
    ),
)


def infer_subject(text: str) -> str:
    """Best-effort subject id (``math`` / ``physics`` / …); empty when unknown."""
    raw = str(text or "").lower()
    if not raw.strip():
        return ""
    if "气孔" in raw and any(k in raw for k in ("导度", "光合", "植物", "蒸腾")):
        return "biology"
    # Contextual disambiguation before generic words like 体积 / 阅读 / 分子.
    if re.search(r"(?:选词填空|填入正确|选择正确|用所给词|句型转换|改为否定句)", raw) and len(re.findall(r"[a-z]{2,}", raw)) >= 2:
        return "english"
    if re.search("种子|豆种|绿豆|黄豆", raw) and re.search("湿度|水分|湿纸|干燥|温度", raw) and re.search("探究|对照|实验|条件", raw):
        return "biology"
    if re.search("分母|通分|约分", raw) and "分子" in raw and not re.search("分子式|化学", raw):
        return "math"
    if re.search("排队|插队|轮流|公共场所", raw) and re.search("公平|礼貌|文明|守规则", raw) and not re.search("概率|几种|排列|多少种", raw):
        return "politics"
    best = ""
    best_score = 0
    for subject, terms in _SUBJECT_RULES:
        score = sum(1 for term in terms if term.lower() in raw)
        if score > best_score:
            best = subject
            best_score = score
    # Require source, event chronology and a causal question together.
    if (not best and re.search("史料|材料|史实", raw) and re.search("事件|变革|改革", raw)
            and re.search("早于|晚于|先后|在前|之后|此前", raw)
            and re.search("因果|导致|引发|造成|原因", raw)
            and not re.search("概率|随机|对照实验|统计学|独立事件", raw)):
        return "history"
    if not best:
        # Restrict short-question fallbacks to domain phrases, after established rules.
        for subject, pattern in (
            ("math", r"有理数|无理数|周长|长方形|正方形|钟面|分针|时针|算一算|\d\s*[÷×]\s*\d"),
            ("chinese", r"看图写话|借景抒情|抒情手法|说明文|列数字|寄托.{0,8}情感|诗人|诗句"),
            ("physics", r"声波|声音.{0,10}(传播|真空)|真空.{0,10}声音"),
            ("biology", r"孟德尔|等位基因|分离定律|配子"),
            ("chemistry", r"生锈|锈蚀|分子质量|化合价"),
            ("geography", r"地势|海拔|太阳.{0,12}(天空|方位|高度角)"),
            ("history", r"秦始皇|统一六国|商鞅变法|工业革命|辛亥革命|五四运动"),
            ("politics", r"价值规律|隐私权|保护.{0,8}个人信息|公民权利"),
        ):
            if re.search(pattern, raw):
                return subject
    return best


def write_meta(
    path: Path,
    *,
    title: str,
    question: str,
    subject: str,
    duration_s: int,
    language: str,
    model_limits: list[str] | None = None,
    summary: str = "",
    chapters: list[dict[str, Any]] | None = None,
    checkpoints: list[dict[str, Any]] | None = None,
    card_id: str = "",
    card_version: str = "",
    lesson_mode: str = "",
    citations: list[dict[str, Any]] | None = None,
    kb_fingerprint: str = "",
    textbook_edition: str = "",
    question_type: str = "",
    teaching_strategy: str = "",
    image_mode: str = "",
    content_type: str = "",
    level: str = "",
    purposes: list[str] | None = None,
    kp_ids: list[str] | None = None,
    primary_kp: str = "",
    variant_of: str = "",
    lesson_version: int | None = None,
    plan_version: str = "",
    scene_count: int | None = None,
    figure_hash: str = "",
    textbook_refs: list[dict[str, Any]] | None = None,
    textbook_grounding: dict[str, Any] | None = None,
    narration_status: dict[str, Any] | None = None,
) -> None:
    """Persist the courseware sidecar; a failure must never fail the lesson."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        question_text = str(question or "").strip()[:3000]
        payload: dict[str, Any] = {
            "title": str(title or "").strip()[:160],
            "question": question_text,
            "subject": str(subject or "").strip(),
            "duration_s": int(duration_s or 0),
            "language": str(language or "").strip(),
        }
        if narration_status:
            payload["narration"] = narration_status
        # 题目题库指纹（2026-12-16）：题目课件可凭规范化题干 + 配图 hash
        # 在云端题库被同题精确匹配；数字归一化签名只用于候选，不参与直接复用。
        try:
            from deeptutor.services.question_text import (
                canonical_question_hash,
                question_template_key,
            )

            question_hash = canonical_question_hash(question_text) if question_text else ""
            template_key = question_template_key(question_text) if question_text else ""
            if question_hash:
                payload["question_hash"] = question_hash
            if template_key:
                payload["template_key"] = template_key[:400]
        except Exception:  # noqa: BLE001 — metadata never blocks a lesson
            pass
        if str(figure_hash or "").strip():
            payload["figure_hash"] = str(figure_hash).strip()[:64]
        if str(summary or "").strip():
            payload["summary"] = str(summary).strip()[:600]
        limits = [str(item).strip() for item in (model_limits or []) if str(item).strip()]
        if limits:
            payload["model_limits"] = limits[:3]
        if isinstance(chapters, list):
            clean_chapters: list[dict[str, Any]] = []
            for index, item in enumerate(chapters[:16], 1):
                if not isinstance(item, dict):
                    continue
                title = str(item.get("title") or item.get("heading") or "").strip()
                try:
                    start_s = max(0, int(float(item.get("start_s") or item.get("start_ms", 0) / 1000)))
                except (TypeError, ValueError):
                    start_s = 0
                try:
                    frame = max(0, int(float(item.get("frame") or start_s * 30)))
                except (TypeError, ValueError):
                    frame = start_s * 30
                clean_chapters.append({
                    "index": int(item.get("index") or index),
                    "title": (title or f"第 {index} 幕")[:32],
                    "start_s": start_s,
                    "frame": frame,
                })
            if clean_chapters:
                payload["chapters"] = clean_chapters
        if isinstance(checkpoints, list):
            clean_checkpoints: list[dict[str, Any]] = []
            for item in checkpoints[:8]:
                if not isinstance(item, dict):
                    continue
                question = str(item.get("question") or "").strip()[:160]
                options = [
                    str(opt).strip()[:80]
                    for opt in (item.get("options") or [])
                    if str(opt).strip()
                ][:4]
                try:
                    answer = int(item.get("answer"))
                except (TypeError, ValueError):
                    answer = -1
                if not question or len(options) < 2 or not (0 <= answer < len(options)):
                    continue
                row: dict[str, Any] = {
                    "scene_index": int(item.get("scene_index") or 0),
                    "scene": int(item.get("scene") or int(item.get("scene_index") or 0) + 1),
                    "frame": int(item.get("frame") or 0),
                    "start_s": int(item.get("start_s") or 0),
                    "title": str(item.get("title") or "").strip()[:32],
                    "question": question,
                    "options": options,
                    "answer": answer,
                }
                for key in ("hint", "explain"):
                    value = str(item.get(key) or "").strip()
                    if value:
                        row[key] = value[:300]
                feedback_raw = item.get("option_feedback")
                if isinstance(feedback_raw, list):
                    feedback = [
                        str(value or "").strip()[:160]
                        for value in feedback_raw[: len(options)]
                    ]
                    if any(feedback):
                        row["option_feedback"] = feedback
                clean_checkpoints.append(row)
            if clean_checkpoints:
                payload["checkpoints"] = clean_checkpoints
        for key, val in (
            ("card_id", card_id),
            ("card_version", card_version),
            ("lesson_mode", lesson_mode),
            ("kb_fingerprint", kb_fingerprint),
            ("textbook_edition", textbook_edition),
            ("question_type", question_type),
            ("teaching_strategy", teaching_strategy),
            ("image_mode", image_mode),
            ("content_type", content_type),
            ("level", level),
            ("primary_kp", primary_kp),
            ("variant_of", variant_of),
            ("plan_version", plan_version),
        ):
            text_val = str(val or "").strip()
            if text_val:
                payload[key] = text_val[:200]
        clean_purposes = [
            str(item).strip()[:40]
            for item in (purposes or [])
            if str(item).strip()
        ][:6]
        if clean_purposes:
            payload["purposes"] = clean_purposes
        clean_kp_ids = [
            str(item).strip()[:80]
            for item in (kp_ids or [])
            if str(item).strip()
        ][:8]
        if clean_kp_ids:
            payload["kp_ids"] = clean_kp_ids
        try:
            version = int(lesson_version) if lesson_version is not None else 0
        except (TypeError, ValueError):
            version = 0
        if version > 0:
            payload["lesson_version"] = version
        try:
            count = int(scene_count) if scene_count is not None else 0
        except (TypeError, ValueError):
            count = 0
        if count > 0:
            payload["scene_count"] = count
        if isinstance(citations, list):
            clean_citations: list[dict[str, str]] = []
            for item in citations[:8]:
                if not isinstance(item, dict):
                    continue
                clean_citations.append({
                    "source_id": str(item.get("source_id") or "")[:16],
                    "kb_name": str(item.get("kb_name") or "")[:120],
                    "title": str(item.get("title") or "")[:160],
                    "locator": str(item.get("locator") or "")[:200],
                    "snippet": str(item.get("snippet") or "")[:300],
                    **{key: str(item[key])[:512] for key in
                       ("document_key", "source_digest", "chunk_id") if item.get(key)},
                })
            if clean_citations:
                payload["citations"] = clean_citations
        if isinstance(textbook_refs, list):
            clean_refs: list[dict[str, Any]] = []
            for item in textbook_refs[:2]:
                if not isinstance(item, dict):
                    continue
                quote = str(item.get("quote") or item.get("excerpt") or "").strip()
                row = {
                    k: v for k, v in {
                        "book_id": str(item.get("book_id") or "")[:64],
                        "book_title": str(item.get("book_title") or "")[:200],
                        "chapter_title": str(item.get("chapter_title") or "")[:200],
                        "section_id": str(item.get("section_id") or "")[:128],
                        "section_title": str(item.get("section_title") or "")[:200],
                        "pages": item.get("pages") if isinstance(item.get("pages"), list) else [],
                        "quote": quote[:600],
                    }.items() if v not in ("", None, [])
                }
                if row.get("section_id") or row.get("book_id"):
                    clean_refs.append(row)
            if clean_refs:
                payload["textbook_refs"] = clean_refs
        if isinstance(textbook_grounding, dict) and textbook_grounding:
            payload["textbook_grounding"] = textbook_grounding
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


__all__ = ["infer_subject", "write_meta"]
