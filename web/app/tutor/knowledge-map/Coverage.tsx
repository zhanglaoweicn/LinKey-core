"use client"
import {TextbookList} from "./TextbookList"
import {useState} from "react"
import {apiFetch,apiUrl} from "@/lib/api"
type Row={stage:string;stageName:string;name:string;count:number;status:string;seed:number;pilot:number;grades:Record<string,Record<string,number>>}
export function Coverage({stage}:{stage:string}){
 const [rows,set]=useState<Row[]>()
 const [filter,choose]=useState(stage||"primary")
 const [error,fail]=useState(false)
 const [busy,wait]=useState(false)
 const [open,show]=useState(false)
 async function read(){
  wait(true);fail(false)
  try{
   const response=await apiFetch(apiUrl("/api/knowledge-cards?coverage=true"))
   const data=await response.json()
   if(!response.ok||!Array.isArray(data.rows))throw Error()
   set(data.rows)
  }catch{fail(true)}finally{wait(false)}
 }
 return <div className="mt-2 text-xs">
 <button type="button" aria-expanded={open} className="rounded-xl border px-3 py-1" onClick={()=>{
  if(!open&&!rows&&!busy)void read()
  show(!open)
 }}>{open?"收起课程清单":"查看各学段课程清单"}</button>
 {open&&<div className="mt-2 max-h-[30vh] overflow-y-auto rounded-xl bg-[var(--lt-surface-2)] p-3">
 <div className="flex gap-2">{[["primary","小学"],["junior","初中"],["senior","高中"]].map(([k,s])=>
 <button type="button" key={k} aria-pressed={filter===k} className="rounded-lg border px-3 py-1 aria-pressed:bg-teal-700 aria-pressed:text-white" onClick={()=>choose(k)}>{s}</button>)}</div>
 <p className="my-2">按本机卡片统计，数量不代表课标完成度。试学卡待教研审核，课程设置因地区而异。</p>
 {busy&&"正在核对…"}{error&&<button type="button" onClick={read}>读取失败，点击重试</button>}
 {rows?.filter(r=>r.stage===filter).map(r=>r.count?<details key={filter+r.name} className="border-b py-2">
 <summary className="cursor-pointer">{r.name} · {r.count} 张 · {r.status}</summary>
 <p className="py-1">试学 {r.pilot} 张，标为初稿 {r.seed} 张（可能重叠）</p>
 <TextbookList stage={filter} name={r.name}/>
 {Object.entries(r.grades).map(([g,chapters])=><details className="ml-4 py-1" key={g}>
 <summary className="cursor-pointer">{g} · {Object.keys(chapters).length} 个章节标签</summary>
 {Object.entries(chapters).map(([c,n])=><p key={c} className="ml-4 py-1">{c} · {n} 张</p>)}</details>)}
 </details>:<p className="py-1 opacity-70" key={filter+r.name}>{r.name} · 暂无独立卡</p>)}
 </div>}
 </div>
}