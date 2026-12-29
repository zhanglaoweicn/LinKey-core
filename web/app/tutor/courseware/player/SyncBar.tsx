"use client";
import {useState} from "react";
type Chapter={frame:number;index:number;title:string};
type Player={pause:()=>void;seekTo:(frame:number)=>void;play:()=>void};
export function replay(source:Window|null|undefined,start:number){
 if(!source||!Number.isSafeInteger(start)||start<0)return false;
 try{
   const player=(source as Window & {__lkPlayerRef?:Player}).__lkPlayerRef;
   if(!player||source.document.querySelector("dialog[open]"))return false;
   player.pause();
   player.seekTo(start);
   player.play();
   return true;
 }catch{return false}
}
export function SyncBar<T extends Chapter>({chapters,current,line,source,jump,clear}:{
 chapters:T[];current:T;line?:string;source:()=>Window|null|undefined;
 jump:(chapter:T)=>void;clear:(start:number)=>void;
}){
 const [notice,set]=useState("");
 const i=chapters.indexOf(current);
 function go(target:T){
   if(replay(source(),target.frame)){
     clear(target.frame);
     set("");
   }else{
     set("当前课件无法直接控制，请关闭板书或使用章节列表定位。");
   }
 }
 if(i<0)return null;
 const button="rounded-lg border px-3 py-1 disabled:opacity-40";
 return <section className="my-2 space-y-2 rounded-xl border p-3 text-sm" aria-label="讲解同步">
  <p aria-live="polite" className="break-words">第 {current.index} 步 · {line||current.title}</p>
  <div className="flex flex-wrap gap-2">
   <button type="button" className={button} disabled={!i} onClick={()=>go(chapters[i-1])}>上一段讲解</button>
   <button type="button" className={button} onClick={()=>go(current)}>重听本步</button>
   <button type="button" className={button} disabled={i===chapters.length-1} onClick={()=>go(chapters[i+1])}>下一段讲解</button>
  </div>
  {notice&&<p role="status">{notice}<button type="button" className={button} onClick={()=>jump(current)}>重新加载本步</button></p>}
 </section>
}