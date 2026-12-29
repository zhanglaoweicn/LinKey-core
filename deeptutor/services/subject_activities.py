"""Small offline activities, isolated from the source problem and student data."""
import re
import json


def activity(title, heading, blocks):
    if any(b.get("type") == "geometry" for b in blocks):
        if "三角形中位线" in heading or ("三角形中位线" in title and "中位线" in heading):
            return _page("三角形中位线", _MIDLINE)
        topic = heading if "面积" in heading else title
        if re.search(r"(?<![半椭扇])圆的?面积", topic) and "圆环" not in topic:
            return _page("圆面积 · 扇形重排", _CIRCLE)
        for text in (heading, title):
            shapes = [x for x in ("平行四边形", "三角形", "梯形") if x in text]
            if shapes:
                if len(shapes) == 1 and "面积" in heading + title:
                    if shapes[0] == "平行四边形":
                        return _page("平行四边形剪拼", _AREA)
                    return _page(shapes[0] + "面积推导", _DOUBLE.replace(
                        "__TOP__", "0" if shapes[0] == "三角形" else "3"))
                break
    for block in blocks:
        if block.get("type") == "labeled":
            names = {part.get("label") for part in block.get("parts", [])}
            if {"细胞核", "线粒体"} <= names and "动物细胞" in title + heading:
                return _page("动物细胞 · 结构与功能", _CELL)
        if block.get("type") != "chemEq":
            continue
        def formulas(key):
            return sorted(re.sub(r"^\d+", "", "".join(s.split()).replace("₂", "2").replace("₃", "3"))
                          for s in block.get(key, []))
        if formulas("left") == ["H2", "O2"] and formulas("right") == ["H2O"]:
            return _page("配平与原子守恒", _BALANCE)
        if formulas("left") == ["H2", "N2"] and formulas("right") == ["NH3"]:
            return _page("氮与氢的原子守恒", _BALANCE.replace("const ammonia=false", "const ammonia=true")
                         .replace("氢、氧", "氢、氮").replace("氧原子", "氮原子"))
        lab = balance_demo(block)
        if lab:
            return _page("原子守恒 · 系数实验", _COUNT.replace("__DATA__", json.dumps(lab)))
    return ""


def balance_demo(block):
    # A curated set prevents a syntactically plausible but invalid reaction becoming a lesson.
    if block.get("type") != "chemEq":
        return None
    left, right = block.get("left") or [], block.get("right") or []
    terms = [re.sub(r"^\d+", "", "".join(t.split()).translate(
        str.maketrans("₀₁₂₃₄₅₆₇₈₉","0123456789"))) for t in [*left,*right]]
    allowed = [
        (["Mg","O2"],["MgO"]), (["Fe","O2"],["Fe3O4"]),
        (["CH4","O2"],["CO2","H2O"]), (["CaCO3"],["CO2","CaO"]),
        (["CO","O2"],["CO2"]), (["C","O2"],["CO2"]),
        (["Cu","O2"],["CuO"]), (["H2O2"],["H2O","O2"]),
    ]
    if not any(sorted(terms[:len(left)])==sorted(a) and sorted(terms[len(left):])==sorted(b)
               for a,b in allowed):
        return None
    atoms = [{key:int(n or 1) for key,n in re.findall(r"([A-Z][a-z]?)(\d*)",t)} for t in terms]
    return {"terms":terms,"atoms":atoms,"cut":len(left)}


