"""Interactive qualitative redraw for paired gas-exchange scans."""
import json


def measure(data, *, crop=False):
    import cv2
    import numpy as np
    a = cv2.imdecode(np.frombuffer(data, np.uint8), 0)
    if a is None or a.size > 4000000:
        return
    H,W = a.shape
    rects = []
    for threshold in (170,180,160,150):
        rects = []
        for x,y,w,h,_ in cv2.connectedComponentsWithStats((a<threshold).astype("uint8"))[2][1:]:
            if .21*W<w<.43*W and .16*H<h<.6*H and 1.4<w/h<3:
                patch = a[y:y+h,x:x+w]<threshold
                col = int(patch.sum(0)[:int(w*.19)].argmax())
                if patch[:,col].sum()>.67*h and patch.sum(1).max()>.74*w:
                    rects.append(tuple(map(int,(x+col,y,w-col,h))))
        if len(rects)==2:
            break
    if len(rects)!=2:
        return
    rects.sort()
    (l,t,w,h),(r,b,v,u)=rects
    if abs(t-b)>h*.14 or r<l+w or abs(v-w)>w*.15 or abs(u-h)>h*.2:
        return
    curves=[]
    for x,y,width,height in rects:
        patch=a[y:y+height,x:x+width]
        # Verify the two transitions on the printed time axis before drawing.
        for frac in (.25,.75):
            c=round(width*frac)
            if (patch[:,c-3:c+4]<205).sum(0).max()<height*.45:
                return
        if (patch[round(height*.13):round(height*.49),round(width*.3):round(width*.7)]<135).sum()>width*.09:
            return
        vals=[]
        for i in range(49):
            c=round(width*max(.025,min(.97,i/48)))
            if 12<=i<=36:
                vals.append(0)
                continue
            stripe=patch[round(height*.055):round(height*.88),c-1:c+2]
            hits=np.flatnonzero((stripe<135).sum(1)>=1)
            vals.append(round(1-(int(hits[0])/height/.83),2) if len(hits) else 0)
        if min(vals[2],vals[-3])<.52 or vals[11]>.55:
            return
        curves.append([max(0,float(np.median(vals[max(0,k-1):k+2]))) for k in range(49)])
    if crop:
        left=max(0,l-.32*w)
        top=max(0,min(t,b)-.12*h)
        right=min(W,r+1.09*v)
        bottom=min(H,max(t+h,b+u)+.37*h)
        return dict(x=left/W,y=top/H,w=(right-left)/W,h=(bottom-top)/H)
    return curves


def render(question, attachments, session_id):
    if not ("气孔导度" in question and "吸收量" in question and len(attachments or [])==1):
        return
    from deeptutor.agents.video_lesson.question_figure import figure_from_attachments
    figure=figure_from_attachments(attachments)
    if not figure and session_id:
        url = str(getattr(attachments[0], "url", "") or "")
        if url.startswith(f"/files/attachments/{session_id}/"):
            import base64
            from deeptutor.services.llm.multimodal import _resolve_local_attachment_url
            resolved = _resolve_local_attachment_url(url)
            if resolved:
                figure = (base64.b64decode(resolved[0]), resolved[1])
    if not figure:
        return
    curves=measure(figure[0])
    if not curves:
        return
    return PAGE.replace("__DATA__",json.dumps(curves))

PAGE = """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><style>
*{box-sizing:border-box}body{margin:0;padding:16px;font:15px/1.6 "Microsoft YaHei",sans-serif;color:#142f48;background:white}
header,footer{display:flex;align-items:center;gap:12px;flex-wrap:wrap}strong{font-size:19px}small{color:#516780}
svg{display:block;width:100%;margin:8px auto}button{cursor:pointer;background:#edf3ff;color:#154cb0;border:1px solid #bcd1f6;padding:6px 12px;border-radius:8px}input{flex:1;min-width:100px;accent-color:#146e91}
#note{padding:10px 14px;background:#eff8f6;border-radius:10px;margin-top:12px}
</style><body><header><strong>气孔开合与碳吸收</strong><small>据原图重绘 · 相对趋势，非精确读数</small></header>
<svg viewBox="0 0 760 340" role="img" aria-label="上下两条曲线共用时间轴，阴影表示黑暗"></svg>
<footer><button id="night">看夜间</button><button id="day">看白天</button><input aria-label="时间" type="range" min="0" max="48" value="4"><b id="hour"></b><button id="reset">重置</button></footer>
<div id="note" aria-live="polite"></div><script>
const series=__DATA__,svg=document.querySelector('svg'),slider=document.querySelector('input');
const add=(tag,attrs,text)=>{let n=document.createElementNS("http://www.w3.org/2000/svg",tag);for(let k in attrs)n.setAttribute(k,attrs[k]);if(text)n.textContent=text;svg.append(n);return n};
const label=(x,y,t,c="#40546b")=>add("text",{x,y,fill:c,"font-size":16,"text-anchor":"middle"},t);
for(let [x,w,t,c] of [[108,156,'黑暗','#e2ebf7'],[264,312,'光照','#fff5d9'],[576,156,'黑暗','#e2ebf7']]){
add("rect",{x,y:8,width:w,height:296,fill:c,rx:4});label(x+w/2,31,t)}
for(let i=0;i<5;i++){let x=108+i*156;add("path",{d:"M"+x+" 40V305",stroke:"#bfcbdb","stroke-dasharray":"4 4"});label(x,326,6*i+"时")}
const dots=series.map((arr,i)=>{let y=156+140*i,c=i?'#0c8478':'#265fca';
label(54,y-60,i?"气孔导度":"CO₂吸收量",c);label(91,y+6,"0");
add("path",{d:"M108 "+(y-110)+"V"+y+"H732",stroke:"#687e99",fill:"none"});
add("polyline",{points:arr.map((v,k)=>(108+k*13)+","+(y-108*v)).join(" "),stroke:c,fill:"none","stroke-width":4,"stroke-linejoin":"round"});
return add("circle",{r:7,fill:c,stroke:"white","stroke-width":3})});
let line=add("path",{stroke:"#304155","stroke-dasharray":"5 4"});
function show(k){slider.value=k;line.setAttribute("d","M"+(108+k*13)+" 40V305");
dots.forEach((n,i)=>{n.setAttribute("cx",108+k*13);n.setAttribute("cy",156+i*140-series[i][k]*108)});
document.getElementById("hour").textContent=String(Math.floor(k/2)).padStart(2,"0")+(k%2?":30":":00");
document.getElementById("note").textContent=k===12||k===36?"明暗交替处，注意两条曲线的变化方向。":k>12&&k<36?"白天两项接近零。外界净吸收少，不等于呼吸停止。暗反应可利用夜间暂存的碳及呼吸释放的 CO₂。":"黑暗阶段，气孔导度与 CO₂ 净吸收量同步变化。结合白天的低值，可推测夜间吸收的碳会暂时储存。"}
document.getElementById("reset").onclick=()=>show(4);slider.oninput=()=>show(+slider.value);document.getElementById("night").onclick=()=>show(42);document.getElementById("day").onclick=()=>show(24);show(4)
</script></body></html>"""
