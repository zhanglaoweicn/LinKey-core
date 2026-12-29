"""Conservative local geometry for complete, single-part text questions."""
from fractions import Fraction
import re

from .quick_rect import solve as rectangle


_LENGTH = r"([1-9][0-9]{0,2})(厘米|毫米|分米|米|cm|mm|dm|m)"
_UNIT = {"cm":"厘米", "mm":"毫米", "dm":"分米", "m":"米"}
_START = r"(?:一个)?"
_SEP = r"[,，、]"
_ASK = r"[,，。](?:求|计算|请问)?(?:它的|该图形的)?"
_END = r"(?:是多少|为多少|多少)?[。?？]?"
_EQ = r"(?:是|为|等于)?"
_SHAPES = {
    "正方形": "边长"+_EQ+_LENGTH,
    "三角形": "底(?:边长)?"+_EQ+_LENGTH+_SEP+"(?:对应的)?高"+_EQ+_LENGTH,
    "平行四边形": "底(?:边长)?"+_EQ+_LENGTH+_SEP+"(?:对应的)?高"+_EQ+_LENGTH,
    "梯形": "上底"+_EQ+_LENGTH+_SEP+"下底"+_EQ+_LENGTH+_SEP+"高"+_EQ+_LENGTH,
    "圆": r"(半径|直径)"+_EQ+_LENGTH,
}
_PATTERNS = {
    name: re.compile(_START+name+r"(?:的|[,，])?"+body+_ASK+r"(?:"+name+r"的)?(面积|周长)"+_END)
    for name, body in _SHAPES.items()
}


def _num(q):
    # All calculations are integral or exact quarters/halves.
    return str(q.numerator) if q.denominator == 1 else str(float(q))


def _label(x,y,text):
    return f'<text x="{x}" y="{y}">{text}</text>'


def _polygon(points, style="main"):
    coords = " ".join(f"{x:.2f},{y:.2f}" for x,y in points)
    return f'<polygon class="{style}" points="{coords}"/>'


def _draw(name, values, area, measure, unit):
    a = values[0]
    if name == "圆":
        radius = Fraction(a,2) if measure == "直径" else Fraction(a)
        r = _num(radius)
        multiplier = radius**2 if area else 2*radius
        expr = f"π × {r} × {r}" if area else f"2 × π × {r}"
        answer = ("" if multiplier == 1 else _num(multiplier)) + "π"
        rule = "π × 半径 × 半径" if area else "2 × π × 半径"
        svg = '<circle class="main" cx="300" cy="150" r="110"/>'
        svg += '<path class="guide" d="M300 150H410"/><circle cx="300" cy="150" r="5"/>'
        svg += _label(354,133,f"{r}{unit}")
        svg += '<g class="extra"><path class="guide" d="M190 150H300"/>'
        svg += _label(300,195,"直径 "+_num(2*radius)+unit)+'</g>'
        return svg, rule, expr, answer, "直径经过圆心，长度是半径的两倍。结果保留 π。", "标出完整直径"
    if name == "正方形":
        svg = '<rect class="main" x="190" y="40" width="220" height="220"/>'
        svg += _label(300,292,f"{a}{unit}")
        if area and a <= 16:
            for i in range(1,a):
                pos = 220*i/a
                svg += f'<path class="extra grid" d="M{190+pos} 40v220 M190 {40+pos}h220"/>'
            toggle = "显示单位方格" if a>1 else ""
        else:
            svg += '<g class="extra">'+_label(300,28,f"{a}{unit}")+_label(124,158,f"{a}{unit}")+_label(476,158,f"{a}{unit}")+'</g>'
            toggle = "标出其余三边"
        if area:
            return svg,"边长 × 边长",f"{a} × {a}",str(a*a),"面积数内部的单位方格，结果用平方单位。",toggle
        return svg,"边长 × 4",f"{a} × 4",str(4*a),"周长是沿边界走一圈的长度。四条边一样长。",toggle

    h = values[-1]
    top = 0 if name=="三角形" else a
    bottom = values[1] if name=="梯形" else a
    if name=="梯形" and top >= bottom:
        return None
    if not Fraction(1,3) <= Fraction(bottom,h) <= 5 or (top and top*6 < bottom):
        return None
    slide = name=="平行四边形"
    shift = bottom*.24 if slide else (bottom-top)/2
    span = bottom+shift if slide else bottom+top+shift
    scale = min(400/span,185/h)
    left = (600-span*scale)/2
    y = 150+h*scale/2
    t = 150-h*scale/2
    foot = left+shift*scale
    right = left+bottom*scale
    tip = foot+top*scale
    pts = [(left,y),(right,y),(tip,t)]
    if top:
        pts.append((foot,t))
    svg = _polygon(pts)
    if slide:
        svg += _polygon([(left,y),(foot,t),(foot,y)],"extra piece")
        svg += _polygon([(right,y),(tip,t),(tip,y)],"extra copy")
        svg += f'<path class="extra guide" d="M{foot} {y}H{tip}"/>'
        rule,expr,ans = "底 × 高",f"{a} × {h}",str(a*h)
        hint,toggle = "把左边的小三角形平移到右边，得到等底等高的长方形。","查看剪拼位置"
    else:
        svg += _polygon([(right+tip-x,y+t-v) for x,v in pts],"extra copy")
        total = (top+bottom)*h
        rule = "底 × 高 ÷ 2" if not top else "（上底 + 下底）× 高 ÷ 2"
        expr = (str(bottom) if not top else f"({top} + {bottom})")+f" × {h} ÷ 2"
        ans = _num(Fraction(total,2))
        hint,toggle = "复制一个完全相同的图形，旋转半圈拼成平行四边形。原图面积是拼图的一半。","拼上另一半"
    svg += f'<path class="guide" d="M{foot} {t}V{y} m0 -10h10v10"/>'
    svg += _label((left+right)/2,y+32,f"底 {bottom}{unit}" if name!="梯形" else f"下底 {bottom}{unit}")
    if name=="梯形":
        svg += _label((foot+tip)/2,t-14,f"上底 {top}{unit}")
    svg += _label(foot+61,157,f"高 {h}{unit}")
    return svg, rule, expr, ans, hint, toggle


