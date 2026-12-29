"""Bounded, offline diagrams for complete questions. No expression evaluation."""
from dataclasses import dataclass
from fractions import Fraction as F
from html import escape
from functools import lru_cache
from math import lcm
import re

from . import rate_problems as rate


@dataclass(frozen=True)
class Plan:
    name: str
    answer: str
    steps: tuple[str, str, str]
    svg: str
    switch: str

    def board(self):
        return f"**答案：{self.answer}**\n" + "\n".join(
            f"{i}. {line}" for i, line in enumerate(self.steps, 1))

    def page(self, question):
        steps = "".join(
            f'<details {"open" if i == 1 else ""}><summary>{i}　{title}</summary>'
            f'<p>{escape(line)}</p></details>'
            for i, (title,line) in enumerate(zip(("找关系","算一算","核对结果"),self.steps),1))
        return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{{box-sizing:border-box}}body{{color:#183247;background:white;font:16px/1.55 system-ui;margin:0}}
main{{max-width:690px;margin:auto;padding:16px}}h2{{font-size:20px;margin:0;color:#12685e}}
p{{margin:6px 0 12px}}label,summary,input{{cursor:pointer}}input{{accent-color:#11685f}}
summary,label{{font-weight:600;color:#11685f}}details{{padding:9px 0;border-top:1px solid #dae5ea}}
svg{{display:block;width:100%;margin:10px 0;background:#f4f8fb;border-radius:14px}}
text{{font-size:20px;text-anchor:middle;fill:#183247;paint-order:stroke;stroke:#f4f8fb;stroke-width:4}}
path,line{{fill:none;stroke-linecap:round}}.reveal{{opacity:0}}#assist:checked~svg .reveal{{opacity:1}}
@media(prefers-reduced-motion:no-preference){{.reveal{{transition:opacity .25s}}}}
</style><main><h2>{self.name}</h2><p>{escape(question)}</p>
<input id="assist" type="checkbox"><label for="assist">{self.switch}</label>
<svg viewBox="0 0 600 320" role="img" aria-label="{escape(self.name)}">{self.svg}</svg>
{steps}</main></html>"""


BLUE = "#2064bb"
RED = "#bf5019"
TEAL = "#08786c"


def line(x,y,u,v,color="#72899a",width=2):
    return f'<line x1="{x:g}" y1="{y:g}" x2="{u:g}" y2="{v:g}" stroke="{color}" stroke-width="{width}"/>'


def label(x,y,text):
    return f'<text x="{x:g}" y="{y:g}">{escape(str(text))}</text>'


def dot(x,y,color=RED):
    return f'<circle cx="{x:g}" cy="{y:g}" r="6" fill="{color}"/>'


def reveal(content):
    return '<g class="reveal">'+content+'</g>'


def signed(x):
    return f"({x})" if x < 0 else str(x)


def graph(a,b,c,x,quadratic):
    # All numbers sent to SVG are bounded. The algebra uses exact rationals.
    def f(t):
        return a*t*t+b*t+c
    y=f(x)
    radius=max(3,abs(float(x))+2)
    cap=max(2,abs(float(y)),abs(f(-radius)),abs(f(radius)))
    def X(t): return 300+246*float(t)/radius
    def Y(t): return 154-110*float(t)/cap
    svg=line(32,154,570,154)+line(300,27,300,287)
    svg+=label(577,178,"x")+label(318,30,"y")+label(285,177,"O")
    svg+=label(54,179,f"{-radius:g}")
    svg+=label(546,179,f"{radius:g}")+label(258,50,f"{cap:g}")+label(252,272,f"{-cap:g}")
    svg+=line(54,149,54,159)+line(546,149,546,159)+line(295,44,305,44)+line(295,264,305,264)
    if quadratic:
        # Exact quadratic Bezier for a polynomial over [-radius, radius].
        control=2*f(0)-(f(-radius)+f(radius))/2
        svg+=f'<path d="M54 {Y(f(-radius)):g} Q300 {Y(control):g} 546 {Y(f(radius)):g}" stroke="{BLUE}" stroke-width="4"/>'
    else:
        svg+=line(54,Y(f(-radius)),546,Y(f(radius)),BLUE,4)
    px,py=X(x),Y(y)
    aux=line(px,32 if quadratic else 154,px,277 if quadratic else py,RED)+line(300,py,px,py,RED)
    point=f"({x}, {y})"
    svg+=reveal(f'<g stroke-dasharray="6 5">{aux}</g>'+dot(px,py)+label(300,310,("顶点 " if quadratic else "代入点 ")+point))
    if quadratic:
        return Plan("二次函数 · 顶点",point,(
            f"二次项系数 a = {a}，一次项系数 b = {b}。先求对称轴。",
            f"x = −b/(2a) = {x}。代回原式得 y = {a}×{signed(x)}² + {signed(b)}×{signed(x)} + {signed(c)} = {y}。",
            f"顶点是 {point}。它左右相距 1 的两点，函数值均为 {f(x+1)}。"),svg,"标出对称轴与顶点")
    return Plan("一次函数 · 求值",str(y),(
        f"直线的斜率是 {b}，与 y 轴交于 (0, {c})。",
        f"将 x = {x} 代入，y = {b} × {signed(x)} + {signed(c)} = {y}。",
        f"点 {point} 在直线上。横坐标增加 1，纵坐标变化 {b}，得到 {f(x+1)}。"),svg,"标出代入点和投影")


def distance(a,b):
    gap=abs(b-a)
    if not gap or max(abs(a),abs(b))>20 or gap>16:
        return None
    lo,hi=min(a,b,0)-1,max(a,b,0)+1
    def pos(n):return 42+516*(n-lo)/(hi-lo)
    svg=line(24,161,578,161)+line(566,154,578,161)+line(566,168,578,161)
    for n in range(lo,hi+1):
        svg+=line(pos(n),154,pos(n),168)
        if n in (a,b,0):
            baseline = 196 if n == a else 222 if n == b else 246
            svg+=label(pos(n),baseline,n)
    svg+=dot(pos(a),161,BLUE)+dot(pos(b),161,RED)
    svg+=label(pos(a),138,"A")+label(pos(b),138,"B")
    svg+=reveal(line(pos(a),83,pos(b),83,TEAL,5)+line(pos(a),79,pos(a),110,TEAL)+line(pos(b),79,pos(b),110,TEAL)
                +label((pos(a)+pos(b))/2,64,f"{gap} 个单位")+label(300,294,f"AB = {max(a,b)} − {signed(min(a,b))} = {gap}"))
    return Plan("数轴 · 两点距离",str(gap),(
        "先比较两个数，右边的数更大。距离等于大数减小数。",
        f"AB = {max(a,b)} − {signed(min(a,b))} = {gap}。",
        f"从 {min(a,b)} 向右走 {gap} 个单位，恰好到 {max(a,b)}。"),svg,"显示两点之间的跨度")


def fractions(a,b,op,c,d):
    den=lcm(b,d)
    if a>=b or c>=d or den>36:
        return None
    m,n=a*(den//b),c*(den//d)
    total=m+n if op=="+" else m-n
    if total<0 or total>den:
        return None
    def bar(y,num,div,color,name):
        w=420/div
        out=label(74,y+27,name)+f'<rect x="144" y="{y}" width="420" height="40" fill="#dce6ed"/>'
        out+=f'<rect x="144" y="{y}" width="{w*num}" height="40" fill="{color}"/>'
        return out+"".join(line(144+w*i,y,144+w*i,y+40,"white",1.5) for i in range(1,div))
    svg=bar(35,a,b,BLUE,f"{a}/{b}")+bar(113,c,d,RED,f"{c}/{d}")
    grid="".join(line(144+420*i/den,y,144+420*i/den,y+40,"white",1.5)
                 for i in range(1,den) for y in (35,113))
    ans=str(F(total,den))
    svg+=reveal(grid+label(300,201,f"{m}/{den} {op} {n}/{den} = {total}/{den}")+
                bar(235,total,den,TEAL,ans))
    return Plan("分数 · 通分计算",ans,(
        f"每条都表示同一个整体。将它们等分为 {den} 份，每一小格表示 1/{den}。",
        f"{a}/{b} {op} {c}/{d} = {m}/{den} {op} {n}/{den} = {total}/{den}。",
        f"结果占 {den} 格中的 {total} 格，最简结果为 {ans}。"),svg,"统一分格，显示计算结果")


def travel(text):
    parsed=rate.parse_rate(text)
    if not parsed or parsed[0] not in (rate._MEET,rate._CHASE):
        return None
    pattern,(d,a,b)=parsed
    chase=pattern is rate._CHASE
    speed=a-b if chase else a+b
    time=d/speed
    if any(v.denominator!=1 or v>999 for v in (a,b,d)) or max(a,b)>6*min(a,b):
        return None
    x=60+480*float((a-b)/a if chase else a/(a+b))
    end=540 if chase else x
    start=x if chase else 540
    if chase and start<122:
        return None
    svg=label(300,32,f"起始间距 {d} 千米")+line(60,68,start,68)+dot(60,68,BLUE)+dot(start,68)
    svg+=label(60,103,"甲")+label(start,103,"乙")
    svg+=label(300,147,f"甲 {a} 千米/小时 →")+label(300,222,f"乙 {b} 千米/小时 "+("→" if chase else "←"))
    svg+=reveal(line(60,166,end,166,BLUE,7)+line(start,242,end,242,RED,7)+line(end,162,end,264,TEAL)+
                dot(end,166,TEAL)+dot(end,242,TEAL)+label(300,299,f"{time} 小时后在绿线处相遇"))
    op="−" if chase else "+"
    return Plan("行程 · "+("同向追及" if chase else "相向而行"),f"{time} 小时",(
        f"两者同时出发。每小时缩短的间距为 {a} {op} {b} = {speed} 千米。",
        f"时间 = 起始间距 ÷ 每小时缩短的间距 = {d} ÷ {speed} = {time} 小时。",
        f"两段路程的{'差' if chase else '和'}为 {a*time} {op} {b*time} = {d} 千米。"),svg,"比较行程，显示相遇位置")



@lru_cache(maxsize=96)
def equation(a, b, c):
    value = F(c-b, a)
    term = {1:"x", -1:"−x"}.get(a, f"{a}x")
    change = f"两边同时{'减去' if b>0 else '加上'} {abs(b)}"
    svg = label(300,35,"等式两边做相同的运算")
    for y,left,right,color in [(85,term+f"{b:+}",c,BLUE),(180,term,c-b,TEAL)]:
        svg += label(160,y,left)+label(300,y,"=")+label(440,y,right)
        svg += line(90,y+13,230,y+13,color,4)+line(370,y+13,510,y+13,color,4)
    svg += label(300,137,change)
    svg += reveal(label(300,238,f"两边同时除以 {a}" if a!=1 else "左边已只剩 x")+
                  label(300,287,f"x = {value}"))
    divide = f"两边同时除以 {a}，得到 x = {value}。" if a!=1 else f"此时已得到 x = {value}。"
    return Plan("方程 · 保持等式成立",f"x = {value}",(
        f"{change}，消去左边的常数项，得到 {term} = {c-b}。",
        divide,
        f"代回原式，{a} × ({value}) {b:+} = {c}，与右边相等。"),
        svg,"显示下一步和解")


@lru_cache(maxsize=96)
def percent(amount, rate_value, mode):
    share = {"part":rate_value,"up":100+rate_value,"down":100-rate_value}[mode]
    answer = F(amount*share,100)
    width = 460/max(100,share)
    svg = label(300,35,f"原数 {amount} 对应 100%")
    svg += line(60,80,60+width*100,80,BLUE,20)
    svg += label(300,144,{"part":"取其中一部分","up":"在原数上增加","down":"从原数中减少"}[mode]+f" {rate_value}%")
    svg += line(60,190,60+width*min(100,share),190,TEAL,20)
    if mode!="part":
        start,end=sorted((100,share))
        svg += line(60+width*start,190,60+width*end,190,RED,20)
        svg += line(60+width*start,165,60+width*start,215)
    svg += reveal(label(300,248,f"绿色部分{'加橙色部分' if mode=='up' else ''}占原数的 {share}%")+
                  label(300,291,f"{amount} × {share}% = {answer}"))
    relation = {"part":f"取原数的 {share}%","up":f"100% + {rate_value}% = {share}%",
                "down":f"100% − {rate_value}% = {share}%"}[mode]
    return Plan("百分数 · 找准单位“1”",str(answer),(
        f"把 {amount} 看作单位“1”。{relation}。",
        f"{amount} × {share}/100 = {answer}。",
        f"反过来核对，{answer} ÷ {amount} = {share}%。"),svg.replace("<line ", '<line style="stroke-linecap:butt" '),"显示所求比例与结果")


def extra_plan(s):
    m = re.fullmatch(r"解(?:一元一次)?方程[:：]?(-?[1-9]?)x([+-][1-9][0-9]?)=(-?(?:0|[1-9][0-9]{0,2}))",s)
    if m:
        a = {"":1,"-":-1}.get(m[1]) or int(m[1])
        return equation(a,int(m[2]),int(m[3]))
    m = re.fullmatch(r"([1-9][0-9]{0,3})(的|增加|减少)([1-9][0-9]?)%(后)?是多少",s)
    if m and (m[2]=="的") == (m[4] is None):
        return percent(int(m[1]),int(m[3]),{"的":"part","增加":"up","减少":"down"}[m[2]])
    return None


def solve(text):
    if not isinstance(text,str) or not text or len(text)>150 or re.search(r"[0-9]\s+[0-9]",text):
        return None
    s=text.strip().replace(" ","").replace("−","-").replace("，",",").replace("²","^2")
    s=re.sub(r"[。?？]$","",s)
    k=r"(-?[1-9]?)"
    offset=r"([+-][0-9]{1,2})?"
    def coefficient(v):return {"":1,"-":-1}.get(v) or int(v)
    m=re.fullmatch(r"(?:已知)?一次函数y="+k+r"x"+offset+r",当x=(-?[0-9]{1,2})时,?(?:求y的值|求y|y是多少)",s)
    if m and abs(int(m[3]))<=15:
        return graph(0,coefficient(m[1]),int(m[2] or 0),int(m[3]),False)
    m=re.fullmatch(r"(?:求|已知)?二次函数y="+k+r"x\^2(?:([+-][1-9]?)x)?"+offset+r"(?:,求|的)顶点(?:坐标)?",s)
    if m:
        a=coefficient(m[1])
        b=1 if m[2]=="+" else coefficient(m[2]) if m[2] else 0
        return graph(a,b,int(m[3] or 0),F(-b,2*a),True)
    m=re.fullmatch(r"数轴上(?:的)?(?:两点|点)?A\((-?[0-9]{1,2})\)(?:和|、|,)(?:点)?B\((-?[0-9]{1,2})\),求(?:两点间的距离|AB的长度|AB)",s.replace("（","(").replace("）",")"))
    if m:return distance(int(m[1]),int(m[2]))
    m=re.fullmatch(r"(?:计算|求)(?:：|:)?([1-9][0-9]?)/([1-9][0-9]?)([+-])([1-9][0-9]?)/([1-9][0-9]?)",s)
    if m:return fractions(int(m[1]),int(m[2]),m[3],int(m[4]),int(m[5]))
    return extra_plan(s) or travel(text)