_COUNT = r"""
<div id="terms" style="display:flex;flex-wrap:wrap;align-items:center;gap:8px"></div>
<div id="bars"></div><p>只调整系数，化学式下标不能改。</p>
<button class="primary" id="check">核对原子数</button><output aria-live="polite" id="message"></output>
<script>
const {terms,atoms,cut}=__DATA__,by=id=>document.getElementById(id);
const keys=[...new Set(atoms.flatMap(a=>Object.keys(a)))];
let tries=0;
const inputs=terms.map((term,i)=>{
 const label=document.createElement('label'),sel=document.createElement('select');
 sel.setAttribute('aria-label',term+' 系数');
 for(let k=1;k<=12;k++)sel.add(new Option(k,k));
 label.append(sel,term);
 by('terms').append(i===cut?'→':i?'+':'',label);
 sel.onchange=()=>draw(false);return sel;
});
function draw(check){
 const c=inputs.map(el=>Number(el.value));
 by('bars').replaceChildren();
 let issue='';
 for(const key of keys){
  const sum=left=>atoms.reduce((total,a,i)=>total+((i<cut)===left?(a[key]||0)*c[i]:0),0);
  const l=sum(true),r=sum(false),row=document.createElement('section');
  for(const x of [l,r]){
   const bar=document.createElement('progress');bar.max=Math.max(l,r);bar.value=x;
   bar.style.cssText='width:34%;accent-color:#00766c';
   if(row.childNodes.length)row.append(key+'  '+l+(l===r?' = ':' ≠ ')+r);
   row.append(bar);
  }
  by('bars').append(row);
  if(!issue&&l!==r)issue=key+' 原子在'+(l<r?'左':'右')+'侧少 '+Math.abs(l-r)+' 个。';
 }
 const gcd=(a,b)=>b?gcd(b,a%b):a;
 by('message').textContent=!check?'先预测哪种元素数量不同，再调整系数。':issue?
 issue+(++tries>1?'先把每个下标乘前面的系数，再按元素求和。':''):c.reduce(gcd)>1?
 '原子守恒，系数还可同时约分。':'配平正确。改变一个系数，看看哪些元素失去平衡。';
}
by('check').onclick=()=>draw(true);
by('reset').onclick=()=>{tries=0;inputs.forEach(el=>el.value='1');draw(false)};
draw(false);
</script>"""



def _page(title, body):
    return """<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}body{margin:0;padding:12px;background:#f3f8f6;color:#183c46;font:14px/1.55 system-ui}
header,label,section{display:flex;align-items:center;justify-content:space-between;gap:8px}
strong{font-size:18px}small{color:#47666c}p{margin:8px 0}
svg{display:block;width:100%;height:200px;background:white;border-radius:12px}
text{font:600 16px system-ui;fill:#184152;text-anchor:middle}
input{flex:1;min-width:60px;accent-color:#00736a}label{margin:8px 0}
button,select{font:inherit;color:#155656;border:1px solid #aacbc5;border-radius:8px;background:white;padding:5px 8px}
button{cursor:pointer}button.primary{background:#00685d;color:white}
output{display:block;background:#deefe8;color:#00574f;border-radius:8px;padding:9px;margin-top:8px}
</style><header><strong>""" + title + """</strong><button id="reset">重置</button></header>
<small>独立示例 · 可调整参数</small>""" + body + "</html>"


