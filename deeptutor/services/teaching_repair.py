"""Local repairs grounded in explicit conditions. No provider calls."""
import json
import math
import re

from .teaching_checks import _MID, _UNCERTAIN, check_diagram


def _givens(question):
    for clause in re.split(r"[。；;！!\n]", question[:16000]):
        clause = re.split(r"[,，]\s*(?:求|问|试求|请问|能否|是否)",clause)[0]
        if not _UNCERTAIN.search(clause) and not re.search(r"假如|可能|当作|不一定|猜测|声称|认为|误|例题|并不",clause):
            yield from _MID.findall(clause)


def repair_geometry(raw, question, extra, validate):
    """Rebuild only one uniquely specified point, then revalidate everything."""
    from .geometry_relations import relations as extract, target
    relations = {("midpoint",*r) for r in _givens(question)}
    relations.update(r for r in extract(question) if r[0] in ("segment","line","division"))
    if len(relations) != 1:
        return None
    kind,mid,*anchors = relations.pop()
    if mid in anchors or len(set(anchors))!=len(anchors):
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data,dict) or data.get("kind") != "geometry":
            return None
        rows = data["points"]
        if not isinstance(rows,list) or not 3 <= len(rows) <= 64:
            return None
        points = {p["id"]:p for p in rows}
        if len(points)!=len(rows) or not {mid,*anchors} <= points.keys():
            return None
        for row in rows:
            xy = row["at"]
            if not isinstance(xy,list) or len(xy)!=2 or not all(
                type(v) in (int,float) and abs(v)<=100000 for v in xy):
                return None
        coords = [points[k]["at"] for k in anchors]
        fixed = ([(u+v)/2 for u,v in zip(*coords)] if kind=="midpoint" else target(kind,coords))
        if fixed == points[mid]["at"] or points[mid].get("label",mid) != mid:
            return None
        points[mid]["at"] = fixed
        # Remove identical reversed strokes only when the endpoint roles carry
        # no independent labels or styling. Keep every annotated segment.
        segments = data.get("segments")
        if isinstance(segments,list) and len(segments)<=64:
            seen, unique = set(), []
            for seg in segments:
                if isinstance(seg,dict) and set(seg)=={"from","to"}:
                    edge = frozenset(seg.values())
                    if edge in seen:
                        continue
                    seen.add(edge)
                unique.append(seg)
            data["segments"] = unique
        ok, checked, _ = validate(json.dumps(data,allow_nan=False))
        if not ok:
            return None
        verify_geometry(checked,question,extra)
        return checked
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return None


def verify_geometry(data,question,extra):
    coords = {str(p.get("id") or p.get("name")).strip():p["at"] for p in data["points"]}
    text = "\n".join((question,extra,str(data.get("title") or ""),str(data.get("caption") or "")))
    check_diagram(coords,text)
    # Compare terminal values in explicit half-length derivations too.
    chain = re.sub(r"([A-Z]{2})\s*=\s*[A-Z]{2}\s*[/÷]\s*2\s*=\s*(?:\d+\s*[/÷]\s*2\s*=\s*)?",r"\1=",text)
    if chain!=text:
        check_diagram(coords,chain)
    if "AD" in question and ("D","B","C") in set(_givens(question)):
        # Never silently retain a contrary numeric verdict in a corrected diagram.
        lengths = {k:float(v) for k,v in re.findall(r"(?<![A-Za-z])(AB|AC)\s*[=＝]\s*(\d{1,5}(?:\.\d{1,5})?)(?=[，,。；; \n]|$)",question)}
        if len(lengths)==2 and re.search(r"∠A\s*[=＝]\s*90°",question):
            expected = math.hypot(lengths["AB"],lengths["AC"])/2
            for value,den in re.findall(r"(?:答案|AD)\s*[:：=＝]\s*(\d{1,6}(?:\.\d{1,6})?)(?:\s*[/÷]\s*(\d{1,6}))?(?=[，,。；; \n]|$)",chain):
                if den and not int(den) or not math.isclose(float(value)/int(den or 1),expected,rel_tol=.002):
                    raise ValueError("The stated answer disagrees with the right triangle median")
    if (all(k in coords for k in "ABC") and re.search(r"(?:三角形|△|Δ)\s*ABC",question)
            and re.search(r"∠A\s*[=＝]\s*90°",question)):
        x,y = coords["A"]
        u,v = coords["B"]
        m,n = coords["C"]
        if abs((u-x)*(m-x)+(v-y)*(n-y)) > 1e-4*math.hypot(u-x,v-y)*math.hypot(m-x,n-y):
            raise ValueError("The given right angle at A does not match ABC")


def median_answer(question):
    """Only the existing exact single-question grammar can override prose."""
    from .quick_median import _PATTERN
    if not isinstance(question,str) or len(question)>500:
        return None
    if question.startswith("请一步一步讲这道题：\n读图要求：") and question.count("\n题目：")==1:
        question = question.split("\n题目：",1)[1]
    match = _PATTERN.fullmatch(re.sub(r"\s+","",question))
    if not match or re.search(r"\d\s+\d",question):
        return None
    a,b = map(int,match.groups())
    c = math.isqrt(a*a+b*b)
    if c*c != a*a+b*b:
        return None
    return (f"先用勾股定理求斜边：BC = √({a}² + {b}²) = {c}。\n\n"
            f"D 是斜边 BC 的中点。直角三角形斜边上的中线等于斜边的一半，"
            f"所以 AD = {c} ÷ 2 = {c/2:g}。")


def passage(question):
    m = re.search(r"【材料】(.{10,12000}?)【/材料】",question,re.S)
    return m[1] if m and question.count("【材料】")==1 else ""


def evidence_warning(question,answer):
    source = passage(question)
    if not source:
        return None
    def normalize(t):
        return re.sub(r"\s+","",t).casefold().replace("’","'")
    source = normalize(source)
    for quote in re.findall(r'(?:原文(?:写道|指出|提到|说|是|中)?|文中写道|the passage says)\s*[:：,，]?\s*[“"]([^”"\n]{4,180})[”"]',answer[:24000],re.I):
        if "…" in quote or "..." in quote:
            continue
        if normalize(quote).rstrip("。？！.!?") not in source:
            return "这次讲解所引的文字与所附材料不一致，已暂停展示。请先回到原文确认相关句子。"
    return None


def study_hint(question):
    if passage(question):
        return "先圈出题目中的关键词，再回到材料中找对应的原句。"
    if "中点" in question:
        return "先找出中点所在的线段，标记两段相等的长度。"
    return "先圈出题目给出的条件，再确认最后一句要求解决什么问题。"
