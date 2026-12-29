"""Conservative, local checks. Reject conflicts without guessing which answer to use."""
import math
import re

_UNCERTAIN = re.compile(r"若|如果|假设|是否|能否|不是|并非|不为|证明|求证|猜想|误以为|错误|[?？]")
_MID = re.compile(r"(?<![A-Za-z])([A-Z])\s*(?:是|为)\s*(?:斜边|线段|边)?\s*([A-Z])([A-Z])\s*的?中点")
_LENGTH = re.compile(r"(?<![A-Za-z])([A-Z])([A-Z])\s*[=＝]\s*(\d{1,7}(?:\.\d{1,7})?)(?:\s*/\s*(\d{1,7}))?\s*(cm|mm|dm|km|m|厘米|毫米|米)?(?=$|[，。；,、;！\n]|所以|因此)")
_UNIT = {"厘米":"cm","毫米":"mm","米":"m"}


def check_diagram(points, text, *, distinct=True):
    """Distances must agree up to a common scale, including pixel-based diagrams."""
    if distinct:
        seen = {}
        for key, xy in points.items():
            pair = tuple(xy)
            if pair in seen:
                raise ValueError(f"Points {seen[pair]} and {key} coincide; use distinct vertices")
            seen[pair] = key
    from .geometry_relations import check_relations
    check_relations(points,text)
    scales = {}
    for clause in re.split(r"[。；;！!\n]|(?<!\d)\.(?=\s|$)", text.replace("$","")[:16000]):
        clause = re.split(r"[,，]\s*(?:求|问|试求|请问|能否|是否)",clause)[0]
        if _UNCERTAIN.search(clause):
            continue
        for mid,a,b in _MID.findall(clause):
            if not all(k in points for k in (mid,a,b)):
                continue
            x,y = points[a],points[b]
            expected = [(u+v)/2 for u,v in zip(x,y)]
            if math.dist(points[mid],expected) > max(1e-7,math.dist(x,y)*1e-4):
                raise ValueError(f"{mid} must be the midpoint of {a}{b}; expected {expected}")
        # Resolve an explicit half-segment equality even if the numeric lengths
        # elsewhere are derived using a square root rather than literal labels.
        for a,b,c,d in re.findall(r"(?<![A-Za-z])([A-Z])([A-Z])\s*[=＝]\s*([A-Z])([A-Z])\s*[/÷]\s*2(?=$|[\s=＝,，、])",clause):
            if all(k in points for k in (a,b,c,d)) and not math.isclose(
                    2*math.dist(points[a],points[b]),math.dist(points[c],points[d]),rel_tol=.002):
                raise ValueError(f"{a}{b} must be half of {c}{d}")
        for a,b,n,d,unit in _LENGTH.findall(clause):
            if a not in points or b not in points or d and not int(d):
                continue
            length = float(n)/int(d or 1)
            if not length:
                continue
            unit = _UNIT.get(unit,unit)
            scale = math.dist(points[a],points[b])/length
            ref,edge = scales.setdefault(unit,(scale,a+b))
            if not math.isclose(scale,ref,rel_tol=.002,abs_tol=1e-8):
                raise ValueError(f"Length ratio {a}{b} vs {edge} conflicts with the drawing")


def needs_choice_check(context):
    if getattr(context,"active_capability",None) != "deep_solve":
        return False
    q = str(getattr(context,"user_message","") or "")
    from .teaching_repair import passage
    return bool(passage(q) or getattr(context,"attachments",None) or
                re.search(r"选择题|选哪|哪一项|正确选项|[A-D][.．、)）]|which (?:one|statement|option)",q,re.I))


_CLAIM = re.compile(r"(?:答案(?:是|为)?|选项为|应选|故选|因此支持|所以选|正确选项(?:是|为)?|并选|^选|answer is|correct option is)\s*[:：]?\s*([A-H])(?![a-zA-Z0-9])",re.I)
_SKIP = re.compile(r"误选|错选|不选|不能|排除|不是|不应|假如|如果|原先|起初|原来|误以为|以为|你选|他选|她选|学生选|改为|更正|错因|举例|例如|不要|并非|多选")


def choice_warning(question, text):
    # Never compare separate items, quoted distractors, or a follow-up exercise.
    if re.search(r"多选|不定项|分别作答|多道题|多项选择|select all",question,re.I):
        return None
    if len(re.findall(r"(?:^|\n)\s*(?:第\d+题|\d+[.．、])",question))>1:
        return None
    clean = re.sub(r"[*_#\x60]","",text[:32000])
    clean = re.split(r"迁移问题|举一反三|随堂练习|类似题|变式练习",clean)[0]
    if len(set(re.findall(r"第\s*([一二三四五六七八九十\d]+)\s*题",clean)))>1:
        return None
    claims = set()
    for line in re.split(r"[。\n；;]",clean):
        if _SKIP.search(line):
            continue
        line = re.sub(r"^\s*\d+[.、]\s*", "", line)
        for match in _CLAIM.finditer(line.strip()):
            if re.search(r"(?:不是|不|误|错|若|假设|为什么|为何|怎么|不能|别|不该|同学|小明)$",line.strip()[:match.start()]):
                continue
            if re.match(r"\s*(?:[,、和及与]\s*[A-H]|是错|错误|不正确|不对|不合适|不成立|吗|还是)",line.strip()[match.end():]):
                continue
            claims.add(match[1].upper())
    if len(claims)>1:
        return "这次讲解中出现了互相矛盾的选项（"+"、".join(sorted(claims))+"），已暂停展示。请先对照题干逐项核实，暂时不要把这些选项作为答案。"
    return None
