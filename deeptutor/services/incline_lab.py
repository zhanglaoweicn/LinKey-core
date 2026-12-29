"""Local, fixed inclined plane. No model text is embedded in the document."""
import json
import math
import re


_STATIC = r"(?:最大静摩擦系数|静摩擦系数|μ[sₛ])"
_KINETIC = r"(?:滑动摩擦系数|动摩擦因数|动摩擦系数|μ[kₖ])"
_NUMBER = r"(?:为|是|=)?(\d+(?:\.\d+)?)(?![\d.])"


def _rough(text):
    # Only model release from rest when both material constants are explicit.
    if "粗糙" not in text or not re.search("从静止|由静止", text) or re.search(
        "光滑|忽略摩擦|无摩擦|不计摩擦|初速度|上滑|匀速|已经|正在|始终|恰好(?!平衡)", text
    ):
        return None
    rest = re.sub(r"\s+", "", text).replace("＝", "=")
    pair = []
    for name in (_STATIC, _KINETIC):
        matches = list(re.finditer(name + _NUMBER, rest))
        if len(matches) != 1:
            return None
        match = matches[0]
        pair.append(float(match[1]))
        rest = rest[:match.start()] + rest[match.end():]
    if not 0 < pair[1] <= pair[0] <= 2:
        return None
    return pair, rest.replace("粗糙", "")


def from_question(text):
    """Only standalone demonstrations. Never discard numeric conditions silently."""
    rough = _rough(text) if len(text) <= 120 else None
    if len(text) > 120 or "斜面" not in text or not (rough or any(
        word in text for word in ("光滑", "无摩擦", "不计摩擦", "忽略摩擦")
    )):
        return None
    if not re.search("受力|重力分解|分解重力|加速度|支持力", text) and not (rough and "摩擦力" in text):
        return None
    rest = re.sub(r"\s+", "", text).replace("＝", "=")
    params = {}
    if rough:
        params["coeffs"], rest = rough
        rest = rest.replace("摩擦力", "受力")
    for key, pattern in (
        ("gravity", r"g[=取](10|9\.8)(?:m/s[²2]|米每二次方秒)?"),
        ("mass", r"(?:质量(?:为|是)?|m=)?(\d{1,2}(?:\.\d{1,2})?)(?:kg|千克|公斤)"),
        ("angle", r"(\d{1,2})(?:度|°)"),
    ):
        match = re.search(pattern, rest)
        if match:
            params[key] = float(match[1])
            rest = rest[:match.start()] + rest[match.end():]
    rest = re.sub(
        r"忽略摩擦力?|无摩擦力?|不计摩擦力?|光滑|固定|斜面|倾角|夹角|角度|水平面|小物块|物块|木块|物体|滑块|小块|"
        r"从静止(?:开始)?|由静止(?:开始)?|释放|下滑|滑下|沿着|放在|置于|放置|位于|"
        r"受力分析|受力图|受力|重力分解|分解重力|重力|分力|沿斜面|垂直于|方向|加速度|支持力|"
        r"演示|动态|动画|讲解|画图讲|画出|示意图|分析|求出|求解|计算|说明|试验|实验|变化|"
        r"一个|一块|一段|一|取|请|帮我|用|上|的|为|在|与|和|及|并|图|画|求|沿|[，。：；、？,:;?（）()]",
        "", rest)
    if rest or re.search(r"一(?:克|千克|公斤|米|度)|[二三四五六七八九十百]", text.replace("二次方秒", "")):
        return None
    return render(**params)


