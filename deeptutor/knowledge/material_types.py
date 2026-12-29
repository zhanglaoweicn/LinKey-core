"""Material type classification for a student knowledge base.

Parents upload a mix: textbooks, handouts, exercise papers, homework and
school notices. Retrieval quality depends on knowing which is which:
a concept question should prefer a textbook, a "第 8 题" question should
prefer the paper, and a parent-meeting notice should never crowd out study
material.

Classification is deliberately heuristic and local: no model call, no
re-parse. It reads file names plus the text already stored in the KB's
docstore and caches the result under ``materials.json``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

MATERIAL_VERSION = 2
MATERIAL_TYPES = ("textbook", "handout", "paper", "homework", "other")
SUBJECTS = ("math", "biology", "physics", "chemistry", "english", "chinese")
MATERIAL_LABELS = {
    "textbook": "教材",
    "handout": "讲义",
    "paper": "试卷",
    "homework": "作业",
    "other": "其他",
}

_OTHER_WORDS = (
    "通知",
    "家长会",
    "致家长",
    "回执",
    "报名",
    "收费",
    "缴费",
    "会议",
    "作息",
    "安全承诺",
    "疫苗接种",
)
_PAPER_WORDS = (
    "试卷",
    "期中",
    "期末",
    "月考",
    "模拟考",
    "真题",
    "检测卷",
    "答题卡",
    "选择题",
    "参考答案",
    "考试",
)
_HOMEWORK_WORDS = ("作业", "课后练习", "同步练习", "练习题", "练习册", "每日一练")
_HANDOUT_WORDS = ("讲义", "导学案", "学案", "知识点", "复习提纲", "笔记", "专题")
_TEXTBOOK_WORDS = ("教材", "课本", "教科书", "七年级", "八年级", "九年级", "必修", "选择性必修")

_SUBJECT_WORDS: dict[str, tuple[str, ...]] = {
    "math": ("方程", "函数", "几何", "一元二次", "求根", "判别式", "韦达", "三角形", "分数", "代数", "坐标"),
    "biology": ("光合", "呼吸作用", "细胞", "生态", "植物", "动物", "生物", "蒸腾", "食物链", "组织"),
    "physics": ("物理", "电路", "欧姆", "速度", "密度", "压强", "浮力", "杠杆", "电功率", "运动"),
    "chemistry": ("化学", "元素", "分子", "原子", "溶液", "化合价", "化学式", "酸碱盐"),
    "english": ("英语", "语法", "时态", "单词", "句子", "动词", "名词", "形容词", "否定句"),
    "chinese": ("语文", "古诗", "文言文", "作文", "阅读", "修辞", "拼音", "汉字"),
}

_QUESTION_MARK = re.compile(r"(?:^|\n)\s*\d{1,3}\s*[.、．]\s*\S")
_ANSWER_MARK = re.compile(r"答案\s*[:：]|解析\s*[:：]|参考答案")
_CHAPTER_MARK = re.compile(r"第\s*[零〇一二两三四五六七八九十百\d]+\s*[章节]")


def _score_words(text: str, words: Iterable[str], weight: int) -> int:
    return sum(weight for word in words if word in text)


def classify_subject(name: str, text: str = "") -> str:
    """Best-effort subject from file name and body; empty when unclear."""
    name_text = name or ""
    body = (text or "")[:20000]
    scores = {
        subject: _score_words(name_text, words, 3) + _score_words(body, words, 1)
        for subject, words in _SUBJECT_WORDS.items()
    }
    best = max(scores, key=lambda key: scores[key])
    return best if scores[best] > 0 else ""


def classify_query_subject(query: str) -> str:
    """Subject named by the student's question; empty when it says nothing."""
    text = query or ""
    scores = {
        subject: _score_words(text, words, 1)
        for subject, words in _SUBJECT_WORDS.items()
    }
    best = max(scores, key=lambda key: scores[key])
    return best if scores[best] > 0 else ""


