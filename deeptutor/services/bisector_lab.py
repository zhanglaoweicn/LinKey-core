"""Offline perpendicular-bisector construction shared by chat and study board."""
import json
import math
import re

_POINT = re.compile(r"([AB])\s*[(（]\s*([+-]?\d{1,4})\s*[,，]\s*([+-]?\d{1,4})\s*[)）]")


def endpoints(text):
    matches = _POINT.findall(text.replace("−", "-"))
    if len(matches) != 2 or {m[0] for m in matches} != {"A", "B"}:
        return None
    points = {k: [int(x), int(y)] for k, x, y in matches}
    return [points["A"], points["B"]] if points["A"] != points["B"] else None


def from_question(text):
    """Only shortcut standalone AB tasks. Leave composite questions to the tutor."""
    if len(text) > 140 or not re.search("垂直平分线|中垂线", text):
        return None
    rest = _POINT.sub("", text.replace("−", "-")).replace("AB", "").replace("BA", "")
    rest = re.sub(r"垂直平分线|中垂线|坐标系|坐标|已知|线段|两点|端点|平面|直角|直线|作图|动态|演示|画图讲|画图|讲解|过程|步骤|怎么|如何|请|帮我|求出|求|画出|作出|作|画|点|和|与|及|并|的|方程|为|过|连结|连接|在|上|是|什么|[，,。？?：:、；;\s]", "", rest)
    if rest:
        return None
    pair = endpoints(text)
    return render(pair) if pair else None


def for_board(title, heading, block):
    if not re.search("垂直平分线|中垂线", title + heading) or re.search("变式|练习|自测", heading):
        return None
    if block.get("type") != "geometry" or not any(
        {s.get("from"), s.get("to")} == {"A","B"} for s in block.get("segments", [])
    ):
        return None
    labels = [str(p.get("label", "")) for p in block.get("points", [])
              if p.get("id") in ("A", "B") and str(p.get("label", "")).strip().startswith(p["id"])]
    pair = endpoints(" ".join(labels))
    return render(pair) if pair else None


def render(pair):
    (x, y), (u, v) = pair
    a, b, c = 2*(u-x), 2*(v-y), x*x+y*y-u*u-v*v
    divisor = math.gcd(a,b,c) * (-1 if (a or b) < 0 else 1)
    terms = []
    for val, symbol in zip((a,b,c), ("x","y","")):
        k = val // divisor
        if k:
            sign = " − " if k < 0 else (" + " if terms else "")
            terms.append(sign + ("" if symbol and abs(k)==1 else str(abs(k))) + symbol)
    def square(axis, value):
        if not value:
            return axis + "²"
        return f"({axis} {'−' if value > 0 else '+'} {abs(value)})²"

    distances = f"{square('x',x)} + {square('y',y)} = {square('x',u)} + {square('y',v)}"
    return (_PAGE.replace("__PAIR__", json.dumps(pair))
            .replace("__SQUARES__", distances).replace("__EQ__", "".join(terms)+" = 0"))


