"""Local learner material links. A document is never evidence of mastery."""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from deeptutor.knowledge import material_types
from deeptutor.services import profiles, student_kb
from deeptutor.services.question_text import canonical_question_hash, extract_question_text
from deeptutor.services.teaching_policy import (
    EDITION_LABELS, SUBJECT_LABELS, detect_edition, normalize_edition, normalize_subject,
)

_GRADES = "一二三四五六七八九"
_SUBJECTS = {v: k for k, v in SUBJECT_LABELS.items() if k not in {"general", "other"}}
_BANDS = {"primary_low": "小学低段", "primary_high": "小学高段", "junior": "初中", "senior_high": "高中"}


def describe(name, text="", *, kind="", subject="", band=""):
    sample = name + "\n" + text[:600]
    grade = re.search(r"([一二三四五六七八九1-9])年级|([初高])([一二三123])", sample)
    number = 0
    if grade:
        value = grade[1] or grade[3]
        number = int(value) if value.isdigit() else _GRADES.index(value) + 1
        number += {"初": 6, "高": 9}.get(grade[2], 0)
        band = ("primary_low" if number <= 3 else "primary_high" if number <= 6
                else "junior" if number <= 9 else "senior_high")
    elif not band:
        band = next((v for k, v in (("初中", "junior"), ("高中", "senior_high")) if k in name), "")
    explicit = next((v for k, v in _SUBJECTS.items() if k in name), "")
    subj = explicit or subject or material_types.classify_subject(name, text)
    edition = detect_edition(name, text[:250])
    term = re.search(r"上册|下册|上学期|下学期|第一学期|第二学期", sample)
    return dict(name=name, kind=kind or material_types.classify_material(name, text)["type"],
                subject=subj, subject_label=SUBJECT_LABELS.get(subj, ""), grade=number,
                grade_band=band, band_label=_BANDS.get(band, ""), semester=term[0] if term else "",
                edition=edition, edition_label=EDITION_LABELS.get(edition, ""))


def preference(query, profile, subject=""):
    info = describe(query, kind="query", subject=subject)
    info["grade_band"] = info["grade_band"] or profile.get("grade_band", "")
    info["edition"] = info["edition"] or normalize_edition(profile.get("textbook_edition"))
    return info


def conflicts(item, target):
    return [k for k in ("subject", "grade_band", "edition", "grade")
            if item.get(k) and target.get(k) and item[k] != target[k]]


def select_sources(folder, rows, query, profile, subject):
    target = preference(query, profile, subject)
    known = material_types.load_material_types(folder).get("files", {})
    ordered = []
    for row in rows:
        key = row.get("document_key") or row.get("title") or ""
        tag = known.get(key, {})
        item = describe(key, kind=tag.get("type"), subject=tag.get("subject") or row.get("material_subject"))
        for attr in ("grade_band", "grade", "edition"):
            item[attr] = item[attr] or tag.get(attr)
        if conflicts(item, target):
            continue
        weight = sum(bool(item[k] and item[k] == target[k]) for k in ("subject", "grade_band", "edition"))
        ordered.append((weight, row))
    return [row for _, row in sorted(ordered, key=lambda pair: -pair[0])]


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _index_pages(folder, key):
    """Only read indexed text whose original still matches, never re-run OCR."""
    for version in sorted(student_kb.versions(folder), key=lambda p: p.stat().st_mtime_ns, reverse=True):
        store = json.loads((version / "docstore.json").read_text("utf-8"))
        pages = defaultdict(list)
        for data in (store.get("docstore/data") or {}).values():
            node = data.get("__data__") or {}
            meta = node.get("metadata") or {}
            path = meta.get("document_key") or meta.get("file_path") or meta.get("file_name")
            if not path:
                continue
            if Path(path).is_absolute():
                try:
                    path = Path(path).resolve().relative_to((folder / "raw").resolve()).as_posix()
                except ValueError:
                    continue
            if Path(path).as_posix() != key or not student_kb.valid(folder, dict(meta, document_key=key)):
                continue
            text = str(node.get("text") or "").strip()
            page = int(meta["page_index"]) + 1 if meta.get("page_index") is not None else 0
            if text and text not in pages[page]:
                pages[page].append(text)
        if pages:
            # A PDF may have both a whole-document fallback and page-level nodes.
            reference = "\n".join(pages.pop(0, [])) if any(pages) else ""
            confirmed = set(re.findall(r"(?m)^[ \t]*(\d{1,2})[．、.]", reference))
            merged = []
            for number, pieces in sorted(pages.items()):
                content = ""
                for piece in pieces:
                    overlap = next((k for k in range(min(250, len(piece), len(content)), 9, -1)
                                    if content.endswith(piece[:k])), 0)
                    content += piece[overlap:] if overlap else "\n" + piece
                # Recover only missing, independently attested question numbers.
                if confirmed:
                    content = _repair_numbers(content, confirmed)
                merged.append((number, content.strip()))
            return merged
    return []