_AREA = """
<p>沿虚线剪开，把左侧三角形平移到右边。预测一下，面积会变吗？</p>
<svg viewBox="0 0 460 250" role="img" aria-label="平行四边形沿高剪拼成长方形">
<path id="outline" fill="none" stroke="#809895" stroke-dasharray="6 5"/>
<path id="fixed" fill="#b4e6dc" stroke="#006d62" stroke-width="2"/>
<path id="piece" fill="#f5b975" fill-opacity=".88" stroke="#b55723" stroke-width="2"/>
<path id="cut" stroke="#344863" stroke-width="2" stroke-dasharray="5 4"/>
<text id="height"></text><text id="base" y="237"></text></svg>
<label>底 <input id="b" type="range" min="4" max="8" value="6"><span id="bv"></span></label>
<label>高 <input id="h" type="range" min="2" max="5" value="4"><span id="hv"></span></label>
<label>平移 <input id="slide" type="range" min="0" max="100" value="0"><button class="primary" id="join">拼成长方形</button></label>
<output id="answer" aria-live="polite"></output>
<script>
const $=id=>document.getElementById(id);
function draw(){
 const b=+$('b').value,h=+$('h').value,p=+$('slide').value,w=b*36,y=211-h*36;
 $('bv').textContent=b+' cm';$('hv').textContent=h+' cm';
 $('fixed').setAttribute('d','M120 '+y+'h'+w+'L'+(48+w)+' 211H120Z');
 $('piece').setAttribute('d','M120 '+y+'V211H48Z');
 $('piece').setAttribute('transform','translate('+(p*w/100)+' 0)');
 $('outline').setAttribute('d','M120 '+y+'h'+w+'L'+(48+w)+' 211H48Z');
 $('cut').setAttribute('d','M120 '+y+'V211');
 $('height').setAttribute('x',155);$('height').setAttribute('y',(y+211)/2);$('height').textContent=h+' cm';
 $('base').setAttribute('x',(p===100?120:48)+w/2);$('base').textContent=b+' cm';
 $('answer').textContent=p===100?'只平移，没有增减。长方形的长是原底，宽是原高。面积 = '+b+' × '+h+' = '+b*h+' cm²。':'拖动平移滑块，观察橙色三角形如何补齐右侧。';
 $('join').textContent=p===100?'还原':'拼成长方形';
}
let timer;
$('reset').onclick=()=>{clearInterval(timer);for(const id of ['b','h','slide'])$(id).value=$(id).defaultValue;draw()};
document.oninput=()=>{clearInterval(timer);draw()};
$('join').onclick=()=>{
 clearInterval(timer);
 if(+$('slide').value===100){$('slide').value=0;draw();return}
 timer=setInterval(()=>{$('slide').value=+$('slide').value+2;draw();if(+$('slide').value===100)clearInterval(timer)},20);
};
draw();
</script>"""


_BALANCE = """
<p>只改系数，不能改下标。让两边的氢、氧原子数分别相等。</p>
<section id="coeff"></section>
<svg viewBox="0 0 440 220" role="img" aria-label="左右两侧的分子与原子数量">
<text x="105" y="23">反应物</text><text x="330" y="23">生成物</text>
<path d="M220 10V210" stroke="#d4e3df"/><g id="atoms"></g></svg>
<small>蓝色为氢原子，橙色为氧原子。示意图只表示组成和数量。</small>
<output id="answer" aria-live="polite"></output>
<script>
const $=id=>document.getElementById(id);
const ammonia=false;
const inputs=(ammonia?['H₂','N₂','NH₃']:['H₂','O₂','H₂O']).map((name,i)=>{
 const label=document.createElement('label'),s=document.createElement('select');
 s.setAttribute('aria-label',name+' 系数');
 for(let n=1;n<=4;n++)s.add(new Option(n,n));
 if(i)$('coeff').append(i===1?'+':'→');
 label.append(s,name);$('coeff').append(label);s.onchange=draw;return s;
});
$('reset').onclick=()=>{inputs.forEach(s=>s.value=1);draw()};
function draw(){
 const [a,b,c]=inputs.map(s=>+s.value);
 $('atoms').replaceChildren();
 function atom(x,y,o){
  const dot=document.createElementNS('http://www.w3.org/2000/svg','circle');
  for(const [k,v] of Object.entries({cx:x,cy:y,r:o?11:8,fill:o?'#d56836':'#247ab1'}))dot.setAttribute(k,v);
  $('atoms').append(dot);
 }
 for(let i=0;i<a;i++){const x=31+i*50;atom(x-8,65);atom(x+8,65)}
 for(let i=0;i<b;i++){const x=31+i*50;atom(x-11,155,true);atom(x+11,155,true)}
 for(let i=0;i<c;i++){const x=278+103*(i%2),y=60+90*Math.floor(i/2);atom(x,y,true);atom(x-15,y+12);atom(x+15,y+12);if(ammonia)atom(x,y-19)}
 if(ammonia){
  const msg=2*a!==3*c?'比较两边的氢原子数。':2*b!==c?'再检查氮原子数。':'配平成功！按图中顺序，系数比为 3 ∶ 1 ∶ 2。';
  $('answer').textContent='左 / 右　氢 '+2*a+' / '+3*c+'　氮 '+2*b+' / '+c+'。'+msg;
  return;
 }
 const msg=a!==c?'氢原子数不同，比较氢气和水的系数。':2*b!==c?'氧原子数不同，注意每个氧气分子含两个氧原子。':b!==1?'两侧守恒，请化成最简整数比。':'配平成功！系数比 2 ∶ 1 ∶ 2，原子重新组合，总数不变。';
 $('answer').textContent='左 / 右　氢 '+2*a+' / '+2*c+'　氧 '+2*b+' / '+c+'。'+msg;
}
draw();
</script>"""

