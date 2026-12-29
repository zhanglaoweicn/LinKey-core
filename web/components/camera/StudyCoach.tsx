"use client"
import {useEffect,useState,useRef} from "react"
import TutorSpeakButton from "@/components/tutor/TutorSpeakButton"
import {speechBusy} from "@/lib/speech-focus"

type Phase="off"|"watch"|"offer"|"wait"|"hint"|"paused"
export function StudyCoach({activity,blocked=false,tip,onHelp,camera=false,board=false}:{
 activity:number|string;blocked?:boolean;tip:string;onHelp?:()=>void;camera?:boolean;board?:boolean
}){
 const [phase,set]=useState<Phase>("off")
 const [delay,choose]=useState(60)
 const [writing,mark]=useState(false)
 const root=useRef<HTMLDivElement>(null)
 const last=useRef(0)
 const count=useRef(0)
 const next=useRef(0)
 const running=phase!=="off"&&phase!=="paused"
 function start(){
  last.current=Date.now();mark(false);set("watch")
 }
 function ask(){
  set("hint");onHelp?.()
 }
 useEffect(()=>{
  if(!running)return
  last.current=Date.now()
  mark(true)
  set("watch")
  const t=setTimeout(()=>mark(false),3500)
  return ()=>clearTimeout(t)
 },[activity])
 useEffect(()=>{
  if(!running)return
  const reset=()=>{
   last.current=Date.now()
   if(phase==="offer")set("watch")
  }
  document.addEventListener("visibilitychange",reset)
  const tick=setInterval(()=>{
   const now=Date.now()
   if(blocked||document.hidden||speechBusy()||root.current?.closest("details:not([open])")||
      !board&&document.querySelector('[aria-label="题图标注区"]')){
    reset();return
   }
   if(phase==="wait"&&now>=next.current){start();return}
   if(phase!=="watch"||now-last.current<delay*1000||now<next.current||count.current>=2)return
   count.current++
   next.current=now+120000
   set("offer")
  },1000)
  return ()=>{clearInterval(tick);document.removeEventListener("visibilitychange",reset)}
 },[running,phase,delay,blocked,board])
 const btn="rounded-md border border-current/30 px-2 py-1"
 return <div ref={root} className={"flex flex-wrap items-center gap-2 text-xs "+(camera?"absolute left-3 top-3 z-10 max-w-[93%] rounded-xl bg-black/80 p-2 text-white":"my-2 rounded-lg bg-blue-500/10 p-2")}>
 {phase==="off"?<button type="button" className={btn} onClick={()=>{count.current=0;next.current=0;start()}}>开启陪学提醒</button>:<>
 {phase==="paused"?<button type="button" className={btn} onClick={start}>恢复陪学</button>:<>
 {phase==="watch"&&<>
 <span>{blocked?"等待画面稳定":writing?(camera?"画面有变化":"正在书写"):count.current>=2?"安静陪学，按需提示":"留给你思考"}</span>
 <select aria-label="安静多久后询问" className="rounded bg-white px-1 py-1 text-slate-900" value={delay} onChange={e=>{choose(Number(e.target.value));start()}}>
 {[30,60,120].map(n=><option key={n} value={n}>{n} 秒后询问</option>)}</select></>}
 {phase==="offer"&&<span role="status">需要一点提示吗？</span>}
 {phase==="wait"&&<span>继续思考，至少两分钟内不提醒</span>}
 {phase==="hint"?<>
 <span role="status">{tip}</span>
 <TutorSpeakButton text={tip} label="朗读提示"/>
 <button className={btn} type="button" onClick={start}>继续练习</button></>:<>
 <button type="button" className={btn} onClick={ask}>看提示</button>
 {phase!=="wait"&&<button type="button" className={btn} onClick={()=>{next.current=Date.now()+120000;set("wait")}}>再想想</button>}</>}
 <button type="button" className={btn} onClick={()=>set("paused")}>暂停陪学</button>
 </>}
 <button type="button" className={btn} onClick={()=>set("off")}>关闭提醒</button>
 </>}
 </div>
}