def classify_material(name: str, text: str = "") -> dict[str, str]:
    """Return ``{"type", "reason"}`` for one raw file.

    Name hits weigh more than body hits because filenames are usually the
    clearest signal a parent gives us ("期中生物试卷.docx").
    """
    name_text = name or ""
    body = (text or "")[:20000]
    scores = {
        "textbook": _score_words(name_text, _TEXTBOOK_WORDS, 3)
        + _score_words(body, _TEXTBOOK_WORDS, 1),
        "handout": _score_words(name_text, _HANDOUT_WORDS, 3)
        + _score_words(body, _HANDOUT_WORDS, 1),
        "paper": _score_words(name_text, _PAPER_WORDS, 3)
        + _score_words(body, _PAPER_WORDS, 1),
        "homework": _score_words(name_text, _HOMEWORK_WORDS, 3)
        + _score_words(body, _HOMEWORK_WORDS, 1),
        "other": _score_words(name_text, _OTHER_WORDS, 4)
        + _score_words(body, _OTHER_WORDS, 1),
    }
    if _QUESTION_MARK.search(body):
        scores["paper"] += 2
        scores["homework"] += 1
    if _ANSWER_MARK.search(body):
        scores["paper"] += 2
        scores["homework"] += 1
    if _CHAPTER_MARK.search(body) and len(body) >= 400:
        scores["textbook"] += 1
    # A long prose document with no question/answer markers behaves like a
    # handout even when its name is just "IMG_2034" after a scan.
    if len(body) >= 600 and not _QUESTION_MARK.search(body) and not _ANSWER_MARK.search(body):
        scores["handout"] += 1

    # A grade label alone should not win a tie against an explicit document type.
    if not any(word in name_text for word in ("教材", "教科书", "课本")):
        for key, word in (("handout", "讲义"), ("paper", "试卷"), ("homework", "作业")):
            if word in name_text and scores[key] == scores["textbook"]:
                scores[key] += 1
    kind = max(scores, key=lambda key: scores[key])
    if scores[kind] <= 0:
        kind = "other"
    return {
        "type": kind,
        "subject": classify_subject(name_text, body),
        "reason": f"keyword score {scores[kind]}",
        "version": MATERIAL_VERSION,
    }


def classify_query_intent(query: str) -> str:
    """``problem`` for exercise questions, ``logistics`` for notices, else ``concept``."""
    text = query or ""
    if re.search(r"作业|课后练习|练习题|练习册|今天要做|要交", text):
        return "assignment"
    if re.search(r"第\s*\d+\s*题|这题|这道题|做题|解答|怎么解|答案|选什么|选项", text):
        return "problem"
    if re.search(r"通知|家长会|报名|缴费|收费|会议|作息|放假|开学|几点", text):
        return "logistics"
    return "concept"


def material_types_path(kb_dir: Path) -> Path:
    return kb_dir / "materials.json"