def for_board(block, context):
    surface = block.get("surface") or {}
    forces = block.get("forces") or []
    rough = _rough(context)
    dirs = {"down", "normal"}
    if rough:
        dirs.add("alongUp")
    elif (not re.search("光滑|不计摩擦|无摩擦|忽略摩擦", context)
          or re.search("粗糙|不光滑|摩擦系数|摩擦因数|μ", context)):
        return None
    if (surface.get("type") != "incline" or len(forces) != len(dirs)
            or {f.get("dir") for f in forces} != dirs
            or any("deg" in f for f in forces)
            or re.search("弹簧|拉力|推力|绳|滑轮|移动斜面|滚动|外力|变式|练习", context)):
        return None
    # Force magnitudes in the renderer are relative, not measurements in N.
    mass = re.search(r"(?<![\d.])(\d{1,2}(?:\.\d{1,2})?)\s*(?:kg|千克|公斤)", context)
    gravity = re.search(r"g\s*[=＝取]\s*(9\.8|10)(?![\d.])", context)
    return render(angle=surface.get("angle"), mass=float(mass[1]) if mass else 1,
                  gravity=float(gravity[1]) if gravity else 9.8, example=True, coeffs=rough[0] if rough else None)


def render(angle=30, mass=1, gravity=9.8, example=False, coeffs=None):
    if (not all(type(x) in (float, int) and math.isfinite(x) for x in (angle,mass,gravity))
            or not 5 <= angle <= 85 or not 0.1 <= mass <= 50 or gravity not in (9.8, 10)):
        return None
    page = _PAGE
    if coeffs is not None:
        if (len(coeffs) != 2 or not all(type(x) in (int, float) for x in coeffs)
                or not 0 < coeffs[1] <= coeffs[0] <= 2):
            return None
        page = page.replace("光滑斜面", "粗糙斜面")
    return page.replace("__INIT__", json.dumps([angle,mass,gravity,example,*(coeffs or [])]))


