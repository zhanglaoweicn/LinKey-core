"""Responsive shell for the existing physics simulations. No network or storage."""
def enhance(page, topic):
    return page.replace("</head>", STYLE + "</head>", 1).replace(
        "</body>", SCRIPT.replace("__TOPIC__", topic) + "</body>", 1)


STYLE = """<style>
*{box-sizing:border-box}
body{background:#f2f6fa;color:#153451;font:15px/1.55 "Microsoft YaHei",sans-serif}
main{max-width:1480px;padding:clamp(10px,1.6vw,26px)}
header{justify-content:flex-start;margin:0 0 14px;gap:10px}
header small{order:-1;color:#00796e;border-right:1px solid #b7c9d1;padding-right:12px;font-weight:700}
header h2{font-size:21px;margin:0 auto 0 0}
#lab{display:grid;grid-template-columns:minmax(258px,31%) minmax(0,1fr);align-items:start;gap:16px}
#lab.fold{grid-template-columns:1fr}
#lab.fold aside,[hidden]{display:none!important}
aside,#bench{background:white;border:1px solid #dce6ed;border-radius:18px;padding:clamp(12px,1.5vw,24px);min-width:0;box-shadow:0 6px 18px #19365106}
aside{position:sticky;top:10px;max-height:calc(100dvh - 22px);overflow:auto}
#tabs{display:flex;background:#eef3f7;border-radius:12px;padding:4px}
#tabs button{flex:1;padding:8px 0;border:none;background:none;color:#466075}
#tabs [aria-pressed=true]{background:white;color:#00756a;box-shadow:0 1px 5px #15345118;font-weight:bold}
#lkguide{margin:16px 0 0;padding:0;background:none}
#lkguide small,#bench small{color:#50697d}
#lkguide h3{font-size:18px;line-height:1.5;margin:6px 0 14px}
.lkstep{margin:16px 0;line-height:1.75}
.lkstep b,summary{color:#007468}
#progress{display:flex;gap:5px}
#progress i{flex:1;background:#e5edf2;height:5px;border-radius:4px}
#progress .done{background:#10a395}
button{cursor:pointer;border-radius:9px;padding:7px 11px;min-height:36px}
button:hover:not(:disabled){box-shadow:0 0 0 2px #20ad9a44}
button:disabled{opacity:.42;cursor:default}
#lknext,#lkcheck,#save{background:#00776b;color:white}
#lkcount{margin:0 7px;font-variant-numeric:tabular-nums}
#bench nav{margin:0 0 10px}
#bench svg{display:block;width:100%;height:clamp(205px,41vh,470px);background:radial-gradient(#dce6ef 0.8px,transparent 1px) 0 0/18px 18px,#f8fbff;border-color:#e1eaf1}
#fields{margin:14px 0;gap:10px}
#fields label{min-width:0}
#fields input{min-width:60px}
#result{font-size:16px;padding:12px 14px;font-variant-numeric:tabular-nums;background:#ddf5ee;color:#075b52}
#note{margin:9px 0}
#book{padding-top:14px;border-top:1px solid #dce6ed;margin-top:14px}
#book ol{font-size:14px;padding-left:22px;overflow-wrap:anywhere}
#tip{background:#eff6fd;padding:12px;border-radius:10px;color:#254867;margin-top:16px}
#task,#live{padding:14px 0!important}
@media(max-width:900px){#lab{gap:10px}#fields{grid-template-columns:1fr}#lkguide h3{font-size:16px}body{font-size:14px}}
@media(max-width:710px){#lab{grid-template-columns:1fr}aside{position:static;max-height:none}header small{display:none}header h2{font-size:17px}#bench svg{height:auto}.lkstep,#lkguide,#tip{margin:8px 0}#tip{padding:8px}}
</style>"""

SCRIPT = """<script>
(()=>{
 const get=id=>document.getElementById(id),one=s=>document.querySelector(s);
 const main=one('main'),topic='__TOPIC__';
 const tips={
 lever:['观察支点两侧，先想一想哪边会下沉。','只改变右臂，比较左右力矩。','从右力减半开始，拖动右臂，找到平衡位置。','比较力臂，别只比较力的大小。','先独立计算，再用滑块复核。'],
 pulley:['先数一数，有几段绳在托住重物？','切换滑轮，观察承重绳段和拉力。','从初始参数开始，分别提升并记录两组数据。','用拉力乘拉绳距离，比较两次做功。','区分手移动的距离和物体上升的高度。'],
 circuit:['想一想，电流还能通过哪条路径？','切换串联与并联，沿导线追踪通路。','从串联开始，断开开关后，切换并联并比较读数。','观察断开的开关是否位于干路。','先判断通路，再计算电流。']
 };
 one('header').insertAdjacentHTML('beforeend','<button id="fold">收起讲解</button>');
 main.insertAdjacentHTML('beforeend','<div id="lab"><aside><div id="tabs"><button>跟学</button><button>探究</button><button>挑战</button></div><div id="tip"></div></aside><section id="bench"><div id="book"><button id="save">记录读数</button> <button id="clear">清空</button> <small id="count"></small><ol aria-live="polite"></ol></div></section></div>');
 const side=one('aside'),tabs=[...get('tabs').children];
 for(const id of ['lkguide','live','task'])side.insertBefore(get(id),get('tip'));
 for(const el of [one('nav'),one('svg'),get('fields'),get('result'),get('note'),get('model')])get('bench').insertBefore(el,get('book'));
 one('#lkguide h3').insertAdjacentHTML('afterend','<div id="progress"><i></i><i></i><i></i><i></i><i></i></div>');
 function step(demo){
   const n=[...document.querySelectorAll('.lkstep')].findIndex(s=>!s.hidden);
   [...get('progress').children].forEach((e,i)=>e.classList.toggle('done',i<=n));
   if(demo&&n===2){get('reset').click();if(topic==='lever')get('half').click()}
   get('tip').textContent=tips[topic][n];
 }
 tabs.forEach((t,i)=>t.onclick=()=>{
   tabs.forEach((b,k)=>b.setAttribute('aria-pressed',String(k===i)));
   ['lkguide','live','task'].forEach((id,k)=>get(id).hidden=k!==i);
   if(!i)step(false);
   else{
    get(i===1?'live':'task').open=true;
    get('tip').textContent=i===1?'先记录初始读数，每次只改变一个条件，再记录并比较。':'先选择答案，再观察实验验证。挑战结果仅在本页显示。';
   }
 });
 tabs[0].click();
 for(const id of ['lkprev','lknext'])get(id).addEventListener('click',()=>step(id==='lknext'));
 get('fold').onclick=()=>get('fold').textContent=get('lab').classList.toggle('fold')?'展开讲解':'收起讲解';
 const list=one('#book ol'),count=()=>get('count').textContent=list.children.length+' / 8 · 仅本次实验';
 get('save').onclick=()=>{
   const row=document.createElement('li');
   const settings=[...get('fields').querySelectorAll('label')].map(l=>l.innerText).join(' ');
   const mode=one('nav [aria-pressed=true]')?.textContent||'杠杆';
   const circuit=topic==='circuit'?(get('switch').textContent.startsWith('闭合')?' · 断开':' · 闭合'):'';
   row.textContent=mode+circuit+' | '+settings+' → '+get('result').textContent;
   if(list.children.length>=8)list.firstChild.remove();
   list.append(row);count();
 };
 get('clear').onclick=()=>{list.replaceChildren();count()};count();
})();
</script>"""