_DOUBLE = """
<p>复制一个完全相同的图形，绕右侧斜边中点转半圈。为什么面积要除以 2？</p>
<svg viewBox="0 0 460 250" role="img" aria-label="两个全等图形拼成平行四边形">
<path id="shape" fill="#afe2da" stroke="#13685e" stroke-width="2"/>
<path id="copy" fill="#ffc47e" fill-opacity=".75" stroke="#ad532c" stroke-width="2"/>
<path id="height" stroke="#2d5264" stroke-dasharray="5 4" stroke-width="2"/>
<text id="measure" x="230" y="238"></text></svg>
<label>下底<input id="b" type="range" min="5" max="8" value="6"><span id="bv"></span></label>
<label id="upper">上底<input id="a" type="range" min="0" max="4" value="__TOP__"><span id="av"></span></label>
<label>高<input id="h" type="range" min="2" max="5" value="4"><span id="hv"></span></label>
<button id="join" class="primary">旋转拼合</button>
<output id="answer"></output>
<script>
const $=id=>document.getElementById(id);
if(!__TOP__){$('upper').style.display='none';$('b').parentElement.firstChild.data='底'}
else $('a').min=1;
let joined=false;
function draw(){
 const [a,b,h]=['a','b','h'].map(k=>{const n=+$(k).value;$(k+'v').textContent=n+' cm';return n});
 const y=204-h*26,d='M40 204h'+b*26+'L'+(92+a*26)+' '+y+'H92Z';
 $('shape').setAttribute('d',d);$('copy').setAttribute('d',d);
 $('height').setAttribute('d','M92 204V'+y);
 const copy=$('copy');
 copy.style.transformOrigin=(66+13*(a+b))+'px '+(204-13*h)+'px';
 copy.style.transform=joined?'rotate(180deg)':'rotate(0deg)';
 copy.style.opacity=joined?1:0;
 $('measure').textContent=joined?'拼合后底长 '+(a+b)+' cm':'高 '+h+' cm';
 $('join').textContent=joined?'还原':'旋转拼合';
 $('answer').textContent=joined?'每块面积 = '+(a?'('+a+' + '+b+')':b)+' × '+h+' ÷ 2 = '+(a+b)*h/2+' cm²。':'先预测拼合后的底长，再旋转验证。';
}
$('join').onclick=()=>{$('copy').style.transition='transform .85s ease,opacity .25s';joined=!joined;draw()};
document.oninput=()=>{$('copy').style.transition='none';draw()};
$('reset').onclick=()=>{for(const e of document.querySelectorAll('input'))e.value=e.defaultValue;joined=false;document.oninput()};
draw();
</script>"""


