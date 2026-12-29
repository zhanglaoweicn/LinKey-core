"use client"
import {useEffect,useState} from "react"
import {apiUrl,apiFetch} from "@/lib/api"
import {attempts} from "@/lib/work-review"

type Prior={id:string;name:string;strength?:string}
type Prompt={check:string;answer:string}
type Context={owner:string;cardId:string;before:Prior[];level?:string;missed:boolean;error?:string;needed?:string;onHelp:()=>void}
export function decide(ctx:Context,flagged:boolean,level:(id:string)=>string|undefined){
 const weak=(s?:string)=>s==="再练一次"||s==="提示后完成"
 const rows=ctx.before.filter(n=>n.id!==ctx.cardId)
 const named=rows.find(n=>ctx.needed && n.name===ctx.needed)
 const prior=rows.find(n=>weak(level(n.id)))
 const reason=ctx.error?"你选中了易错步骤":ctx.missed?"本次辨析题选项需要核对":
  weak(ctx.level)?"本卡自评需要巩固":prior?"有先修卡自评需要巩固":flagged&&!ctx.level?"最近手写记录有待核对的疑点":""
 if(!reason)return null
 return {reason,prior:named||prior||rows.find(n=>n.strength==="hard")||rows[0]}
}
export function Repair(ctx:Context){
 const [target,pick]=useState("")
 const [task,set]=useState<Prompt|null>(null)
 const [draft,edit]=useState("")
 const [seen,show]=useState(false)
 const [failed,fail]=useState(false)
 const [done,finish]=useState(false)
 const [,refresh]=useState(0)
 useEffect(()=>{
  const change=()=>refresh(n=>n+1)
  window.addEventListener("linkey-progress",change)
  window.addEventListener("storage",change)
  return ()=>{window.removeEventListener("linkey-progress",change);window.removeEventListener("storage",change)}
 },[])
 const flagged=attempts(ctx.owner).reverse().find(r=>r.kp===ctx.cardId)?.flagged===true
 const decision=decide(ctx,flagged,id=>{
  try{return JSON.parse(localStorage.getItem("linkey.review.v1/"+encodeURIComponent(ctx.owner)+"/"+encodeURIComponent(id))||"null")?.level}
  catch{return undefined}
 })
 const id=decision?.prior?.id
 useEffect(()=>{
  if(!target||target!==id)return
  const controller=new AbortController()
  apiFetch(apiUrl("/api/knowledge-cards/review/"+encodeURIComponent(target)),{signal:controller.signal})
   .then(r=>r.json()).then(data=>{
    if(controller.signal.aborted)return
    if(data.review?.check&&data.review.answer)set(data.review)
    else fail(true)
   }).catch(()=>{if(!controller.signal.aborted)fail(true)})
  return ()=>controller.abort()
 },[target,id])
 if(!decision)return null
 const btn="rounded-lg border px-2 py-1 disabled:opacity-50"
 return <section className="space-y-2 rounded-xl border border-amber-500/40 p-3" aria-label="补强建议">
 <strong>补强建议 · {decision.reason}</strong>
 <p className="text-xs">这是一条练习建议，不计入掌握度。</p>
 {!id?<p>先用自己的话复述条件和目标，核对容易出错的一步，再换题验证。</p>:
 done?<p>回到当前知识点，试着解释刚才的依据，再换题独立练习。</p>:
 target!==id?<button className={btn} type="button" onClick={()=>{ctx.onHelp();set(null);edit("");show(false);fail(false);pick(id)}}>先练一题 · {decision.prior?.name}</button>:
 <>
 <p>先修练习 · {decision.prior?.name}</p>
 {failed?<p>暂时读不到先修题，请从知识路径打开该卡。</p>:!task?<p>正在读取先修题…</p>:<>
 <p>{task.check}</p>
 <textarea aria-label="先修作答" className="w-full rounded border bg-transparent p-2" maxLength={1500} value={draft} onChange={e=>edit(e.target.value)}/>
 <button type="button" className={btn} disabled={!draft.trim()} onClick={()=>show(true)}>核对先修答案</button>
 {seen&&<p>参考思路 · {task.answer}</p>}
 </>}
 <button type="button" className={btn} onClick={()=>{edit("");finish(true);pick("")}}>返回本题</button>
 </>}
 </section>
}
