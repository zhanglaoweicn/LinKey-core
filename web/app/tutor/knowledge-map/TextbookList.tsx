"use client"
import Link from "next/link"
import {useState} from "react"
import {apiFetch,apiUrl} from "@/lib/api"
type Book={id:string;edition:string;grade:string;title:string;items:{id:string;title:string;chapter:string;section:string}[]}
export function TextbookList({stage,name}:{stage:string;name:string}){
 const [books,set]=useState<Book[]>()
 const [id,pick]=useState("")
 const [chapter,select]=useState("")
 const [error,fail]=useState(false)
 const [busy,wait]=useState(false)
 const [unmapped,count]=useState(0)
 async function read(){
  wait(true);fail(false)
  try{
   const params=new URLSearchParams({books:"true",band:stage,discipline:name})
   const response=await apiFetch(apiUrl("/api/knowledge-cards?"+params))
   const data=await response.json()
   if(!response.ok||!Array.isArray(data.books))throw Error()
   set(data.books);pick(data.books[0]?.id||"");count(data.unmapped)
  }catch{fail(true)}finally{wait(false)}
 }
 const book=books?.find(b=>b.id===id)
 const chapters=Array.from(new Set(book?.items.map(i=>i.chapter)))
 const selected=chapter||chapters[0]
 const cls="max-w-full rounded-md border bg-[var(--background)] p-1.5"
 if(!books)return <button type="button" className={cls} disabled={busy} onClick={read}>{busy?"正在核对教材…":error?"教材读取失败，点击重试":"按教材版本和章节查卡"}</button>
 return <div className="mb-2 space-y-2 rounded-lg border p-2">
 <p>{books.length?"本机候选映射，需对照手中教材核实。":"此学科暂无可用教材映射。"}未对齐 {unmapped} 张。可继续按下方原始标签浏览。</p>
 {book&&<>
 <select aria-label="教材版本与册别" className={cls} value={id} onChange={e=>{pick(e.target.value);select("")}}>
 {books.map(b=><option key={b.id} value={b.id}>{b.edition} · {b.grade} · {b.title}</option>)}</select>
 <select aria-label="教材章节" className={cls} value={selected} onChange={e=>select(e.target.value)}>
 {chapters.map(c=><option key={c}>{c}</option>)}</select>
 {book.items.filter(i=>i.chapter===selected).map(i=><Link key={JSON.stringify([i.id,i.section])}
 className="block rounded px-2 py-1 text-teal-700 hover:bg-teal-500/10" href={"/tutor/kp/"+encodeURIComponent(i.id)}>{i.section||"章级映射"} · {i.title}</Link>)}
 </>}
 </div>
}