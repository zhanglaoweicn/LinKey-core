"""R01. Trusted built-in content only. No network, learner ID or model dependencies."""
from html import escape
from . import physics_labs

LESSONS = {
    "physics-044": (
        "lever", "八年级下", "简单机械", "用力和力臂的乘积判断平衡",
        "跷跷板两边的人一样重，如果只有一人往外挪，哪一端会下沉？",
        "两侧的力使杠杆向相反方向转动。水平平衡时，左力 × 左力臂 = 右力 × 右力臂。",
        "先重置，再点「右力减半」。左边是 4 × 3 = 12 N·cm，右边变成 2 × 3 = 6 N·cm。保持右力不变，拖动右臂直到重新平衡。",
        "支点到力的作用线的垂直距离才是力臂。这里力竖直、杠杆水平，才能沿杆直接量。",
        "左侧 6 N，力臂 2 cm。右侧 3 N，要平衡，右力臂应为多少厘米？",
        "4", "先求左侧力矩，再除以右力。", "6 × 2 ÷ 3 = 4 cm，两侧力矩都是 12 N·cm。",
    ),
    "physics-045": (
        "pulley", "八年级下", "简单机械", "比较两种理想滑轮的拉力和拉绳距离",
        "提升同一桶水，如果拉力减半，手拉绳的距离也能同时减半吗？",
        "忽略摩擦、绳重和滑轮重，匀速提升时，每段绳的张力相同。数支撑运动部分的竖直绳段。",
        "重置后把 20 N 的物体提升 3 m。先选定滑轮再选动滑轮，各点一次「提升一次」。比较 20 N × 3 m 和 10 N × 6 m。",
        "拉力变小不等于做功减少。这里忽略损耗，两次输入功都是 60 J。定滑轮只改变力的方向。",
        "两段竖直绳共同承重，匀速升高 2 m。手需要拉过多少米的绳？",
        "4", "每段支撑绳都缩短了 2 m。", "两段绳共缩短 2 × 2 = 4 m，绳端要移动 4 m。",
    ),
    "physics-055": (
        "circuit", "九年级上", "电流和电路", "依据通路判断串联、并联中的断路影响",
        "如果一条支路断开，另一条支路还能有电流吗？用屏幕上的理想电路试一试。",
        "串联只有一条通路。并联支路分别跨接电源两端，理想恒压电源使各支路电压保持不变。",
        "重置后先选串联，断开开关，记录总电流。再选并联，保持 R₂ 支路断开，观察 R₁ 两端是否仍为 6 V。",
        "要看开关在哪条路径上。断开支路只影响该支路，断开干路才会切断所有支路。",
        "理想 8 V 电源供电，两支路并联。R₂ 支路断开，R₁ 为 4 Ω，电流表测得的总电流是多少安？",
        "2", "只剩下 R₁ 这条通路，使用 I = U ÷ R。", "8 ÷ 4 = 2 A。断开的支路电流为零。",
    ),
}


def render(card_id):
    topic, grade, chapter, goal, intro, rule, example, error, quiz, answer, hint, why = LESSONS[card_id]
    html = physics_labs.render(topic)
    steps = "".join(
        f'<section class="lkstep" {"hidden" if i else ""}><b>{name}</b><p>{escape(text)}</p></section>'
        for i, (name, text) in enumerate(zip(("先预测", "找规律", "动手验证", "辨析易错点", "独立检测"),
                                           (intro, rule, example, error, quiz)))
    )
    guide = f"""<article id="lkguide"><small>{grade} · {chapter} · 本地试学</small>
<h3>{escape(goal)}</h3><div aria-live="polite">{steps}</div>
<div id="lktest" hidden><label>只填数值 <input id="lknumber" type="number" step="any"></label>
<button id="lkcheck">核对</button><p id="lkfeedback" role="status"></p></div>
<button id="lkprev">上一步</button> <span id="lkcount"></span> <button id="lknext">下一步</button>
</article>"""
    controls = """<script>
(()=>{
 const get=id=>document.getElementById('lk'+id), steps=[...document.querySelectorAll('.lkstep')];
 let n=0;
 function show(){
  steps.forEach((s,i)=>s.hidden=i!==n);
  get('count').textContent=(n+1)+' / '+steps.length;
  get('prev').disabled=n===0;
  get('next').hidden=n===steps.length-1;
  get('test').hidden=n!==steps.length-1;
 }
 get('prev').onclick=()=>{n=Math.max(0,n-1);show()};
 get('next').onclick=()=>{n=Math.min(steps.length-1,n+1);show()};
 get('number').oninput=()=>get('feedback').textContent='';
 get('check').onclick=()=>{
  const value=get('number').valueAsNumber;
  get('feedback').textContent=!Number.isFinite(value)?'先填写数值。':
    value===ANSWER?'正确。WHY':'再想一想。HINT';
 };
 show();
})();
</script>""".replace("ANSWER", answer).replace("WHY", why).replace("HINT", hint)
    page = (html.replace("<head>", """<head><meta http-equiv="Content-Security-Policy"
content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">""",1)
        .replace("</header>", "</header>"+guide,1)
        .replace("</head>", """<style>#lkguide{padding:14px;background:#eff8f7;color:#173b44;border-radius:14px;margin:10px 0}
#lkguide h3,#lkguide p{margin:6px 0;line-height:1.6}#lkguide [hidden]{display:none}
#lknumber{width:90px;padding:6px}#lkcount{margin:0 12px}</style></head>""",1)
        .replace("</body>",controls+"</body>",1))
    from .pilot_layout import enhance
    return enhance(page, topic)


# Pinned at build time. Distributed with the desktop application, never loaded from downloads.
CARDS = {'physics-044': {'subject': 'physics', 'grade': '八年级下', 'chapter': '简单机械', 'textbook': '人教版', 'stage': 'junior'}, 'physics-045': {'subject': 'physics', 'grade': '八年级下', 'chapter': '简单机械', 'textbook': '人教版', 'stage': 'junior'}, 'physics-055': {'subject': 'physics', 'grade': '九年级上', 'chapter': '电流和电路', 'textbook': '人教版', 'stage': 'junior'}}
PINS = {'physics-044': '9b94ad6d3e6fb56c998eef8cc25df8a9f8129117f5a7f787164bd8736a3d76fc', 'physics-045': '9336002678c57ee845ba96ab5d04edfa1d27d0fac5b71bc49937feb1b0a8f60b', 'physics-055': '4919ec2874169bb5529b25ff46ebdfcffeaa6875cfb82d6901bdb9457839f715'}


def verified(card_id):
    from .resource_contract import validate
    topic, grade, chapter, goal, *_ = LESSONS[card_id]
    html = render(card_id)
    data = html.encode("utf8")
    record = {
        "id":"physics."+topic, "kind":"guided_lab", "card_id":card_id,
        "stage":"junior", "subject":"physics", "grade":grade, "chapter":chapter,
        "textbook":"人教版", "objective":goal, "schema":2,
        "version":"1.1.0", "min_engine":"1.0.0", "max_engine_exclusive":"2.0.0",
        "review":"pilot", "title":physics_labs.TOPICS[topic][0],
        "sha256":PINS[card_id],
        "files":[{"name":"index.html","size":len(data),"sha256":PINS[card_id]}],
    }
    return validate(record, {"index.html":data}, cards=CARDS), html


def catalog():
    for card_id in LESSONS:
        try:
            yield verified(card_id)[0]
        except (KeyError, ValueError, OSError):
            # A single unavailable teaching resource must not disable its peers.
            continue