def solve(text):
    if not isinstance(text,str) or len(text)>120 or re.search(r"\d +\d",text):
        return None
    if "斜边" in text:
        from .quick_median import median_lesson
        return median_lesson(text)
    old = rectangle(text)
    if old:
        return (*old, "长方形")
    clean = text.strip().replace(" ","")
    for name,pattern in _PATTERNS.items():
        m = pattern.fullmatch(clean)
        if not m:
            continue
        *pairs, target = m.groups()
        area = target=="面积"
        if not area and name not in {"圆","正方形"}:
            return None
        measure = pairs.pop(0) if name=="圆" else ""
        units = {_UNIT.get(u,u) for u in pairs[1::2]}
        if len(units)!=1:
            return None
        unit = units.pop()
        values = list(map(int,pairs[::2]))
        drawn = _draw(name,values,area,measure,unit)
        if not drawn:
            return None
        svg,rule,expr,ans,hint,toggle = drawn
        result = ans + ("平方" if area else "") + unit
        message = f"{name}的{target} = {rule} = {expr} = {result}。"
        control = f'<input type="checkbox" id="show"><label for="show">{toggle}</label>' if toggle else ""
        html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{{box-sizing:border-box}}body{{font:16px/1.7 system-ui;color:#17334b;background:#fff;margin:0}}
main{{max-width:690px;margin:auto;padding:16px}}h2{{font-size:21px;margin:0 0 10px}}
label,summary,input{{cursor:pointer}}label,summary{{color:#09675f;font-weight:600}}
input{{accent-color:#10766c}}svg{{display:block;width:100%;background:#f4f8fb;border-radius:16px;margin:10px 0}}
text{{fill:#193752;font-size:21px;text-anchor:middle;paint-order:stroke;stroke:#f4f8fb;stroke-width:5px;stroke-linejoin:round}}
.main{{fill:{'#cfefe6' if area else 'white'};stroke:{'#00766f' if area else '#c05020'};stroke-width:4}}
.guide,.grid{{stroke:#b24b16;fill:none;stroke-width:2.5;stroke-dasharray:6 4}}.grid{{stroke:#63b1a3;stroke-width:1.4;stroke-dasharray:none}}
.copy{{fill:#dbe9ff;stroke:#336fc0;stroke-width:3}}.piece{{fill:#fff;stroke:#7593ab;stroke-dasharray:5 4}}
.extra{{opacity:0}}#show:checked~svg .extra{{opacity:1}}@media(prefers-reduced-motion:no-preference){{.extra{{transition:opacity .35s}}}}
details{{border-top:1px solid #dce6ea;padding:12px 0}}p{{margin:8px 0}}
</style><main><h2>{name}的{target}</h2>{control}
<svg viewBox="0 0 600 310" role="img" aria-label="{clean}">{svg}</svg>
<p>{hint}</p><details open><summary>第 1 步 · 找关系</summary>{target} = {rule}</details>
<details><summary>第 2 步 · 代入并核对</summary>{expr} = {result}</details>
</main></html>"""
        return html,message,name
    return None


def solve_request(raw, question, options, attachments, knowledge_bases, *, video=False):
    if attachments or knowledge_bases or any(options.get(k) for k in (
            "previous_errors", "hint_only", "review_mode", "cache_salt", "style_hint")):
        return None
    if raw != question:
        prefix = "请把这道题做成一段简短讲解视频/课件：" if video else "请用图示/动画讲清楚这道题："
        if not (raw.startswith(prefix) and raw.endswith("\n题目："+question)
                and raw.count("\n题目：")==1):
            return None
        if any(word in raw for word in ("别给答案","不要给答案","只给提示","不要直接","不要写答案")):
            return None
    result = solve(question)
    if result:
        return result
    from .quick_math import solve as math_plan
    plan = math_plan(question)
    if plan:
        if video:
            return "", plan.board(), plan.name
        return plan.page(question), plan.board(), plan.name
    return None


def local_board(context, question):
    """Use only our own numeric template results. No model output is parsed."""
    if not str(getattr(context,"language","")).startswith("zh"):
        return ""
    match = solve_request(
        str(getattr(context,"user_message","")).strip(), question,
        getattr(context,"config_overrides",None) or {},
        getattr(context,"attachments",None), getattr(context,"knowledge_bases",None),
        video=True,
    )
    if not match:
        return ""
    if match[1].startswith("**答案："):
        return match[1]
    fields = match[1].removesuffix("。").split(" = ")
    if len(fields)!=4:
        return ""
    goal, rule, expression, result = fields
    note = "面积用平方单位。" if "面积" in goal else "周长用长度单位。"
    if "π" in result:
        note += "保留 π，避免提前取近似值。"
    return (f"**答案：{result}**\n"
            f"1. 找关系：{goal} = {rule}。\n"
            f"2. 代入数据：{expression} = {result}。\n"
            f"3. 核对单位：{note}")