_CELL = """
<p>先找一找，哪种结构储存着主要的遗传信息？哪种结构是有氧呼吸的主要场所？</p>
<svg viewBox="0 0 440 230" role="img" aria-label="动物细胞简图，紫色细胞核和橙色线粒体">
<ellipse cx="220" cy="115" rx="192" ry="102" fill="#d8f1ea" stroke="#23746d" stroke-width="3"/>
<g id="nucleus"><circle cx="149" cy="110" r="61" fill="#c2b7ed" stroke="#6c55ae" stroke-width="4"/>
<circle cx="158" cy="102" r="19" fill="#705aba"/></g>
<g id="mito" transform="rotate(-20 300 120)" stroke="#b86029" stroke-width="4">
<rect x="244" y="90" width="112" height="60" rx="30" fill="#ffdaad"/>
<path d="M257 120q10 -40 20 0t20 0t20 0t22 0" fill="none"/></g></svg>
<section><button id="n">观察细胞核</button><button id="m">观察线粒体</button></section>
<output id="answer">点击结构名称，比较形态和功能。</output>
<small>简化示意，仅突出两种结构，数量和大小不代表真实比例。</small>
<script>
const $=id=>document.getElementById(id);
function focusPart(key){
 for(const id of ['nucleus','mito'])$(id).style.opacity=!key||id===key?1:.22;
 $('answer').textContent=key==='nucleus'?'紫色的细胞核储存着主要的遗传信息。':key==='mito'?'橙色的线粒体是有氧呼吸的主要场所。内膜向内折叠形成嵴。':'点击结构名称，比较形态和功能。';
}
$('n').onclick=()=>focusPart('nucleus');$('m').onclick=()=>focusPart('mito');$('reset').onclick=()=>focusPart('');
</script>"""


_CIRCLE = """
<p>把等分的扇形交错排列。份数越来越多时，弯曲的边接近什么形状？</p>
<svg viewBox="0 0 460 225" role="img" aria-label="圆等分成扇形并交错排列">
<g id="sectors" stroke="#fff" stroke-width=".7"></g>
<text x="90" y="203">半径 r</text><text x="328" y="203">底趋近 πr，高趋近 r</text>
</svg>
<label>等分份数<select id="count"><option>8</option><option>16</option><option>32</option><option>64</option></select></label>
<label>半径<input type="range" id="radius" min="1" max="8" value="3"><span id="rv"></span></label>
<output id="answer"></output><small>图按固定显示比例展示等分，有限份拼成的图形仍有弧边。</small>
<script>
const $=id=>document.getElementById(id);
function draw(){
 const n=+$('count').value,r=+$('radius').value,R=54,a=Math.PI/n,x=R*Math.sin(a),h=R*Math.cos(a);
 $('sectors').replaceChildren();
 function sector(i,px,py,angle){
  const p=document.createElementNS('http://www.w3.org/2000/svg','path');
  p.setAttribute('d','M0 0L'+(-x)+' '+(-h)+'A54 54 0 0 1 '+x+' '+(-h)+'Z');
  p.setAttribute('transform','translate('+px+' '+py+') rotate('+angle+')');
  p.setAttribute('fill',i%2?'#dc8745':'#087c74');$('sectors').append(p);
 }
 for(let i=0;i<n;i++){
  sector(i,90,100,i*360/n);
  sector(i,328+(i-(n-1)/2)*x,100+(i%2?-h:h)/2,i%2?180:0);
 }
 $('rv').textContent=r+' cm';
 $('answer').textContent='圆周长的一半为 πr，所以面积 = πr × r = '+r*r+'π cm² ≈ '+(Math.PI*r*r).toFixed(2)+' cm²。';
}
$('count').onchange=$('radius').oninput=draw;
$('reset').onclick=()=>{$('count').value=8;$('radius').value=3;draw()};
draw();
</script>"""


