"use client";
import {useEffect,useState} from "react";
import {readTeaching} from "@/lib/read-teaching";
import {dueFirst} from "@/lib/review-schedule";
import {LearningProfile} from "./LearningProfile";
import {PersonalPath} from "./PersonalPath";
import Link from "next/link";
import {apiFetch,apiUrl} from "@/lib/api";
import {useTutorProfile} from "@/components/tutor/TutorProfileProvider";
import {ReviewCard,readProgress} from "@/components/homework/TeachingPlanDialog";
import type {TeachingPlanResult} from "@/lib/homework-api";

type Node = {id:string;name:string;strength?:string;review?:string};
export type Learning = {
  title:string;
  review:TeachingPlanResult["review_card"];
  before:Node[];
  after:Node[];
  connections?:(Node & {kind:"contrast"|"related";reason:string})[];
};
type Row = {id:string; title:string; due:number; level:string; weak:boolean};

export function reviewRows(owner:string) {
  const prefix="linkey.review.v1/"+encodeURIComponent(owner)+"/";
  const result:Row[]=[];
  try {
    for(let i=0;i<localStorage.length;i++){
      const key=localStorage.key(i);
      if(!key?.startsWith(prefix))continue;
      const row=readProgress(key);
      const id=key.slice(prefix.length);
      if(!row || !/^[a-zA-Z0-9_-]{1,150}$/.test(id)) continue;
      result.push({id,title:typeof row.title==="string"?row.title:"",level:row.level,due:row.due,
        weak:row.level==="再练一次" || row.level==="提示后完成"});
    }
  } catch { return []; }
  return result.sort((a,b)=>a.due-b.due || a.id.localeCompare(b.id));
}
export default function TodayReview(){
  const {activeProfile}=useTutorProfile();
  return <Queue key={activeProfile.id} owner={activeProfile.id}/>;
}
export function Queue({owner}:{owner:string}){
  const [rows,setRows]=useState<Row[]>([]);
  const [now,time]=useState(0);
  const [filter,choose]=useState(0);
  const [limit,more]=useState(5);
  const [names,setNames]=useState<Record<string,string>>({});
  const [current,open]=useState("");
  const [loaded,show]=useState<Learning|null>(null);
  const [retry,again]=useState(0);
  const [error,fail]=useState(false);
  useEffect(()=>{
    const refresh=()=>{setRows(reviewRows(owner));time(Date.now())};
    refresh();
    const timer=setInterval(refresh,60000);
    const events=["focus","storage","linkey-progress"];
    events.forEach(e=>window.addEventListener(e,refresh));
    return ()=>{clearInterval(timer);events.forEach(e=>window.removeEventListener(e,refresh))};
  },[owner]);
  useEffect(()=>{
    if(!current)return;
    let ok=true;
    const controller=new AbortController();
    readTeaching<Learning>(apiUrl("/api/knowledge-cards/review/"+encodeURIComponent(current)),controller.signal)
      .then(data=>{if(ok){if(data?.review)show(data);else fail(true)}})
      .catch(()=>{if(ok)fail(true)});
    return ()=>{ok=false;controller.abort()};
  },[current,owner,retry]);
  const due=dueFirst(rows,now);
  const weak=rows.filter(r=>r.weak);
  const list=[due,weak,rows][filter];
  const visible=list.slice(0,limit);
  const missing=visible.filter(r=>!r.title && !names[r.id]).map(r=>r.id).join(",");
  useEffect(()=>{
    if(!missing)return;
    let ok=true;
    apiFetch(apiUrl("/api/knowledge-cards/review-labels"),{method:"POST",
      headers:{"Content-Type":"application/json"},body:JSON.stringify({ids:missing.split(",").slice(0,100)})})
      .then(r=>r.json()).then(data=>{if(ok && data.labels && Object.keys(data.labels).length)setNames(n=>({...n,...data.labels}))}).catch(()=>{});
    return ()=>{ok=false};
  },[missing]);
  function select(id:string){show(null);fail(false);open(id)}
  return <section className="lt-card space-y-3 p-4" aria-label="今日复习">
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="lt-section-title">今日复习</h2>
      <Link className="text-xs text-[var(--lt-blue)]" href="/tutor/knowledge-map">探索知识地图 →</Link></div>
    <LearningProfile key={owner} owner={owner} now={now}/>
    <div className="flex flex-wrap gap-2">{["已到期","需巩固","全部记录"].map((label,i)=>
      <button key={label} type="button" aria-pressed={filter===i} className="rounded-full border border-[var(--lt-line)] px-3 py-1.5 text-xs aria-pressed:bg-teal-700 aria-pressed:text-white"
        onClick={()=>{choose(i);more(5);select("")}}>{label} · {[due,weak,rows][i].length}</button>)}</div>
    {filter===0 && due.length>0 && <p className="text-xs">先复习逾期一天以上的卡片，再看薄弱项。建议先做 {Math.min(5,due.length)} 张。</p>}
    {!visible.length && !current && <p className="text-xs text-[var(--lt-muted)]">{!rows.length?"解题后打开「考点拆解」，完成知识卡自评，这里会列出复习计划。":filter===0?"暂时没有到期任务。下次复习 "+new Date(rows[0].due).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"}):"暂时没有需要巩固的自评记录。"}</p>}
    {visible.map(r=><button type="button" key={r.id} className="flex w-full flex-wrap items-center gap-2 rounded-lg bg-[var(--lt-surface-2)] px-3 py-2 text-left text-xs"
      onClick={()=>select(current===r.id?"":r.id)}>
      <span className="min-w-32 flex-1 font-medium">{r.title||names[r.id]||r.id}</span>
      <span>{r.level}</span><span className="text-[var(--lt-muted)]">{r.due<=now?"已到期":new Date(r.due).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"})}</span>
      <span className="text-[var(--lt-blue)]">{current===r.id?"收起":"复习 →"}</span></button>)}
    {limit<list.length && <button type="button" className="lt-btn" onClick={()=>more(limit+10)}>查看更多</button>}
    {current && (loaded?<LearningPanel key={current} data={loaded} owner={owner} id={current} close={()=>select("")}/>:error?
      <div role="alert">暂时无法读取知识卡。<button type="button" className="lt-btn" onClick={()=>{fail(false);again(n=>n+1)}}>重试当前卡片</button><button type="button" className="lt-btn" onClick={()=>select("")}>收起</button></div>:<p>正在读取知识卡…</p>)}
  </section>;
}
export function LearningPanel({data,owner,id,close}:{data:Learning;owner:string;id:string;close?:()=>void}){
  const [expanded,toggle]=useState(Boolean(close));
  function group(label:string,nodes:Node[]){
    return <div className="min-w-0 space-y-1"><span className="text-xs text-[var(--lt-muted)]">{label}</span>
      {nodes.length?nodes.map(n=><Link key={n.id} href={"/tutor/kp/"+encodeURIComponent(n.id)}
        className="block break-words rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-2 text-xs hover:border-teal-600">{n.name}{n.strength&&<span className="mt-1 block text-[var(--lt-muted)]">{n.strength==="hard"?"基础依赖":"建议顺序"} · {n.review==="human_reviewed"?"人工核对":n.id.startsWith("pilot61-")?"试学待审":"模型核对"}</span>}</Link>):<p className="text-xs">暂无已核对关系</p>}</div>;
  }
  return <section className="lt-card space-y-3 p-4">
    <div className="flex justify-between gap-2"><h2 className="lt-section-title">知识路径</h2>
      <Link className="text-xs text-[var(--lt-blue)]" href={"/tutor/knowledge-map?focus="+encodeURIComponent(id)}>全图定位 →</Link></div>
    <div className="grid items-center gap-2 text-center md:grid-cols-[1fr_auto_1fr_auto_1fr]">
      {group("先修",data.before)}<span aria-hidden className="rotate-90 text-teal-600 md:rotate-0">→</span>
      <div className="rounded-xl bg-teal-700 p-3 text-sm text-white"><p className="mb-1 text-xs">当前知识点</p>{data.title}</div>
      <span aria-hidden className="rotate-90 text-teal-600 md:rotate-0">→</span>{group("后续",data.after)}
    </div>
    {data.review && !expanded && <PersonalPath key={JSON.stringify([owner,id])} data={data} owner={owner} id={id}/>}
    {data.connections?.length ? <section className="space-y-2 rounded-xl border border-[var(--lt-line)] p-3 text-sm">
      <h3 className="font-semibold">辨析与关联</h3>
      <p className="text-xs text-[var(--lt-muted)]">先说说两者有什么不同或联系，再展开核对。试学建议待教研复核，不计掌握度。</p>
      {data.connections.map(item=><details key={id+":"+item.id} className="rounded-lg bg-[var(--lt-surface-2)] p-2">
        <summary className="cursor-pointer break-words">{item.kind==="contrast"?"易混辨析":"关联应用"} · {item.name}</summary>
        <p className="my-2">{item.reason}</p>
        <Link className="text-teal-700 underline" href={"/tutor/kp/"+encodeURIComponent(item.id)}>打开相关知识卡</Link>
      </details>)}
    </section>:null}
    {data.review && !close && <button className="lt-btn lt-btn-primary" onClick={()=>toggle(!expanded)}>{expanded?"收起自测":"开始自测"}</button>}
    {data.review && expanded && <ReviewCard key={owner+":"+id} owner={owner} cardId={id} card={data.review} before={data.before} question={data.review.check}
      title={data.title} close={close||(()=>toggle(false))} closeLabel={close?"结束复习":"收起练习"}/>}
  </section>;
}
