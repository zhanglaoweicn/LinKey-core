"use client"
import {StudyCoach} from "./StudyCoach"
import {useState,useEffect} from "react"
import type {HomeworkProblem} from "@/lib/homework-api"
import {getActiveChildId} from "@/lib/tutor-profile-api"
import {learningEvent} from "@/lib/learning-event"
import {attempts,linesOf,inspect,arithmetic,record,prompts,type Attempt} from "@/lib/work-review"

export function WorkReview({problem:p}:{problem:HomeworkProblem}){
 const [owner]=useState(()=>getActiveChildId())
 const [text,write]=useState(()=>p.work_review?.steps.join("\n")||p.answer_text||"")
 const [level,hint]=useState(0)
 const [assisted,help]=useState(false)
 const [checked,check]=useState(false)
 const [saved,done]=useState("")
 const [kp,setKp]=useState("")
 const tags=p.kp_tags?.filter(t=>t.kp_id)||[]
 const lines=linesOf(text)
 const issue=inspect(lines,p.work_review)
 const matched=lines.filter(l=>arithmetic(l)===true).length
 const ownerNow=getActiveChildId()
 if(ownerNow!==owner)return null
 function commit(){
  if(!owner||owner!==getActiveChildId()||!checked||!kp||saved||!lines.length)return
  if(record(owner,{kp,at:Date.now(),mode:assisted?"提示后练习":"独立尝试",count:lines.length,flagged:!!issue})){
   learningEvent(owner,"work_review","attempt_only",lines.length)
   done("已记录尝试，未自动调整掌握度")
  }else done("无法保存，请检查本机存储")
 }
 return <details className="rounded-lg border p-2 text-xs">
 <summary className="cursor-pointer font-medium">检查手写步骤 · {lines.length?lines.length+" 行":"补录过程"}</summary>
 <p className="my-2">请对照原图核对手写内容，每行一步。修改后只做本地简单等式核对。</p>
 <textarea className="w-full rounded border bg-transparent p-2" aria-label="手写步骤" rows={4} maxLength={4000} value={text} disabled={!!saved}
 onChange={e=>{write(e.target.value);hint(0);check(false)}}/>
 {!saved&&<StudyCoach activity={text} onHelp={()=>{help(true);check(false);if(issue)hint(n=>Math.max(1,n))}}
 tip={issue?"回看第 "+(issue.index+1)+" 步。"+prompts[issue.reason][Math.min(level,1)]:"读一遍问题，标出条件与目标，再写出下一步的依据。可在题卡打开标注讲解。"}/>}
 {lines.length>0&&<>
 <ol className="max-h-36 overflow-auto">{lines.map((line,i)=><li key={i} className={issue?.index===i?"font-semibold text-amber-700":""}>{i+1}. {line}</li>)}</ol>
 <p role="status" className="my-2">{issue?"首个疑点 · 第 "+(issue.index+1)+" 步 · "+issue.reason+"（"+issue.source+"）":"未定位到明确疑点"}。已核对相等的简单算式 {matched} 行，不能据此判断整题正确。</p>
 {issue&&<>{prompts[issue.reason].slice(0,level).map(s=><p key={s}>{s}</p>)}
 {level<2&&<button type="button" className="text-blue-600" onClick={()=>{hint(level+1);help(true);check(false)}}>{level?"再给一点提示":"给我一个提示"}</button>}</>}
 {tags.length>0&&owner&&!saved&&<div className="mt-2 flex flex-wrap items-center gap-2">
 <select className="max-w-full rounded border bg-[var(--background)]" aria-label="关联知识点" value={kp} onChange={e=>{setKp(e.target.value);check(false)}}>
 <option value="">选择关联知识点</option>{tags.map((t,i)=><option key={i} value={t.kp_id}>{t.label||t.kp_id}</option>)}</select>
 <label><input type="checkbox" checked={checked} onChange={e=>check(e.target.checked)}/>{assisted?"已核对，按提示后练习记录":"已核对，这是我独立完成的尝试"}</label>
 <button type="button" className="rounded border px-2 py-1 disabled:opacity-40" disabled={!kp||!checked} onClick={commit}>记录到本机</button></div>}
 {!tags.length&&<p>暂无匹配知识点，仅供核对。</p>}
 {saved&&<p>{saved}</p>}
 {kp&&<a className="text-blue-600" href={"/tutor/knowledge-map?focus="+encodeURIComponent(kp)}>查看知识点和复习记录</a>}
 </>}
 </details>
}

export function WorkEvidence({owner,kp}:{owner:string;kp:string}){
 const [row,set]=useState<Attempt>()
 useEffect(()=>{set(attempts(owner).reverse().find(a=>a.kp===kp))},[owner,kp])
 if(!row)return null
 return <p className="text-xs">最近手写记录 · {row.mode} · {row.count} 步 · {row.flagged?"建议复查疑点":"待独立复测"}（未计入掌握度）</p>
}