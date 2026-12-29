"""Explicit planar givens only. Never use a proof target to move a point."""
import math
import re

_PAIR = re.compile(r"(?<![A-Za-z])([A-Z])([A-Z])(⊥|垂直于|∥|//|平行于)([A-Z])([A-Z])(?![A-Za-z])")
_MEET = re.compile(r"(直线|线段)?([A-Z])([A-Z])[与和、](?:直线|线段)?([A-Z])([A-Z])(?:相交于|交于)(?:点)?([A-Z])")
_BISECT = re.compile(r"([A-Z])([A-Z])(?:平分∠|是∠|为∠)([A-Z])([A-Z])([A-Z])((?:的)?(?:内)?角平分线)?")
_UNSAFE = re.compile(r"[?？]|证明|求证|判断|若|是否|假|可能|猜|不|未|外角|反例|错误|如果|能否|试问|当作|误|设想")


def relations(text):
    for sentence in re.split(r"[。；;！!\n]",text[:16000]):
        s = re.sub(r"\s+","",sentence)
        s = re.split(r"[,，](?:求|问|试求|请问|能否|是否|证明)",s)[0]
        if _UNSAFE.search(s):
            continue
        for a,b,c,d,x,y in re.findall(r"([A-Z])([A-Z])[:∶]([A-Z])([A-Z])=(?:[A-Z]{2}[:∶][A-Z]{2}=)?(\d{1,6})[:∶](\d{1,6})(?=$|[，,、])",s):
            yield ("ratio",a,b,c,d,int(x),int(y))
        for a,b,op,c,d in _PAIR.findall(s):
            yield ("parallel" if op in ("∥","//","平行于") else "normal",a,b,c,d)
        for typ,a,b,c,d,p in _MEET.findall(s):
            yield ("segment" if typ=="线段" else "line",p,a,b,c,d)
        for a,p,b,v,c,suffix in _BISECT.findall(s):
            if v==a and len(set((a,p,b,c)))==4 and (suffix or a+p+"平分∠" in s):
                on = re.search(fr"{p}(?:在|位于)(?:线段|边|斜边)?(?:{b}{c}|{c}{b})上",s)
                yield ("division" if on else "bisector",p,a,b,c)


def sub(x,y):
    return x[0]-y[0],x[1]-y[1]


def cross(u,v):
    return u[0]*v[1]-u[1]*v[0]


def unit(v):
    size = math.hypot(*v)
    if size < 1e-9:
        raise ValueError("Degenerate direction")
    return v[0]/size,v[1]/size


def target(kind,coords):
    if kind=="division":
        a,b,c = coords
        x,y = math.dist(a,b),math.dist(a,c)
        if min(x,y)<1e-9 or abs(cross(unit(sub(b,a)),unit(sub(c,a))))<1e-6:
            raise ValueError("Degenerate triangle")
        return [(y*i+x*j)/(x+y) for i,j in zip(b,c)]
    a,b,c,d = coords
    u,v,w = sub(b,a),sub(d,c),sub(c,a)
    if abs(cross(unit(u),unit(v)))<1e-6:
        raise ValueError("No stable unique intersection")
    t = cross(w,v)/cross(u,v)
    r = cross(w,u)/cross(u,v)
    if kind=="segment" and not (-1e-7<=t<=1.0000001 and -1e-7<=r<=1.0000001):
        raise ValueError("Intersection outside the stated segments")
    return [i+t*j for i,j in zip(a,u)]


def check_relations(points,text):
    for kind,*ids in relations(text):
        if kind=="ratio":
            x,y=ids[-2:]
            ids=ids[:-2]
        if not all(k in points for k in ids):
            continue
        coords = [points[k] for k in ids]
        if kind=="ratio":
            a,b,c,d=coords
            if not x or not y or not math.isclose(math.dist(a,b)*y, math.dist(c,d)*x,rel_tol=.002):
                raise ValueError("Length ratio disagrees with construction")
        elif kind in ("normal","parallel"):
            a,b,c,d = coords
            u,v = unit(sub(b,a)),unit(sub(d,c))
            if kind=="normal":
                if abs(math.fsum(i*j for i,j in zip(u,v)))>.001:
                    raise ValueError("Expected perpendicular lines")
            elif abs(cross(u,v))>.001 or abs(cross(sub(c,a),u))<1e-8:
                raise ValueError("Expected distinct parallel lines")
        elif kind=="bisector":
            p,a,b,c=coords
            x,y=unit(sub(b,a)),unit(sub(c,a))
            if math.dist(unit(sub(p,a)),unit((x[0]+y[0],x[1]+y[1])))>.001:
                raise ValueError("Not the internal angle bisector")
        else:
            expected=target(kind,coords[1:])
            if math.dist(coords[0],expected)>max(1e-7,math.dist(coords[1],coords[2])*1e-4):
                raise ValueError(f"{ids[0]} disagrees with {kind}")