def _repair_numbers(text, confirmed):
    present = {int(n) for n in re.findall(r"(?m)^[ \t]*(\d{1,2})[．、.]", text)}
    for n in sorted(int(v) for v in confirmed):
        if n in present or n - 1 not in present:
            continue
        anchor = re.search(rf"(?m)^[ \t]*{n-1}[．、.]", text)
        if not anchor:
            continue
        start = anchor.end()
        stop = re.search(r"(?m)^[ \t]*\d{1,2}[．、.]", text[start:])
        end = start + stop.start() if stop else len(text)
        # A full-width delimiter followed by prose avoids decimal numbers.
        hits = list(re.finditer(rf"{n}[．、](?=\s*[（(一-鿿])", text[start:end]))
        if len(hits) == 1:
            pos = start + hits[0].start()
            text = text[:pos] + "\n" + text[pos:]
    return text


def _units(pages, kind):
    from deeptutor.agents.homework_reader.line_split import split_lines

    section = ""
    for page, text in pages:
        if kind in {"paper", "homework"}:
            text = re.sub(r"(?m)^(\s*\d{1,2}[.、．])[ \t]*\n\s*", r"\1 ", text)
            lines = [dict(text=s.strip(), left=0, top=i * 20, width=780, height=18)
                     for i, s in enumerate(text.splitlines()) if s.strip()]
            parts = split_lines(lines, 800, max(20, len(text.splitlines()) * 20))["problems"] if lines else []
            if parts:
                for p in parts:
                    body = p["question_text"]
                    number = re.match(r"^\s*(\d{1,3})[.、．]", body)
                    yield page, ("第" + number[1] + "题") if number else "题目", body, []
                continue
        for part in re.split(r"(?m)(?=^第[一二三四五六七八九十百零\d]+[章节单元])", text):
            if not part.strip():
                continue
            if re.match(r"第[一二三四五六七八九十百零\d]+[章节单元]", part):
                section = part.splitlines()[0][:42]
            for start in range(0, len(part), 800):
                yield page, section or "资料片段", part[start:start+800], []


def _catalog(child, folder, homework):
    docs = {}
    if folder:
        raw = folder / "raw"
        for file in sorted(raw.rglob("*")):
            if not file.is_file() or not file.resolve().is_relative_to(raw.resolve()):
                continue
            key = file.relative_to(raw).as_posix()
            if key.startswith("solve-cards/"):
                continue
            docs[_hash("file/" + key)] = (file.name, key, None)
    for path in sorted(homework._session_dir().glob("*.json"), key=lambda p: -p.stat().st_mtime):
        try:
            session = json.loads(path.read_text("utf-8"))
            if homework._session_expired(session) or homework._session_child_id(session) != child:
                continue
            if not session.get("reads"):
                continue
            title = session.get("name") or session["reads"][0].get("paper_title") or "原卷 " + path.stem[:8]
            docs[_hash("archive/" + path.stem)] = (title, "", path)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return docs


def _history(child):
    from deeptutor.services import solution_cards
    path = solution_cards._db_path()
    if not path.is_file():
        return []
    with closing(solution_cards._connect()) as db:
        return [dict(r) for r in db.execute(
            """SELECT id, canonical_hash, question_text, kp_ids_json, learner_result_json,
                      length(solution_text)>0 AS explained FROM solution_cards
               WHERE child_id=? ORDER BY updated_at DESC""", (child,))]


def _question_hash(text):
    return canonical_question_hash(extract_question_text(text))