_PAGE = r"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>光滑斜面实验室</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#183747;background:#f8fcfb;font:15px/1.45 system-ui,sans-serif}
main{margin:auto;max-width:760px;padding:12px}header,nav,.field{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header{justify-content:space-between}h2{font-size:19px;margin:0}small{color:#475f6d}
nav{margin:10px 0}button{font:inherit;background:white;color:#254456;border:1px solid #c8dcd9;padding:6px 11px;border-radius:8px;cursor:pointer}
button[aria-pressed=true],#run{background:#006f65;color:white;border-color:#006f65}
#reset{margin-left:auto}svg{display:block;width:100%;height:clamp(190px,42vh,328px);background:white;border:1px solid #d9e6e2;border-radius:12px}
text{font:600 18px system-ui;paint-order:stroke;stroke:white;stroke-width:4px}
.field{margin:9px 0;font-weight:600}input{accent-color:#007267;flex:1;min-width:90px}
output{min-width:48px;color:#00695e;text-align:right}
#values{display:grid;grid-template-columns:1fr 1fr;gap:8px;font-variant-numeric:tabular-nums}
#values div{background:#eaf3f3;padding:8px;border-radius:8px}
b{display:block;font-size:18px}p{margin:8px 0 0}#motion{margin:7px 0}#time{padding-left:6px;font-size:13px}
@media(max-width:490px),(max-height:600px){body{font-size:13px}main{padding:6px}h2,b{font-size:16px}nav{gap:4px;margin:7px 0}button{padding:5px 7px}svg{height:210px}#values div{padding:5px}#time{font-size:12px}}
</style></head><body>
<main>
<header><h2>光滑斜面 · 力与运动</h2><small id="params"></small></header>
<nav aria-label="演示模式"><button id="actual">实际受力</button><button id="parts">分解重力</button><button id="slide">下滑实验</button><button id="reset">重置</button></nav>
<svg id="scene" viewBox="0 0 520 330" role="img" aria-label="斜面上物块的受力示意图"></svg>
<label class="field" for="angle">倾角 θ<input type="range" id="angle" min="5" max="85" step="any" aria-label="斜面倾角"><output id="reading"></output></label>
<div id="motion" hidden><button id="run">释放</button><span id="time"></span></div>
<div id="values"></div><small id="history"></small><p id="note" aria-live="polite"></p>
</main>
<script>
(()=>{
const [initial,m,g,example,ms=0,mk=0]=__INIT__,G=m*g;
const $=id=>document.getElementById(id),svg=$('scene'),slider=$('angle');
const blue='#245c9c',green='#00776b',orange='#b84b22',gray='#466271';
let previous=null;
let mode='actual',theta=initial,t=0,raf=0,last=0;
const num=v=>Number(v.toFixed(3));
$('params').textContent=(example?'独立演示 · ':'')+'m = '+m+' kg　g = '+g+' m/s²';
if(ms)$('params').textContent+='　μs = '+ms+'　μk = '+mk;
function physics(){
 const rad=theta*Math.PI/180,s=Math.sin(rad),c=Math.cos(rad);
 const stuck=ms>0 && s<=ms*c+1e-12;
 const f=stuck?s:mk*c;
 return {rad,s,c,stuck,f,a:stuck?0:g*(s-f)};
}
function add(tag,attrs,text){
 const el=document.createElementNS('http://www.w3.org/2000/svg',tag);
 for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
 if(text)el.textContent=text;svg.append(el);return el;
}
function line(a,b,color,w=2,dash=''){
 add('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:color,'stroke-width':w,'stroke-dasharray':dash});
}
function arrow(a,b,color,label,id,offset){
 const dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy);
 const u=dx/len,v=dy/len,k=Math.min(12,len*.48);
 const x=b[0]-u*k,y=b[1]-v*k;
 line(a,[x,y],color,3);
 add('polygon',{id,points:[b,[x-v*k*.42,y+u*k*.42],[x+v*k*.42,y-u*k*.42]].map(p=>p.join(',')).join(' '),fill:color});
 add('text',{x:b[0]+offset[0],y:b[1]+offset[1],fill:color,'text-anchor':'middle'},label);
}
function values(name,left,name2,right){
 $('values').replaceChildren();
 for(const [label,value] of [[name,left],[name2,right]]){
  const cell=document.createElement('div'),strong=document.createElement('b');
  cell.textContent=label;strong.textContent=value;cell.append(strong);$('values').append(cell);
 }
}
function draw(){
 const {rad,s,c,a,f}=physics();
 const mid=[260,174],pos=(u,v=0)=>[mid[0]+u*c-v*s,mid[1]-u*s-v*c];
 const start=pos(-147),end=pos(147),corner=[end[0],start[1]];
 const dist=Math.min(1,.5*a*t*t),d=mode==='slide'?104-208*dist:0;
 svg.replaceChildren();
 add('polygon',{points:[start,end,corner].map(p=>p.join(',')).join(' '),fill:'#e2f1ef'});
 line(start,corner,'#88aaa6',2);line(corner,end,'#88aaa6',2);line(start,end,'#22545a',4);
 const rr=42;add('path',{d:'M '+(start[0]+rr)+' '+start[1]+' A42 42 0 0 0 '+(start[0]+rr*c)+' '+(start[1]-rr*s),fill:'none',stroke:green,'stroke-width':2});
 add('text',{x:start[0]+62*Math.cos(rad/2),y:start[1]-62*Math.sin(rad/2)+6,fill:green},'θ');
 const o=pos(d,17);
 add('rect',{id:'body',x:o[0]-24,y:o[1]-16,width:48,height:32,rx:4,transform:'rotate('+(-theta)+' '+o.join(' ')+')',fill:'#ffe1a7',stroke:'#8e622a','stroke-width':2});
 const down=[o[0],o[1]+111],parallel=pos(d-111*s,17),normal=pos(d,17-111*c);
 if(mode==='actual'){
  arrow(o,down,orange,'G','weight',[0,21]);arrow(o,pos(d,17+111*c),blue,'N','support',[-10,-11]);
  if(ms)arrow(o,pos(d+111*f,17),'#803e96','f','friction',[17,0]);
 }else if(mode==='parts'){
  line(parallel,down,gray,1.6,'5 5');line(normal,down,gray,1.6,'5 5');
  arrow(o,down,orange,'G','weight',[0,24]);
  arrow(o,parallel,green,'G∥','along',[-24,3]);arrow(o,normal,blue,'G⊥','into',[25,3]);
 }else{
  line(pos(104,17),pos(-104,17),gray,1.4,'4 5');
  add('circle',{cx:o[0],cy:o[1],r:5,fill:orange});
  add('text',{x:18,y:31,fill:gray},'路程 '+dist.toFixed(2)+' m');
  $('time').textContent='慢放 ¼ 倍　'+t.toFixed(2)+' s　'+(a*t).toFixed(2)+' m/s';
 }
 $('reading').textContent=num(theta)+'°';
}
function refresh(){
 const {s,c,stuck,f,a}=physics();
 $('run').disabled=stuck;
 if(stuck)$('run').textContent='保持静止';
 const reason=ms?'沿斜面向下的重力分量 '+num(G*s)+' N '+(stuck?'不超过':'超过')+'最大静摩擦力 '+num(ms*G*c)+' N。'+(stuck?'静摩擦力恰好平衡这个分量。':'物块下滑，滑动摩擦力沿斜面向上。'):'';

 $('motion').hidden=mode!=='slide';
 $('history').textContent=mode==='slide'&&previous?'上次完成：'+previous.angle+'°，滑过 1 m 用时 '+previous.time+' s。':'';
 for(const name of ['actual','parts','slide'])$(name).setAttribute('aria-pressed',String(mode===name));
 if(mode==='actual'){
  values('重力 G = mg',num(G)+' N','支持力 N = mg cos θ','≈ '+num(G*c)+' N');
  $('note').textContent='固定光滑斜面上，物块只受两个力。重力竖直向下，支持力垂直斜面向外。试着增大倾角，哪个力变小？';
  if(ms){
   const cell=document.createElement('div');
   cell.textContent=(stuck?'静摩擦力 f = mg sin θ':'滑动摩擦力 f = μk N')+' ≈ '+num(G*f)+' N';
   $('values').append(cell);
   const limit=document.createElement('div');
   limit.textContent='临界角 ≈ '+num(Math.atan(ms)*180/Math.PI)+'°';
   $('values').append(limit);
   $('note').textContent=reason;
  }
 }else if(mode==='parts'){
  values('沿斜面 G∥ = mg sin θ','≈ '+num(G*s)+' N','压向斜面 G⊥ = mg cos θ','≈ '+num(G*c)+' N');
  $('note').textContent='绿色与蓝色箭头合起来等于重力 G，它们是重力的两个分量。计算合力时，不要把 G 再加一次。';
 }else{
  values(stuck?'静止时的加速度':ms?'a = g(sin θ − μk cos θ)':'沿斜面 a = g sin θ','≈ '+num(a)+' m/s²','滑过 1 m 所需时间',stuck?'不会下滑':'≈ '+num(Math.sqrt(2/a))+' s');
  $('note').textContent=reason+(stuck?'增大倾角再试。':'从静止释放，s = ½at²。到达 1 m 时定格。改变倾角后从起点重新实验，比较用时。');
 }
 draw();
}
function pause(){cancelAnimationFrame(raf);raf=0;last=0;$('run').textContent=t?'继续':'释放'}
function set(name){mode=name;t=0;pause();refresh()}
for(const name of ['actual','parts','slide'])$(name).onclick=()=>set(name);
function tick(now){
 const finish=Math.sqrt(2/physics().a);
 if(last)t=Math.min(finish,t+(now-last)/4000);
 last=now;draw();
 if(t>=finish){
  pause();$('run').textContent='再来一次';
  if(previous&&previous.angle!==theta){
   const gap=Math.abs(previous.seconds-finish);
   $('note').textContent='相比 '+previous.angle+'°，这次'+(finish<previous.seconds?'少':'多')+'用了 '+gap.toFixed(3)+' s。两次的路程都是 1 m。';
  }
  previous={angle:theta,time:finish.toFixed(3),seconds:finish};
 }else raf=requestAnimationFrame(tick);
}
$('run').onclick=()=>{if(raf){pause();return}if($('run').textContent==='再来一次')t=0;$('run').textContent='暂停';raf=requestAnimationFrame(tick)};
slider.oninput=()=>{theta=Math.round(Number(slider.value)*10)/10;set(mode)};
$('reset').onclick=()=>{previous=null;theta=initial;slider.value=theta;set('actual')};
document.addEventListener('visibilitychange',()=>{if(document.hidden&&raf)pause()});
slider.value=initial;refresh();
})();
</script></body></html>"""
