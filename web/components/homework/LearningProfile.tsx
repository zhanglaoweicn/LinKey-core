"use client";
import {useState,useEffect} from "react";
import {attempts} from "@/lib/work-review";

type Day={date:string;solo:number;help:number;rating:number;other:number};
export function historyDays(owner:string,span:7|30,now=Date.now()){
 const start=new Date(now);
 start.setHours(0,0,0,0);
 start.setDate(start.getDate()-span+1);
 const days=new Map<number,Day>();
 function add(at:number,key:Exclude<keyof Day,"date">){
   if(!Number.isSafeInteger(at)||at<start.getTime()||at>now)return;
   const date=new Date(at);
   const time=date.setHours(0,0,0,0);
   const day=days.get(time)??{date:date.toLocaleDateString("zh-CN"),solo:0,help:0,rating:0,other:0};
   day[key]++;
   days.set(time,day);
 }
 if(owner){
   for(const row of attempts(owner).slice(-100)){
     if(row.kp && row.count>0)add(row.at,row.mode==="独立尝试"?"solo":"help");
   }
   try{
     const feed=JSON.parse(localStorage.getItem("linkey.activity.v1/"+encodeURIComponent(owner))||"[]");
     if(Array.isArray(feed))for(const e of feed.slice(-100)){
       if(typeof e?.kind!=="string"||!e.kind||e.kind==="work_review")continue;
       if(e.evidence==="self_rating")add(e.at,"rating");
       if(e.evidence==="interaction"||e.evidence==="attempt_only")add(e.at,"other");
     }
   }catch{/* Keep valid work history available. */}
 }
 return [...days.entries()].sort(([a],[b])=>b-a).map(([,day])=>day);
}
export function LearningProfile({owner,now}:{owner:string;now:number}){
 const [span,choose]=useState<7|30>(7);
 const [visible,toggle]=useState(false);
 const [,tick]=useState(0);
 useEffect(()=>{
   const update=()=>tick(t=>t+1);
   window.addEventListener("linkey-activity",update);
   return ()=>window.removeEventListener("linkey-activity",update);
 },[]);
 const days=visible?historyDays(owner,span):[];
 return <div className="space-y-2 text-sm">
   <button type="button" aria-expanded={visible} onClick={()=>toggle(!visible)} className="font-medium text-[var(--lt-blue)]">本机学习档案 {visible?"▴":"▾"}</button>
   {visible && now>0 && <div className="space-y-2 rounded-xl border p-3">
     {([7,30] as const).map(n=><button key={n} type="button" aria-pressed={span===n} className="mr-2 rounded-full border px-3 py-1 aria-pressed:bg-blue-100 aria-pressed:text-blue-900" onClick={()=>choose(n)}>近 {n} 天</button>)}
     <p aria-live="polite">{days.length?"有记录的天数 "+days.length:"这段时间还没有学习记录"}</p>
     {days.length>0 && <div className="max-h-60 overflow-auto"><table className="w-full text-center text-xs">
       <caption>每日记录次数</caption>
       <thead><tr>{["日期","独立手写","提示手写","自评","其他互动"].map(h=><th key={h} scope="col">{h}</th>)}</tr></thead>
       <tbody>{days.map(d=><tr key={d.date} className="border-t"><th scope="row" className="py-2">{d.date}</th><td>{d.solo}</td><td>{d.help}</td><td>{d.rating}</td><td>{d.other}</td></tr>)}</tbody>
     </table></div>}
     <p className="text-xs">仅统计当前学生在本机最近各 100 条手写和活动记录。尝试与自评不代表答对或掌握。可在下方选择需巩固的卡片继续练习。</p>
   </div>}
 </div>;
}