def _associate(units, info, child):
    from deeptutor.services.knowledge_cards.store import list_cards
    from deeptutor.services.knowledge_cards.match import match_question
    from deeptutor.services.knowledge_attribution import assigned_map
    from deeptutor.services.mistakes.store import MistakeStore
    from deeptutor.services.mistakes.models import MistakeStatus
    from deeptutor.services.k12_study.evidence import list_mastery

    cards = {c["id"]: c for c in list_cards() if not info["subject"] or c.get("subject") == info["subject"]}
    names = defaultdict(list)
    for key, c in cards.items():
        title = c.get("title") or c.get("name") or ""
        if title:
            names[title].append(key)

    def ids(tags):
        result = set()
        for tag in tags or []:
            if isinstance(tag, dict):
                tag = tag.get("kp_id") or tag.get("id") or tag.get("label")
            if isinstance(tag, str):
                if tag in cards:
                    result.add(tag)
                elif len(names.get(tag, [])) == 1:
                    result.add(names[tag][0])
        return result

    mastery = {n["node_id"]: n for n in list_mastery(child)["nodes"]}
    mistakes, explanations, exact = defaultdict(dict), defaultdict(list), defaultdict(set)
    for m in MistakeStore().list(child_id=child, status=MistakeStatus.ACTIVE.value, repair=False):
        if m.child_id != child:
            continue
        keys = ids([m.card_id]) or ids(m.knowledge_points)
        digest = _question_hash(m.question_text)
        if digest:
            exact[digest].update(keys)
        for key in keys:
            mistakes[key][m.id] = m.question_text[:130]
    for h in _history(child):
        progress = json.loads(h["learner_result_json"] or "{}")
        keys = ids(json.loads(h["kp_ids_json"] or "[]")) | ids(progress.get("knowledge"))
        exact[h["canonical_hash"]].update(keys)
        if h["explained"]:
            for key in keys:
                explanations[key].append(dict(id=h["id"], question=h["question_text"][:160]))

    links, points = [], {}
    def same_grade(c):
        raw = str(c.get("grade") or "")
        match = re.search(r"([一二三四五六七八九])年级", raw)
        if match and info["grade"]:
            return _GRADES.index(match[1]) + 1 == info["grade"]
        if "必修" in raw or "高中" in raw:
            return info["grade_band"] in ("", "senior_high")
        if match and info["grade_band"]:
            return not conflicts(describe(raw, kind="card"), {"grade_band": info["grade_band"]})
        return True

    candidates = [c for c in cards.values() if same_grade(c)]
    allowed = {c["id"] for c in candidates}
    manual_map = assigned_map()
    for ordinal, (page, label, text, tags) in enumerate(units, 1):
        text = text.strip()
        if not text:
            continue
        manual = ids(manual_map.get(_question_hash(text)))
        known = ids(tags) | exact.get(_question_hash(text), set())
        keys = manual or known
        method = "人工归因" if manual else "已有记录"
        if not keys:
            keys = {v[0] for title, v in names.items()
                    if len(title) >= 2 and len(v) == 1 and v[0] in allowed and title in text}
            method = "标题匹配"
        if not keys and candidates and len(text) >= 4:
            keys = {c["id"] for c, _ in match_question(text, cards=candidates, top_k=1, min_title=1)
                    if c["id"] in allowed}
            method = "自动推断"
        for key in sorted(keys):
            entry = points.setdefault(key, dict(
                id=key, title=cards[key].get("title") or cards[key].get("name") or key,
                level=mastery.get(key, {}).get("mastery_level"), count=0,
                mistakes=[dict(id=i, text=t) for i, t in mistakes[key].items()],
                explanations=explanations[key][:5], explanation_count=len(explanations[key])))
            entry["count"] += 1
        links.append(dict(ordinal=ordinal, page=page, label=label, excerpt=text[:180],
                          ids=sorted(keys), method=method if keys else "待确认"))
    # Load only the five most recent local solutions per matched topic.
    chosen = {item["id"] for point in points.values() for item in point["explanations"]}
    if chosen:
        from deeptutor.services import solution_cards
        text_by_id = {}
        with closing(solution_cards._connect()) as db:
            ids_to_load = sorted(chosen)
            for i in range(0, len(ids_to_load), 300):
                batch = ids_to_load[i:i + 300]
                slots = ",".join("?" for _ in batch)
                text_by_id.update((r[0], r[1]) for r in db.execute(
                    f"SELECT id,solution_text FROM solution_cards WHERE child_id=? AND id IN ({slots})",
                    (child, *batch)))
        for point in points.values():
            for item in point["explanations"]:
                item["solution"] = text_by_id.get(item["id"], "")
    def priority(p):
        return (not p["mistakes"], p["level"] is None, p["level"] or 0, -p["count"], p["title"])
    return links, sorted(points.values(), key=priority)


