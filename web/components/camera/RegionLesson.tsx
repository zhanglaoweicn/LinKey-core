"use client"
import {useState,useRef,useEffect,useId,type PointerEvent} from "react"
import {createPortal} from "react-dom"
import TutorSpeakButton from "@/components/tutor/TutorSpeakButton"
import {StudyCoach} from "./StudyCoach"
import {getCues,type Cue} from "@/lib/page-watch"
import {bbox1000} from "@/lib/bbox"

type Point={x:number;y:number}
type Mark={a:Point;b:Point;tool:string;role:string;note:string}
const colors:Record<string,string>={"条件":"#0369a1","已知量":"#047857","求解目标":"#be123c"}
const tools=["矩形","箭头","高亮","圈选"]
export function segments(text:string){
 return text.split(/[，,。；;！？?!\n](?!\d)/).map(s=>s.trim()).filter(Boolean).slice(0,20)
}
export function markBounds(m:Mark){
 return {x:Math.min(m.a.x,m.b.x),y:Math.min(m.a.y,m.b.y),width:Math.abs(m.a.x-m.b.x),height:Math.abs(m.a.y-m.b.y)}
}
export default function RegionLesson({src,question="",bbox,cues}:{cues?:Cue[];src:string;question?:string;bbox?:number[]|null}){
 const [open,setOpen]=useState(false)
 const [size,resize]=useState({w:1000,h:750})
 const [marks,save]=useState<Mark[]>([])
 const [tool,choose]=useState(tools[0])
 const [role,label]=useState("条件")
 const [at,select]=useState(-1)
 const [zoom,focus]=useState(false)
 const [draft,draw]=useState<Mark|null>(null)
 const [failed,fail]=useState(false)
 const id=useId().replace(/:/g,"")
 const svg=useRef<SVGSVGElement>(null)
 const drag=useRef<number|null>(null)
 const trigger=useRef<HTMLButtonElement>(null)
 const current=marks[at]
 const lines=segments(question)
 const suggestions=getCues(question,cues)
 const [pending,pick]=useState<Cue|null>(null)
 const region=bbox1000(bbox)
 const {w,h}=size
 const unit=Math.max(w,h)/800
 const base=region?{x:region[0]*w/1000,y:region[1]*h/1000,width:region[2]*w/1000,height:region[3]*h/1000}:null
 const area=zoom&&current?markBounds(current):null
 const pad=unit*42
 const view=area?[area.x-pad,area.y-pad,area.width+2*pad,area.height+2*pad]:[0,0,w,h]
 function close(){setOpen(false);draw(null);drag.current=null;trigger.current?.focus()}
 useEffect(()=>{
  if(!open)return
  function esc(e:KeyboardEvent){if(e.key==="Escape"){e.stopImmediatePropagation();e.preventDefault();close()}}
  window.addEventListener("keydown",esc,true)
  return ()=>window.removeEventListener("keydown",esc,true)
 },[open])
 function point(e:PointerEvent<SVGSVGElement>){
  const matrix=svg.current?.getScreenCTM()
  if(!matrix)return null
  const {x,y}=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse())
  return {x:Math.max(0,Math.min(w,x)),y:Math.max(0,Math.min(h,y))}
 }
 function edit(update:Partial<Mark>){save(ms=>ms.map((m,i)=>i===at?{...m,...update}:m))}
 function begin(e:PointerEvent<SVGSVGElement>){
  if(zoom||failed||e.button!==0||drag.current!==null)return
  const a=point(e)
  if(!a)return
  drag.current=e.pointerId;e.currentTarget.setPointerCapture(e.pointerId)
  draw({a,b:a,tool,role:pending?.role||role,note:pending?.text||""})
 }
 function finish(e:PointerEvent<SVGSVGElement>){
  if(drag.current!==e.pointerId)return
  drag.current=null;draw(null)
  const b=point(e)
  if(!b||!draft)return
  const m={...draft,b}
  const box=markBounds(m)
  if((m.tool==="箭头"?Math.max(box.width,box.height):Math.min(box.width,box.height))<unit*4)return
  save([...marks,m]);select(marks.length);pick(null)
 }
 const button="rounded-lg border px-2 py-1.5 aria-pressed:bg-blue-700 aria-pressed:text-white disabled:opacity-40"
 return <>
 <button type="button" ref={trigger} className="rounded-lg border px-3 py-1 text-xs text-blue-600" onClick={()=>setOpen(true)}>标注讲解{marks.length?" · "+marks.length+" 步":""}</button>
 {open&&createPortal(<div role="dialog" aria-modal="true" aria-label="标注讲解" className="fixed inset-0 z-[11000] flex flex-col gap-2 bg-[var(--background)] p-4 text-sm text-[var(--foreground)]"
 onClick={e=>e.stopPropagation()} onKeyDown={e=>e.stopPropagation()}>
 <div className="flex items-center justify-between"><strong>标注讲解 · 拖动添加一步</strong><button type="button" autoFocus className={button} onClick={close}>返回原题</button></div>
 <div className="flex flex-wrap items-center gap-2">
 {tools.map(t=><button type="button" key={t} className={button} aria-pressed={tool===t} onClick={()=>{choose(t);focus(false)}}>{t}</button>)}
 <label>新标注 <select className="rounded border bg-[var(--background)] p-1" value={role} onChange={e=>{pick(null);label(e.target.value)}}>{Object.keys(colors).map(s=><option key={s}>{s}</option>)}</select></label>
 <button type="button" className={button} disabled={!current} onClick={()=>focus(!zoom)}>{zoom?"返回全图":"局部放大"}</button>
 <button type="button" className={button} disabled={!current} onClick={()=>{save(marks.filter((_,i)=>i!==at));select(Math.min(at,marks.length-2));focus(false)}}>删除本步</button>
 </div>
 {suggestions.length>0&&<div className="flex max-h-24 flex-wrap items-center gap-2 overflow-auto text-xs">
 <span>{pending?"拖框绑定，重复点击可取消":"读题建议 · 选片段后拖框，请核对"}</span>
 {suggestions.map((c,i)=><button type="button" className={button+" max-w-xs truncate"} key={i} title={c.text}
 aria-pressed={pending?.text===c.text} onClick={()=>{focus(false);pick(pending?.text===c.text?null:c)}}>{c.role} · {c.text}</button>)}
 </div>}
 <div className="relative min-h-0 flex-1 overflow-hidden rounded-xl bg-slate-100">
 <img hidden src={src} alt="" onLoad={e=>resize({w:e.currentTarget.naturalWidth,h:e.currentTarget.naturalHeight})} onError={()=>fail(true)}/>
 {failed?<p>题图加载失败，请返回重试。</p>:<svg className="h-full w-full touch-none" ref={svg} viewBox={view.join(" ")} aria-label="题图标注区"
 onPointerDown={begin} onPointerMove={e=>{if(draft&&drag.current===e.pointerId){const b=point(e);if(b)draw({...draft,b})}}}
 onPointerUp={finish} onPointerCancel={()=>{drag.current=null;draw(null)}}>
 <image href={src} width={w} height={h}/>
 {base&&<rect {...base} fill="none" stroke="#64748b" strokeWidth={unit*1.5} strokeDasharray={unit*6}/>}
 {(draft?[...marks,draft]:marks).map((m,i)=>{
  const {x,y,width,height}=markBounds(m),color=colors[m.role]
  const end=id+"tip"+i
  return <g key={i} opacity={i===at||m===draft?1:.32} stroke={color} strokeWidth={unit*2.5} fill="none">
   {m.tool==="箭头"?<><defs><marker id={end} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10Z" fill={color} stroke="none"/></marker></defs>
   <line x1={m.a.x} y1={m.a.y} x2={m.b.x} y2={m.b.y} markerEnd={"url(#"+end+")"}/></>:
   m.tool==="圈选"?<ellipse cx={x+width/2} cy={y+height/2} rx={width/2} ry={height/2}/>:
   <rect x={x} y={y} width={width} height={height} fill={m.tool==="高亮"?color:"none"} fillOpacity=".23"/>}
   <text x={x} y={Math.max(16*unit,y-3*unit)} paintOrder="stroke" stroke="white" fill={color} fontSize={15*unit}>{i+1} {m.role}</text>
  </g>
 })}
 </svg>}
 </div>
 {current&&<>
 <div className="flex flex-wrap items-center gap-2">
 <button type="button" className={button} disabled={at===0} onClick={()=>select(at-1)}>上一步</button>
 <span aria-live="polite">{at+1} / {marks.length} · {current.role}</span>
 <button type="button" className={button} disabled={at===marks.length-1} onClick={()=>select(at+1)}>下一步</button>
 {lines.length>0&&<select className="max-w-xs rounded border bg-[var(--background)] p-1" aria-label="关联题干" value="" onChange={e=>edit({note:e.target.value})}><option value="" disabled>选取题干片段</option>{lines.map((s,i)=><option key={i} value={s}>{s}</option>)}</select>}
 <input className="min-w-32 flex-1 rounded border bg-transparent p-2" aria-label="本步讲解" placeholder="写下这一步的思路" maxLength={500} value={current.note} onChange={e=>edit({note:e.target.value})}/>
 {question&&current.note.trim()&&<TutorSpeakButton key={at} text={current.role+"。"+current.note} label="朗读本步"/>}
 </div></>}
 {question&&<StudyCoach board activity={JSON.stringify([at,marks.length,current?.note])}
 tip={current?.role==="求解目标"?"把要求的量用自己的话说一遍，想一想它和哪个已知量有关。":current?"这个标注能告诉你什么？试着把它和目标连接起来。":"先找到题目要你解决的问题，选择求解目标，再把它圈出来。"}/>}
 <p className="text-xs opacity-75">标注仅在本次题图中保留，不修改读题原图。{question?"点击朗读会把本步文字交给语音服务。":"确认读题后可在题卡中关联题干和朗读。"}{zoom?" 放大中，返回全图可继续标注。":""}</p>
 </div>,document.body)}
 </>
}