def function_controls(plot):
    """Only explicit polynomials. Never infer a curve from a handful of points."""
    from deeptutor.visualizers.function_lab import validate_function_lab_payload
    series = plot.get("series") or []
    if len(series) != 1:
        return None
    expr = str(series[0].get("expression") or "").replace(" ", "").replace("**", "^")
    number = r"(?:\d+(?:\.\d+)?|\.\d+)"
    term = re.compile(rf"([+-]?)(?:({number})\*?)?x(\^2)?|([+-]?{number})")
    values = {}
    pos = 0
    while pos < len(expr):
        if pos and expr[pos] not in "+-":
            return None
        hit = term.match(expr, pos)
        if not hit:
            return None
        sign, coefficient, square, constant = hit.groups()
        key = "c" if constant else "a" if square else "b"
        if key in values:
            return None
        value = float(constant) if constant else float(coefficient or 1) * (-1 if sign == "-" else 1)
        if not -6 <= value <= 6 or round(value, 2) != value:
            return None
        values[key] = value
        pos = hit.end()
    if not (values.get("a") or values.get("b")):
        return None
    quad = bool(values.get("a"))
    if not quad:
        values["k"] = values["b"]
    parameters = []
    for key in ("abc" if quad else "kc"):
        v = values.get(key, 0.0)
        parameters.append(dict(name=key, value=v, min=-6, max=6,
                               step=0.5 if (2*v).is_integer() else 0.01))
    ok, data, _ = validate_function_lab_payload(json.dumps(dict(
        kind="function-lab", expression="a*x^2+b*x+c" if quad else "k*x+c",
        parameters=parameters, xRange=[-5, 5], yRange=[-8, 8])))
    return data if ok else None


def picture_controls(block):
    """Only already embedded raster art, never external links or markup."""
    base = block.get("base") or {}
    src = base.get("src")
    if not isinstance(src, str) or not src.startswith(("data:image/png;base64,",
            "data:image/jpeg;base64,", "data:image/webp;base64,")):
        return None
    body = block.get("body") or {}
    crop = base.get("crop") or dict(x=0, y=0, w=1, h=1)
    parts = []
    try:
        for part in block["parts"]:
            x, y = part["at"]
            u = (x - body["x"]) / body["w"]
            v = (y - body["y"]) / body["h"]
            if 0 <= u <= 1 and 0 <= v <= 1:
                parts.append(dict(label=part["label"], u=u, v=v))
        for key, size in [("x", "w"), ("y", "h")]:
            if not 0 <= crop[key] < crop[key] + crop[size] <= 1.000001:
                return None
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    if parts:
        return dict(src=src, crop=crop, parts=parts)


_MIDLINE = """
<p>在 AB、AC 上分别取中点 D、E。改变三角形的形状，观察 DE 和 BC 的关系。</p>
<svg viewBox="0 0 440 240" role="img" aria-label="三角形的中位线 DE 与底边 BC">
<path id="triangle" stroke="#176c62" stroke-width="3" fill="#dbf3ed"/>
<path id="mid" stroke="#b94918" stroke-width="5"/>
<text id="A"></text><text id="D"></text><text id="E"></text>
<text x="44" y="229">B</text><text id="C"></text></svg>
<label>顶点横移<input id="x" type="range" min="75" max="360" value="175"></label>
<label>底边长度<input id="b" type="range" min="4" max="10" value="8"></label>
<output id="read"></output>
<button id="proof" class="primary">查看推理</button>
<p hidden id="why">因为 D、E 是中点，AD/AB = AE/AC = 1/2，且夹角 A 相同，所以 △ADE ∽ △ABC。由对应边成比例，DE = BC/2；由对应角相等，DE ∥ BC。</p>
<script>
const $=id=>document.getElementById(id);
function draw(){
 const x=+$('x').value,b=+$('b').value,c=44+34*b;
 $('triangle').setAttribute('d','M44 204L'+x+' 34L'+c+' 204Z');
 $('mid').setAttribute('d','M'+((x+44)/2)+' 119h'+17*b);
 for(const [id,px,py] of [['A',x,24],['D',(x+44)/2-14,119],['E',(x+c)/2+14,119],['C',c,229]]){
   $(id).setAttribute('x',px);$(id).setAttribute('y',py);$(id).textContent=id;
 }
 $('read').textContent='BC = '+b+' cm　DE = '+b/2+' cm　DE / BC = 1/2';
}
$('proof').onclick=()=>{$('why').hidden=!$('why').hidden;$('proof').textContent=$('why').hidden?'查看推理':'收起推理'};
$('reset').onclick=()=>{$('x').value=175;$('b').value=8;if(!$('why').hidden)$('proof').click();draw()};
document.oninput=draw;draw();
</script>"""
