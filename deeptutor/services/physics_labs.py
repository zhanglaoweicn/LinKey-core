"""Offline physics demonstrations. Only predefined topics reach the HTML."""
import json
import re

TOPICS = {
    "lever": ("杠杆平衡", "改变力和力臂，试着用更小的力让杠杆平衡。"),
    "pulley": ("定滑轮与动滑轮", "切换滑轮，比较匀速提升同一重物时的拉力和拉绳距离。"),
    "circuit": ("串并联电路", "改变接法和电阻，断开一条支路，观察两只电阻的电流。"),
}
_NAMES = {
    "杠杆": "lever", "杠杆平衡": "lever", "杠杆平衡条件": "lever", "杠杆原理": "lever",
    "滑轮": "pulley", "定滑轮": "pulley", "动滑轮": "pulley", "定滑轮与动滑轮": "pulley",
    "电路": "circuit", "串并联": "circuit", "串并联电路": "circuit",
    "串联电路": "circuit", "并联电路": "circuit", "串联与并联电路": "circuit",
    "串联电路与并联电路": "circuit",
}


def identify(text):
    text = re.sub(r"\s+", "", text).replace("和", "与")
    match = re.fullmatch(
        r"(?:请)?(?:帮我)?(?:用)?(?:画图讲解|画图讲|画出|讲解|解释|演示|比较|做一个|做个|模拟)?"
        r"(?:一下)?(?:物理)?(?:探究)?(.+?)(?:的)?(?:交互|动态|模拟)?(?:实验|演示|示意图|动画|的区别)?[。？?！!]?", text)
    if not match or match[1] not in _NAMES:
        return None
    name = match[1]
    return _NAMES[name], name in ("动滑轮", "并联电路")


def render(topic, alternate=False, board=False):
    title = TOPICS[topic][0]
    return (_PAGE.replace("__TITLE__", title)
            .replace("__LABEL__", "独立演示 · 可调示例" if board else "物理实验室")
            .replace("__ALT__", str(alternate).lower())
            .replace("__TASK__", json.dumps(_TASKS[topic], ensure_ascii=False))
            .replace("__BOARD__", str(board).lower())
            .replace("__BODY__", _LABS[topic]))


