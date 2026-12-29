"""Conservative, read-only join. All textbook links are candidates."""
import json
import re
from .inventory import LABEL


def volume(value):
    label = re.sub(r"\s+", "", value or "")
    m = re.fullmatch(r"([一二三四五六七八九]年级)(上|下|全)(?:一?册)?", label)
    if m:
        return m.groups()
    m = re.match(r"^(选择性必修|必修)第?([一二三四五六1-6])(?!\d)", label)
    if m:
        return m[1], m[2].translate(str.maketrans("一二三四五六","123456"))
    return label, ""


def candidates(cards, points, mappings, band="", discipline=""):
    index = {p["id"]:p for p in points}
    pool = {}
    for c in cards:
        p = index.get(c["id"], c)
        subject = c.get("subject")
        if band and p.get("stage") != band:
            continue
        if discipline and LABEL.get(subject,subject) != discipline:
            continue
        pool[c["id"]] = c
    books, rejected, seen, aligned = {}, [], set(), set()
    for a in mappings:
        cid = a.get("pointId")
        if cid not in pool:
            continue
        p = index.get(cid,{})
        reason = ""
        if not p or not all(a.get(k) for k in ("stage","grade","subject","bookId","textbook","chapter")):
            reason = "元数据不完整"
        elif a["subject"] != pool[cid]["subject"] or a["subject"] != p.get("subject"):
            reason = "学科冲突"
        elif a["stage"] != p.get("stage"):
            reason = "学段冲突"
        elif volume(a["grade"]) != volume(p.get("grade")):
            reason = "册别待核"
        if reason:
            rejected.append(dict(id=cid,reason=reason,book=a.get("bookId"),grade=a.get("grade"),original=p.get("grade")))
            continue
        key = (a["bookId"], a["stage"], a["subject"], a["textbook"], a["grade"])
        book = books.setdefault(key, dict(id=json.dumps(key,ensure_ascii=False),edition=a["textbook"],
            grade=a["grade"],title=a.get("bookLabel") or a["bookId"],items=[]))
        signature = (key,cid,a["chapter"],a.get("section") or "")
        if signature in seen:
            continue
        seen.add(signature)
        aligned.add(cid)
        book["items"].append(dict(id=cid,title=pool[cid]["title"],chapter=a["chapter"],section=signature[-1]))
    return dict(books=list(books.values()),rejected=rejected,aligned=len(aligned),unmapped=len(pool)-len(aligned))


def current(cards, band, discipline):
    from .store import _resolve_knowledge_subdir
    root = _resolve_knowledge_subdir("k12")
    if not root or not (root/"index.json").is_file() or not (root.parent/"alignments.json").is_file():
        return {"error":"教材映射未就绪"}
    points=json.loads((root/"index.json").read_text("utf8"))["points"]
    mappings=json.loads((root.parent/"alignments.json").read_text("utf8"))["alignments"]
    result=candidates(cards,points,mappings,band,discipline)
    result.pop("rejected")
    return result