def load_material_types(kb_dir: Path) -> dict[str, Any]:
    path = material_types_path(kb_dir)
    if not path.is_file():
        return {"version": 1, "files": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version": 1, "files": {}}
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        return {"version": 1, "files": {}}
    return data


def save_material_types(kb_dir: Path, data: dict[str, Any]) -> None:
    path = material_types_path(kb_dir)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _docstore_texts(kb_dir: Path) -> dict[str, str]:
    """Group indexed chunk text by source file name (best effort)."""
    grouped: dict[str, list[str]] = {}
    for docstore in sorted(kb_dir.glob("version-*/docstore.json")):
        try:
            data = json.loads(docstore.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        nodes = ((data or {}).get("docstore") or {}).get("data")
        if not isinstance(nodes, dict):
            # LlamaIndex writes flat "docstore/data" keys.
            nodes = (data or {}).get("docstore/data") or {}
        for node in nodes.values():
            payload = node.get("__data__") if isinstance(node, dict) else None
            if not isinstance(payload, dict):
                continue
            meta = payload.get("metadata") or {}
            name = str(meta.get("file_name") or meta.get("file_path") or "")
            text = str(payload.get("text") or "")
            if name and text:
                grouped.setdefault(name, []).append(text)
    return {name: "\n".join(parts) for name, parts in grouped.items()}


def ensure_material_types(kb_dir: Path, raw_dir: Path | None = None) -> dict[str, Any]:
    """Classify every raw file, caching by relative path.

    Uses already-indexed text when available and falls back to file names,
    so a query never triggers a new parse.
    """
    data = load_material_types(kb_dir)
    known = data.get("files") or {}
    raw_dir = raw_dir or (kb_dir / "raw")
    entries: list[tuple[str, Path]] = []
    if raw_dir.is_dir():
        for entry in sorted(raw_dir.rglob("*"), key=lambda p: str(p).lower()):
            if entry.is_file():
                entries.append((entry.relative_to(raw_dir).as_posix(), entry))
    def stamp(entry):
        stat = entry.stat()
        return f"{stat.st_size}-{stat.st_mtime_ns}-{stat.st_ctime_ns}"

    def is_current(item: Any, entry: Path) -> bool:
        return (
            isinstance(item, dict)
            and item.get("type") in MATERIAL_TYPES
            and item.get("version") == MATERIAL_VERSION
            and item.get("source_stamp") == stamp(entry)
        )

    pending = [rel for rel, entry in entries if not is_current(known.get(rel), entry)]
    texts = _docstore_texts(kb_dir) if pending else {}
    files: dict[str, Any] = {}
    for rel, entry in entries:
        cached = known.get(rel)
        if is_current(cached, entry):
            files[rel] = cached
            continue
        body = texts.get(rel) or texts.get(entry.name) or ""
        result = classify_material(rel, body)
        from deeptutor.services.material_links import describe
        info = describe(rel, body, kind=result["type"], subject=result.get("subject"))
        files[rel] = {**result, "title": entry.stem, "source_stamp": stamp(entry),
                      **{k: info[k] for k in ("grade", "grade_band", "semester", "edition", "subject")}}
    if files != known:
        data["files"] = files
        data["version"] = MATERIAL_VERSION
        save_material_types(kb_dir, data)
    return data


def move_materials(kb_dir: Path, source_rel: str, dest_rel: str) -> None:
    """Keep classification keys aligned with a raw file/folder move."""
    data = load_material_types(kb_dir)
    files = data.get("files") or {}
    if not isinstance(files, dict) or not files:
        return
    changed = False
    if source_rel in files:
        files[dest_rel] = files.pop(source_rel)
        changed = True
    prefix = f"{source_rel}/"
    for key in [item for item in files if item.startswith(prefix)]:
        files[f"{dest_rel}/{key[len(prefix):]}"] = files.pop(key)
        changed = True
    if changed:
        data["version"] = 1
        save_material_types(kb_dir, data)


def remove_materials(kb_dir: Path, rel_path: str) -> None:
    """Drop classification rows for a deleted raw file or folder."""
    data = load_material_types(kb_dir)
    files = data.get("files") or {}
    if not isinstance(files, dict) or not files:
        return
    changed = False
    if rel_path in files:
        files.pop(rel_path, None)
        changed = True
    prefix = f"{rel_path}/"
    for key in [item for item in files if item.startswith(prefix)]:
        files.pop(key, None)
        changed = True
    if changed:
        data["version"] = 1
        save_material_types(kb_dir, data)


def subject_of(kb_dir: Path, source_name: str) -> str:
    """Look up a source's subject by exact path or by basename."""
    files = load_material_types(kb_dir).get("files") or {}
    if source_name in files:
        return str(files[source_name].get("subject") or "")
    base = source_name.replace("\\", "/").rsplit("/", 1)[-1]
    for rel, item in files.items():
        if rel.rsplit("/", 1)[-1] == base:
            return str(item.get("subject") or "")
    return ""


def type_of(kb_dir: Path, source_name: str) -> str:
    """Look up a source's type by exact path or by basename."""
    files = load_material_types(kb_dir).get("files") or {}
    if source_name in files:
        return str(files[source_name].get("type") or "")
    base = source_name.replace("\\", "/").rsplit("/", 1)[-1]
    for rel, item in files.items():
        if rel.rsplit("/", 1)[-1] == base:
            return str(item.get("type") or "")
    return ""


_PREFERENCE = {
    "concept": ("textbook", "handout", "homework", "paper"),
    "assignment": ("homework", "paper", "handout", "textbook"),
    "problem": ("paper", "homework", "handout", "textbook"),
    "logistics": ("other",),
}


def rank_sources(
    sources: list[dict[str, Any]],
    kb_dir: Path,
    query: str,
) -> list[dict[str, Any]]:
    """Filter noise and put the material type the question needs first.

    Notice-like documents are dropped from study questions. Within the
    remaining sources the original retrieval order is preserved inside each
    type tier, so this only corrects the obvious mismatch.
    """
    intent = classify_query_intent(query)
    preferred = _PREFERENCE.get(intent, _PREFERENCE["concept"])
    query_subject = classify_query_subject(query)
    typed: list[tuple[int, int, dict[str, Any]]] = []
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            continue
        name = str(source.get("source") or source.get("title") or "")
        kind = type_of(kb_dir, name)
        if intent != "logistics" and kind == "other":
            continue
        if query_subject:
            subject = subject_of(kb_dir, name)
            if subject and subject != query_subject:
                continue
        try:
            tier = preferred.index(kind)
        except ValueError:
            tier = len(preferred)
        typed.append((tier, index, source))
    typed.sort(key=lambda row: (row[0], row[1]))
    ordered = [source for _, _, source in typed]
    if intent == "assignment":
        homework = []
        for source in ordered:
            name = str(source.get("source") or source.get("title") or "")
            if type_of(kb_dir, name) == "homework":
                homework.append(source)
        if homework:
            return homework
    if intent == "logistics":
        notices = []
        for source in ordered:
            name = str(source.get("source") or source.get("title") or "")
            if type_of(kb_dir, name) == "other":
                notices.append(source)
        if notices:
            return notices
    return ordered