_PAGE = r"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f6faf9;color:#183949;font:14px/1.5 system-ui,sans-serif}
main{max-width:760px;margin:auto;padding:12px}header,nav,label{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header{justify-content:space-between}h2{font-size:19px;margin:0}small{color:#406567}
button{font:inherit;color:#174759;padding:5px 10px;border:1px solid #bbd6d1;background:white;border-radius:8px;cursor:pointer}
button[aria-pressed=true],#run{background:#00695e;color:white}nav{margin:8px 0}
svg{display:block;width:100%;height:clamp(175px,38vh,275px);background:white;border-radius:12px;border:1px solid #dbe9e6}
text{font:600 17px system-ui;fill:#203e50;text-anchor:middle;paint-order:stroke;stroke:white;stroke-width:4}
#fields{display:grid;grid-template-columns:1fr 1fr;gap:4px 14px;margin:8px 0}label{gap:3px}
input{min-width:52px;width:65px;flex:1;accent-color:#007668}output{min-width:42px;text-align:right}
#result{background:#e2f1ed;padding:8px;border-radius:8px;color:#005c53;font-weight:650;white-space:pre-line}
p{margin:6px 0}small{display:block} @media(max-width:440px){label{font-size:12px}input{flex-basis:100%;order:3}output{margin-left:auto}}
#task{background:white;padding:7px 10px;border-radius:9px;margin-top:6px}
summary{cursor:pointer;color:#00695e;font-weight:650}
#choices button{margin:4px 4px 0 0}#feedback{color:#18485a}
</style></head><body><main><header><h2>__TITLE__</h2><small>__LABEL__</small><button id="reset">重置</button></header>
<details id="task"><summary>先预测，再验证 · 独立小挑战</summary>
<div id="prompt"></div><div id="choices"></div><p id="feedback" role="status"></p>
<button id="restore" hidden>返回原实验</button></details>
<details id="live" style="background:white;padding:7px 10px;margin-top:6px;border-radius:9px">
<summary>按当前参数做预测</summary><p id="liveQ"></p><div id="liveChoices"></div>
<p role="status" id="liveHint"></p><button id="undoLive" hidden>撤销本次变化</button></details>
<nav></nav><svg viewBox="0 0 500 240" role="img" aria-label="__TITLE__示意图"></svg>
<div id="fields"></div><div id="result" aria-live="polite"></div><p id="note"></p><small id="model"></small></main>
<script>
(()=>{
const $=id=>document.getElementById(id),svg=document.querySelector('svg'),nav=document.querySelector('nav');
let alt=__ALT__,state={},initial={},frame=0;
const teal='#00776b',rust='#b54c22',ink='#244563',gray='#9aabb3',n=x=>+x.toFixed(3);
function add(tag,attrs,t){
 const el=document.createElementNS('http://www.w3.org/2000/svg',tag);
 for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
 if(t!==undefined)el.textContent=t;svg.append(el);return el
}
const line=(x1,y1,x2,y2,stroke=ink,w=3)=>add('line',{x1,y1,x2,y2,stroke,'stroke-width':w});
const box=(x,y,width,height,fill,stroke=ink)=>add('rect',{x,y,width,height,fill,stroke,rx:4,'stroke-width':2});
const text=(x,y,t)=>add('text',{x,y},t);
function arrow(x,y,d,color){
 line(x,y,x,y+d,color);let b=y+d-8*Math.sign(d);
 add('polygon',{points:[[x,y+d],[x-5,b],[x+5,b]].join(' '),fill:color})
}
function field(id,name,min,max,v,unit){
 const label=document.createElement('label'),input=document.createElement('input'),out=document.createElement('output');
 label.textContent=name;Object.assign(input,{type:'range',id,min,max,value:v});input.setAttribute('aria-label',name);
 initial[id]=state[id]=v;label.append(input,out);$('fields').append(label);
 input.oninput=()=>{state[id]=+input.value;update()};input.sync=()=>{input.value=state[id];out.textContent=state[id]+unit}
}
function button(id,name,fn){const b=document.createElement('button');b.id=id;b.textContent=name;b.onclick=fn;nav.append(b)}
function modes(a,b){button('first',a,()=>{alt=false;update()});button('second',b,()=>{alt=true;update()})}
function show(result,note){$('result').textContent=result;$('note').textContent=note}
function update(){
 clearTask();
 cancelAnimationFrame(frame);frame=0;
 for(const k in initial)if($(k))$(k).sync();
 if($('first')){ $('first').setAttribute('aria-pressed',String(!alt));$('second').setAttribute('aria-pressed',String(alt)) }
 draw(0); refreshPrediction()
}
$('reset').onclick=()=>{state={...initial};alt=__ALT__;update()};
__BODY__
const challenge=__TASK__;
let saved=null;
$('prompt').textContent=challenge.question;
challenge.choices.forEach((name,index)=>{
 const choice=document.createElement('button');choice.textContent=name;
 choice.onclick=()=>{
  if(window.parent!==window && __BOARD__)window.parent.postMessage({type:'lk:prediction',selected:index},'*');
  if(!saved)saved={state:{...state},alt};
  state={...challenge.values};alt=challenge.alt;update();
  for(const b of $('choices').children)b.setAttribute('aria-pressed',String(b===choice));
  $('feedback').textContent=(index===challenge.answer?'预测正确。':'再对照图中数据。')+challenge.reason;
  $('restore').hidden=false;
  if($('run'))$('run').click();
 };
 $('choices').append(choice);
});
function clearTask(){
 for(const b of $('choices').children)b.removeAttribute('aria-pressed');
 $('feedback').textContent='';
}
$('restore').onclick=()=>{
 if(!saved)return;
 state=saved.state;alt=saved.alt;saved=null;update();$('restore').hidden=true;
};
let liveBefore=null;
function refreshPrediction(){
 const next={...state};
 let q,options,correct,reason,hint;
 if('left' in state){
  next.right=state.right===10?9:state.right+1;
  const l=state.left*state.a,r=next.right*state.b;
  q='把右力改为 '+next.right+' N，杠杆会怎样？';
  options=['左端下沉','保持平衡','右端下沉'];correct=l===r?1:l>r?0:2;
  hint='分别用两侧的力乘力臂，力矩大的一侧下沉。';
  reason='左力矩 '+l+' N·cm，右力矩 '+r+' N·cm。';
 }else if('weight' in state){
  next.height=state.height===5?4:state.height+1;
  const h=next.height;
  q='改为提升 '+h+' m，需要拉绳多长？';
  options=[h+' m',2*h+' m',3*h+' m'];correct=alt?1:0;
  hint='数一数承担物重的绳段，每段都要缩短相同距离。';
  reason=(alt?'两段':'一段')+'绳承担物重，拉绳距离为 '+options[correct]+'。';
 }else{
  next.open=!state.open;
  q=(next.open?'断开':'闭合')+'开关后，流过 R₁ 的电流如何变化？';
  options=['变小','不变','变大'];correct=alt?1:next.open?0:2;
  hint='先沿 R₁ 的通路找开关，判断它是否控制这条通路。';
  reason=alt?'并联时 R₁ 两端电压不变，开关只控制另一支路。':'串联时开关控制整条电路。';
 }
 $('liveQ').textContent=q;$('liveChoices').replaceChildren();$('liveHint').textContent='';
 $('undoLive').hidden=true;
 let attempts=0;
 options.forEach((name,index)=>{
  const btn=document.createElement('button');btn.textContent=name;btn.style.marginRight='5px';
  btn.onclick=()=>{
   if(index!==correct&&++attempts===1){$('liveHint').textContent=hint;return}
   liveBefore={...state};state=next;update();
   $('liveQ').textContent=q;$('liveChoices').replaceChildren();
   $('liveHint').textContent=(index===correct?'判断正确。':'看实验结果。')+options[correct]+'。'+reason;
   $('undoLive').hidden=false;
   if($('run'))$('run').click();
  };
  $('liveChoices').append(btn);
 });
}
$('undoLive').onclick=()=>{if(liveBefore){state=liveBefore;liveBefore=null;update()}};
update();
})();
</script></body></html>"""


_TASKS = {'lever': {'question': '左力 4 N、左臂 3 cm，右力 2 N。右臂多长才平衡？',
           'choices': ['3 cm', '6 cm', '9 cm'],
           'answer': 1,
           'values': {'left': 4, 'a': 3, 'right': 2, 'b': 6},
           'alt': False,
           'reason': '平衡时两边力矩相等。4 × 3 = 2 × 6，右臂应为 6 cm。试着再缩短右臂。'},
 'pulley': {'question': '用理想动滑轮匀速提升 20 N 重物 3 m，绳端要移动多远？',
            'choices': ['6 m', '3 m', '1.5 m'],
            'answer': 0,
            'values': {'weight': 20, 'height': 3},
            'alt': True,
            'reason': '两段承重绳各缩短 3 m，绳端共移动 6 m。比较定滑轮，看看做功是否变化。'},
 'circuit': {'question': '6 V 电源并联 6 Ω 和 3 Ω 两个电阻。断开第二支路后，第一支路电流怎样变化？',
             'choices': ['变为零', '变大', '保持 1 A'],
             'answer': 2,
             'values': {'volts': 6, 'r1': 6, 'r2': 3, 'open': True},
             'alt': True,
             'reason': '第一支路电压仍是 6 V，电流仍为 6 ÷ 6 = 1 A。闭合开关再比较总电流。'}}


def scene_demo(title, scene):
    if not all(b.get("type") in {"flow", "formula", "card"} for b in scene.get("blocks", [])):
        return None
    if scene.get("physicsDemo") in TOPICS:
        return scene["physicsDemo"], bool(scene.get("variant"))
    return identify(scene.get("heading") or "") or identify(title or "")


def predictions(spec):
    """One challenge per topic. Never displace authored checkpoints."""
    scenes = spec.get("scenes") or []
    budget = 8 - sum(isinstance(s, dict) and isinstance(s.get("checkpoint"), dict) for s in scenes)
    found = {}
    seen = set()
    for i, scene in enumerate(scenes):
        if budget <= 0 or not isinstance(scene, dict):
            continue
        demo = scene_demo(spec.get("title"), scene)
        if not demo or demo[0] in seen or scene.get("checkpoint") is not None:
            continue
        topic = demo[0]
        seen.add(topic)
        task = _TASKS[topic]
        found[i] = dict(question=task["question"], options=task["choices"],
                        answer=task["answer"], explain=task["reason"], labTopic=topic)
        budget -= 1
    return found


_LABS = {
    "lever": r"""
field('left','左力',1,10,4,' N');field('right','右力',1,10,4,' N');
field('a','左臂',1,10,3,' cm');field('b','右臂',1,10,3,' cm');
button('try','换一组平衡条件',()=>{state={left:6,right:4,a:2,b:3};update()});
button('half','右力减半',()=>{if(state.right%2===0){state.right/=2;update()}else $('note').textContent='本实验按整数牛调节，请先选偶数右力。'});
$('model').textContent='忽略杆重和支点摩擦。图示为水平释放瞬间，每格 1 cm，箭头表示竖直向下的力。';
function draw(){
 svg.replaceChildren();const {left,right,a,b}=state,L=left*a,R=right*b,x=250-a*20,y=250+b*20;
 line(40,85,460,85,ink,9);
 for(let i=-10;i<=10;i++)line(250+i*20,80,250+i*20,90,'white',1.5);
 add('polygon',{points:'250,90 228,135 272,135',fill:'#cedfdb',stroke:ink});
 text(250,157,'支点');line(x,58,250,58,teal);line(250,58,y,58,rust);line(250,50,250,75);
 text(Math.min(205,(x+250)/2),43,a+' cm');text(Math.max(295,(y+250)/2),43,b+' cm');
 arrow(x,91,left*10,teal);arrow(y,91,right*10,rust);
 text(Math.min(x,188),210,left+' N');text(Math.max(y,312),210,right+' N');
 text(250,20,L===R?'平衡':L>R?'左端将下沉':'右端将下沉');
 show('左力矩 '+left+' × '+a+' = '+L+' N·cm　'+(L===R?'＝':L>R?'＞':'＜')+'　右力矩 '+right+' × '+b+' = '+R+' N·cm',
 L===R?'两边力矩相等。若右力减半，右力臂要怎样改变？':(L>R?'左':'右')+'侧力矩较大。试着增大另一侧的力或力臂，使两边力矩相等。')
}
""",
    "pulley": r"""
modes('定滑轮','动滑轮');
field('weight','物重',2,40,20,' N');field('height','升高',1,5,3,' m');
$('model').textContent='理想轻绳和轻滑轮，不计摩擦。匀速提升，绳段竖直，图中移动距离按同一比例缩放。';
button('run','提升一次',()=>{
 cancelAnimationFrame(frame);const start=performance.now();
 function step(now){const p=Math.max(0,Math.min(1,(now-start)/2400));draw(p);if(p<1)frame=requestAnimationFrame(step)}
 frame=requestAnimationFrame(step)
});
function draw(p){
 svg.replaceChildren();
 const {weight:w,height:h}=state,k=alt?2:1,D=11*h*p,Y=alt?155-D:61,B=192-D,E=alt?144-2*D:100+D;
 const x=180,r=29;
 line(95,12,265,12,ink,6);
 if(alt){line(x-r,12,x-r,Y,teal);line(x,Y,x,B)}
 else{line(x,12,x,Y);line(x-r,Y,x-r,B,teal)}
 line(x+r,Y,x+r,E,teal);
 add('circle',{cx:x,cy:Y,r,fill:'#e1f1ee',stroke:ink,'stroke-width':2});
 const angle=(alt?-1:1)*D/r;
 line(x,Y,x+23*Math.cos(angle),Y+23*Math.sin(angle),gray,3);
 add('circle',{cx:x,cy:Y,r:4,fill:ink});
 add('path',{d:'M151 '+Y+' a29 29 0 0 '+(alt?0:1)+' 58 0',stroke:teal,fill:'none','stroke-width':4});
 const load=alt?x:x-r;box(load-32,B,64,34,'#ffdfb0');text(load,B+23,w+' N');
 arrow(209,E,alt?-25:25,rust);text(268,E+6,w/k+' N');
 text(380,75,k+' 段绳承重');text(380,117,'升高 '+(h*p).toFixed(2)+' m');
 text(380,156,'拉绳 '+(k*h*p).toFixed(2)+' m');
 show('拉力 '+w/k+' N　目标升高 '+h+' m　需拉绳 '+h*k+' m\n拉力做功 '+w/k+' × '+h*k+' = '+w*h+' J',
 alt?'两段绳共同承重，拉力减半，绳端要移动两倍距离。':'向下拉绳，重物向上。定滑轮改变力的方向，拉力大小等于物重。')
}
""",
    "circuit": r"""
modes('串联','并联');initial.open=state.open=false;
field('volts','电压',1,12,6,' V');field('r1','R₁',1,20,6,' Ω');field('r2','R₂',1,20,3,' Ω');
button('switch','',()=>{state.open=!state.open;update()});
$('model').textContent='理想直流电源和电阻。绿色线路有电流，灰色线路无电流。数值保留至多三位小数。';
function draw(){
 svg.replaceChildren();
 const {volts:u,r1:a,r2:b,open}=state;
 const i=alt?u/a:open?0:u/(a+b),j=open?0:alt?u/b:i,total=alt?i+j:i;
 const c=i?teal:gray,d=j?teal:gray;
 $('switch').textContent=open?'闭合开关':'断开开关';
 function resistor(x,y,label,color){box(x-36,y-12,72,24,'white',color);text(x,y+6,label)}
 function sw(x,y){line(x,y,x+46,y-(open?24:0),d);for(const cx of [x,x+46])add('circle',{cx,cy:y,r:4,fill:ink});text(x+20,y+26,open?'断开':'闭合')}
 line(50,197,228,197,c);line(248,197,450,197,c);
 line(228,174,228,220);line(248,185,248,209);text(209,182,'+');text(268,182,'−');text(238,235,u+' V');
 const y=alt?48:84;
 for(const x of [50,450])line(x,y,x,197,c);
 if(alt){
  line(50,y,450,y,c);resistor(245,y,'R₁',c);
  line(50,125,120,125,d);sw(120,125);line(166,125,450,125,d);resistor(245,125,'R₂',d);
  for(const cx of [50,450])add('circle',{cx,cy:125,r:5,fill:ink})
 }else{
  line(50,y,225,y,c);sw(225,y);line(271,y,450,y,d);resistor(135,y,'R₁',c);resistor(360,y,'R₂',d)
 }
 text(alt?245:135,y-24,n(i)+' A');text(alt?245:360,alt?100:y-24,n(j)+' A');
 show('总电流 '+n(total)+' A　'+(alt?'I = I₁ + I₂':'I = I₁ = I₂')+'\nR₁ 两端 '+n(i*a)+' V　R₂ 两端 '+n(j*b)+' V',
 open?(alt?'只有 R₂ 支路断开，R₁ 两端仍是电源电压。':'唯一通路被断开，两只电阻均无电流，电源电压加在开关两端。'):
 alt?'两条支路电压相同。用 I = U / R 比较哪条支路的电流更大。':'同一条通路中电流相同。电阻越大，分得的电压越高。')
}
""",
}
