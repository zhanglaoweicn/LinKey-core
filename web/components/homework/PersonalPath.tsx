"use client"
import {useState,useEffect} from "react"
import Link from "next/link"
import {apiFetch,apiUrl} from "@/lib/api"
import type {Learning} from "./TodayReview"
import {readProgress} from "./TeachingPlanDialog"
import {attempts} from "@/lib/work-review"

type Step={id:string;name:string;action:string;why:string;transfer:boolean}
export function plan(data:Learning,id:string,rating:(id:string)=>string|undefined,flagged:boolean){
 const weak=(key:string)=>["提示后完成","再练一次"].includes(rating(key)||"")
 const seen=new Set([id])
 const steps:Step[]=[]
 const prior=data.before.find(n=>n.id!==id&&weak(n.id))||
   (weak(id)||flagged?data.before.find(n=>n.id!==id&&n.strength==="hard")||data.before.find(n=>n.id!==id):undefined)
 if(prior){
  seen.add(prior.id)
  steps.push({...prior,action:"补基础",why:weak(prior.id)?"先修卡上次需要巩固":"先核对本题依赖的基础",transfer:false})
 }
 const repeat=["独立完成","复测通过"].includes(rating(id)||"")&&!flagged
 steps.push({id,name:data.title,action:repeat?"换题验证":"回到核心",why:flagged?"最近的手写记录有待核疑点":weak(id)?"上次自评需要帮助":repeat?"根据自评尝试变式":"先独立说明解题依据",transfer:repeat})
 const related=(data.connections||[]).filter(n=>!seen.has(n.id))
 const choices=[...related,...data.after.filter(n=>!seen.has(n.id))]
 const next=choices.find(n=>weak(n.id))||choices.find(n=>!rating(n.id))||choices[0]
 if(next){
  const relation=related.find(n=>n.id===next.id)
  steps.push({id:next.id,name:next.name,transfer:true,action:relation?.kind==="contrast"?"辨析迁移":"关联迁移",
    why:relation?.kind==="contrast"?"比较两题最容易混淆的条件":relation?"在相关情境中应用刚才的方法":"尝试后续知识点，说明如何用到当前概念"})
 }else if(!repeat&&data.review?.transfer_answer&&data.review.transfer&&data.review.transfer!==data.review.check){
  steps.push({id,name:data.title,action:"同点变式",why:"换个情境再独立试一次",transfer:true})
 }
 return steps
}

export function PersonalPath({data,id,owner}:{data:Learning;id:string;owner:string}){
 const [steps,set]=useState<Step[]>([])
 const [pos,move]=useState(0)
 const step=steps[pos]
 function start(){
  const flagged=attempts(owner).reverse().find(a=>a.kp===id)?.flagged===true
  set(plan(data,id,k=>readProgress("linkey.review.v1/"+encodeURIComponent(owner)+"/"+encodeURIComponent(k))?.level,flagged))
  move(0)
 }
 if(!steps.length)return <button type="button" className="rounded-xl border px-3 py-2 text-sm" onClick={start}>按我的记录安排练习</button>
 return <section className="space-y-2 rounded-xl border border-teal-600/40 p-3 text-sm">
 <div className="flex justify-between"><strong>我的练习路径</strong><button type="button" onClick={()=>set([])}>结束路径</button></div>
 <p className="text-xs">依据本机自评、手写疑点及知识关系推荐。练习不自动评分，离开步骤会清除草稿。</p>
 <ol className="flex flex-wrap gap-1">{steps.map((s,i)=><li key={i}>
 <button type="button" aria-pressed={pos===i} className="rounded-lg border p-2 text-xs aria-pressed:bg-teal-700 aria-pressed:text-white" onClick={()=>move(i)}>{i+1} · {s.action}</button>
 </li>)}</ol>
 {step?<Exercise key={pos} step={step} local={step.id===id?data:undefined} last={pos===steps.length-1} next={()=>move(pos+1)}/>:
 <div>已到路径末尾。可回到知识卡自测，记录本次表现。</div>}
 </section>
}

function Exercise({step,local,next,last}:{step:Step;local?:Learning;next:()=>void;last:boolean}){
 const [task,show]=useState(local)
 const [error,fail]=useState(false)
 const [draft,edit]=useState("")
 const [seen,reveal]=useState(false)
 useEffect(()=>{
  if(local)return
  const ac=new AbortController()
  apiFetch(apiUrl("/api/knowledge-cards/review/"+encodeURIComponent(step.id)),{signal:ac.signal})
   .then(r=>r.json()).then(d=>{if(!ac.signal.aborted)d?.review?show(d):fail(true)})
   .catch(()=>{if(!ac.signal.aborted)fail(true)})
  return ()=>ac.abort()
 },[step.id,local])
 const card=task?.review
 const variant=step.transfer&&card?.transfer&&card.transfer_answer&&card.transfer!==card.check
 const question=variant?card?.transfer:card?.check
 const answer=variant?card?.transfer_answer:card?.answer
 const btn="rounded-lg border px-2 py-1 disabled:opacity-40"
 return <div className="space-y-2"><p className="font-semibold">{step.name}</p><p>{step.why}</p>
 {error||(task&&(!question||!answer))?<p>本机暂无完整练习，可打开知识卡或跳过。</p>:!task?<p>正在读取本机练习…</p>:<>
 <p>{variant?"变式练习":"基础练习"} · {question}</p>
 <textarea className="w-full rounded border bg-transparent p-2" aria-label="路径作答" placeholder="写下思路，说明用到了什么条件" maxLength={1600} value={draft} onChange={e=>edit(e.target.value)}/>
 <button type="button" className={btn} disabled={!draft.trim()} onClick={()=>reveal(true)}>核对路径答案</button>
 {seen&&<p>参考思路 · {answer}</p>}
 </>}
 <div className="flex items-center justify-between gap-2"><Link href={"/tutor/kp/"+encodeURIComponent(step.id)}>查看此知识卡</Link>
 <button className={btn} type="button" onClick={next}>{seen?(last?"结束这组练习":"进入下一题"):"跳过本题"}</button></div>
 </div>
}