def _save(path, child, docs, selected, stamp, info, links):
    """Replace this source's edges atomically. Never store snippets or learner outcomes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS material_kp(
            child TEXT, source TEXT, stamp TEXT, ordinal INTEGER, page INTEGER,
            kp TEXT, method TEXT, subject TEXT, band TEXT, edition TEXT,
            PRIMARY KEY(child,source,ordinal,kp))""")
        db.execute("CREATE INDEX IF NOT EXISTS material_by_kp ON material_kp(child,kp)")
        old = db.execute("SELECT DISTINCT source FROM material_kp WHERE child=?", (child,)).fetchall()
        db.executemany("DELETE FROM material_kp WHERE child=? AND source=?",
                       [(child, row[0]) for row in old if row[0] not in docs or row[0] == selected])
        db.executemany("INSERT INTO material_kp VALUES(?,?,?,?,?,?,?,?,?,?)", [
            (child, selected, stamp, unit["ordinal"], unit["page"], key, unit["method"],
             info["subject"], info["grade_band"], info["edition"])
            for unit in links for key in unit["ids"]])
        return db.execute("SELECT DISTINCT source, stamp, kp FROM material_kp WHERE child=? AND source<>?",
                          (child, selected)).fetchall()


def _stamp(path):
    stat = path.stat()
    return f"{stat.st_size}-{stat.st_mtime_ns}-{stat.st_ctime_ns}"


def report(child, selected="", *, paths=None, homework=None):
    if homework is None:
        from deeptutor.api.routers import homework
    if paths is None:
        from deeptutor.services.path_service import get_path_service
        paths = get_path_service()
    profile = profiles.get(child)
    if not profile:
        raise LookupError("档案不存在")
    binding = student_kb.select(paths.get_knowledge_bases_root(), child)
    folder = binding[1] if binding else None
    docs = _catalog(child, folder, homework)
    if selected and selected not in docs:
        raise LookupError("资料已变更，请刷新列表")
    selected = selected or next(iter(docs), "")
    result = dict(selected=selected, sources=[dict(id=k, name=v[0], archive=bool(v[2]))
                  for k, v in docs.items()], units=[], points=[], conflicts=[], info=None)
    db = paths.user_data_dir / "material_links.sqlite3"
    if not selected:
        if db.exists():
            _save(db, child, {}, "", "", {}, [])
        return result
    name, key, archive = docs[selected]
    path = archive or folder / "raw" / key
    stamp = _stamp(path)
    if archive:
        session = json.loads(archive.read_text("utf-8"))
        if homework._session_child_id(session) != child:
            raise LookupError("原卷归属已变更")
        problems = homework._session_merged(session)
        reads = session["reads"]
        subject = normalize_subject(reads[0].get("subject"))
        info = describe(name, kind="paper", subject="" if subject == "general" else subject,
                        band=reads[0].get("band") or "")
        units = [(p.get("read") or 0, f"第{i}题", p["text"], p.get("kp_tags"))
                 for i, p in enumerate(problems, 1)]
    else:
        pages = _index_pages(folder, key)
        sample = "\n".join(s for _, s in pages[:3])
        tag = material_types.ensure_material_types(folder).get("files", {}).get(key, {})
        info = describe(name, sample, kind=tag.get("type"), subject=tag.get("subject"))
        units = list(_units(pages, info["kind"]))
    links, points = _associate(units, info, child) if units else ([], [])
    if _stamp(path) != stamp:
        raise LookupError("资料已更新，请刷新")
    related = _save(db, child, docs, selected, stamp, info, links)
    by_key = {point["id"]: point for point in points}
    for source, saved, kp in related:
        if kp not in by_key or source not in docs:
            continue
        title, rel, file = docs[source]
        try:
            if saved == _stamp(file or folder / "raw" / rel):
                by_key[kp].setdefault("related", []).append(dict(id=source, name=title))
        except OSError:
            continue
    result.update(info=info, units=links, points=points, conflicts=conflicts(info, preference("", profile)))
    return result