_PAGE = r"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>垂直平分线 · 动态作图</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#173846;background:#fbfdfc;font:15px/1.55 system-ui,sans-serif}
main{max-width:740px;margin:auto;padding:14px}header,nav,.row{display:flex;gap:8px;align-items:center;justify-content:space-between;flex-wrap:wrap}
h2{font-size:19px;margin:0}small{color:#47616c}svg{display:block;width:100%;height:min(48vh,340px);min-height:180px;background:radial-gradient(#d7e5e4 1px,transparent 1px) 0 0/18px 18px;border:1px solid #d6e6e3;border-radius:14px;margin:10px 0;touch-action:none}
text{font:bold 18px system-ui;paint-order:stroke;stroke:white;stroke-width:5;fill:#143748}
p{margin:6px 0}#note{padding:10px 12px;background:#e8f5f1;border-radius:10px;min-height:3.8em}
#measure{color:#00665e;font-variant-numeric:tabular-nums}input{accent-color:#00766b;width:100%;margin:8px 0}
nav{justify-content:flex-start;margin-top:10px}button{font:inherit;padding:6px 13px;color:#174250;border:1px solid #c2d8d7;border-radius:9px;background:white;cursor:pointer}
button:disabled{opacity:.4;cursor:default}#play{background:#00695e;color:white}#reset{margin-left:auto}
[hidden]{display:none!important}#eq{font-size:18px;color:#924418}
@media(max-height:650px){main{padding:6px}svg{height:clamp(165px,calc(100vh - 340px),280px);margin:5px 0}#note{min-height:0;padding:6px 8px}nav{margin:5px 0}#eq{font-size:15px}}
@media(max-width:440px){main{padding:6px}button{font-size:13px;padding:5px 8px}body{font-size:13px}nav{gap:5px}h2{font-size:16px}svg{height:190px}}
</style></head><body><main>
<header><h2 id="heading"></h2><small id="count"></small></header>
<p id="given"></p>
<svg id="plot" viewBox="0 0 510 346" role="img" aria-label="线段 AB 的垂直平分线作图与动点实验"></svg>
<div id="explore" hidden><div class="row"><b id="measure"></b><small>拖动 P 或滑块</small></div>
<input type="range" id="position" min="-130" max="130" value="104" aria-label="移动中垂线上的点 P"></div>
<p id="note" aria-live="polite"></p><div id="eq" hidden><div>__SQUARES__</div><strong>⇒　__EQ__</strong></div>
<nav><button id="play">播放</button><button id="prev">上一步</button><button id="next">下一步</button><button id="reset">重置</button></nav>
</main><script>
(()=>{
const $=id=>document.getElementById(id),svg=$('plot'),slider=$('position');
const [A,B]=__PAIR__,dx=B[0]-A[0],dy=B[1]-A[1],length=Math.hypot(dx,dy);
const M=[A[0]+dx/2,A[1]+dy/2],ux=dx/length,uy=-dy/length;
const xy=(s,t)=>[255+ux*s+uy*t,173+uy*s-ux*t];
const stages=['观察线段','以 A 为圆心画弧','以 B 为圆心画弧','连接两个交点','验证等距性质','写出直线方程'];
const notes=['想一想，哪些点到 A、B 的距离相同？','取大于 AB 一半的半径，用圆规从 A 向 B 的方向画弧。','保持圆规开口不变，再从 B 画弧。两个交点都到 A、B 等距。','连接两弧的交点，得到垂直平分线。它垂直于 AB，并经过中点 M。','观察 P 移动时两段长度的变化。P 到两个端点的距离始终相等。','设 P(x, y)，代入 PA² = PB²。展开后，两边的 x² 和 y² 分别抵消。'];
let step=0,timer=null;
$('given').textContent='A('+A.join(', ')+')　 B('+B.join(', ')+')';
function add(tag,attrs,label){
 const el=document.createElementNS('http://www.w3.org/2000/svg',tag);
 for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
 if(label)el.textContent=label;
 svg.append(el);return el;
}
function line(p,q,color,width=2,dash=''){
 return add('line',{x1:p[0],y1:p[1],x2:q[0],y2:q[1],stroke:color,'stroke-width':width,'stroke-dasharray':dash});
}
function dot(p,name,color='#164b65',shift=0){
 const circle=add('circle',{cx:p[0],cy:p[1],r:name==='P'?8:5,fill:color,stroke:'white','stroke-width':2});
 if(name)add('text',{x:p[0]+(shift||12),y:p[1]+(p[1]<34?24:-10)},name);
 return circle;
}
function draw(animate=false){
 svg.replaceChildren();
 const a=xy(-90,0),b=xy(90,0),m=xy(0,0),h=Math.sqrt(125**2-90**2);
 line(a,b,'#174d68',3);
 for(const side of [-1,1]){
  if(step<(side<0?1:2)||step>=4)continue;
  const points=Array.from({length:81},(_,i)=>{const angle=(i-40)*.026;return xy(side*(90-125*Math.cos(angle)),125*Math.sin(angle)).join(',')});
  const arc=add('polyline',{points:points.join(' '),fill:'none',stroke:side<0?'#087a6d':'#c75b29','stroke-width':2.5});
  if(animate&&step===(side<0?1:2)&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
   arc.setAttribute('stroke-dasharray','270');arc.animate([{strokeDashoffset:270},{strokeDashoffset:0}],{duration:950});
  }
 }
 if(step>=3){
  const axis=line(xy(0,-146),xy(0,146),'#087a6d',3);
  if(step===3&&animate&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
   axis.setAttribute('stroke-dasharray','300');axis.animate([{strokeDashoffset:300},{strokeDashoffset:0}],{duration:780});
  }
  add('polyline',{points:[[0,-13],[13,-13],[13,0]].map(v=>xy(...v).join(',')).join(' '),stroke:'#0d554e','stroke-width':2,fill:'none'});
  for(const s of [-45,45])line(xy(s,-6),xy(s,6),'#174d68',2);
  dot(m,'M','#087a6d',-25);
 }
 if(step===2||step===3)for(const v of [-h,h]){
  const hit=dot(xy(0,v),'','#bf5726');
  if(step===2&&animate&&!matchMedia('(prefers-reduced-motion: reduce)').matches)
    hit.animate([{opacity:0},{opacity:1}],{duration:160,delay:930,fill:'backwards'});
 }
 if(step>=4){
  const t=Number(slider.value),p=xy(0,t);
  line(p,a,'#b35425',2.5,'6 4');line(p,b,'#b35425',2.5,'6 4');
  const pa=Math.hypot(p[0]-a[0],p[1]-a[1])*length/180,pb=Math.hypot(p[0]-b[0],p[1]-b[1])*length/180;
  const marker=dot(p,'P','#b35425');marker.id='pointP';
  $('measure').textContent='PA ≈ '+pa.toFixed(2)+'　PB ≈ '+pb.toFixed(2);
 }
 dot(a,'A');dot(b,'B');
}
function pause(){clearInterval(timer);timer=null;$('play').textContent=step===5?'重播':'播放'}
function show(n){
 step=n;$('heading').textContent=stages[n];$('count').textContent=(n+1)+' / 6';
 $('prev').disabled=n===0;$('next').disabled=n===5;$('explore').hidden=n!==4;$('eq').hidden=n!==5;
 $('note').textContent=notes[n]+(n===3?' M('+M.join(', ')+')':'');
 svg.style.cursor=n===4?'grab':'default';draw(true);if(n===5)pause();
}
$('play').onclick=()=>{if(timer){pause();return}if(step===5)show(0);$('play').textContent='暂停';timer=setInterval(()=>show(step+1),3500)};
$('prev').onclick=()=>{show(step-1);pause()};
$('next').onclick=()=>{pause();show(step+1)};
$('reset').onclick=()=>{slider.value=104;show(0);pause()};
slider.oninput=()=>{pause();draw()};
function move(e){
 const q=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
 slider.value=Math.round((q.x-255)*uy-(q.y-173)*ux);draw();
}
svg.onpointerdown=e=>{if(step===4){pause();svg.setPointerCapture(e.pointerId);move(e)}};
svg.onpointermove=e=>{if(svg.hasPointerCapture(e.pointerId)&&step===4)move(e)};
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause()});
show(0);
})();
</script></body></html>"""
