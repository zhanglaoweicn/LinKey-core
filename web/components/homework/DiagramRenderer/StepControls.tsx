"use client";

import {useState,useEffect,type ReactNode} from "react";

export function StepControls({ count, position, action, hint, onChange, interrupted=false, children }: {
  count: number;
  position: number | null;
  action: string;
  hint: string;
  onChange: (value: number | null) => void;
  interrupted?: boolean;
  children?: ReactNode;
}) {
  const [playing,play]=useState(false);
  const [delay,speed]=useState(5000);
  function jump(n:number|null){play(false);onChange(n)}
  useEffect(()=>{
    if(!playing)return;
    if(interrupted||position===null||position>=count||document.hidden){play(false);return}
    const pause=()=>play(false);
    const timer=window.setTimeout(()=>onChange(position+1),delay);
    document.addEventListener("visibilitychange",pause);
    window.addEventListener("blur",pause);
    return ()=>{
      clearTimeout(timer);
      document.removeEventListener("visibilitychange",pause);
      window.removeEventListener("blur",pause);
    };
  },[playing,interrupted,position,count,delay,onChange]);
  const button = "rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-800 disabled:opacity-50";
  return <div className="my-2 flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 p-2 text-left text-sm text-slate-800 print:hidden">
    {count > 0 && (position === null ?
      <button type="button" className={button} onClick={() => jump(0)}>{action}</button> :
      <>
        <span className="w-full px-1 font-medium text-teal-800" aria-live="polite">{hint}</span>
        <input className="w-full accent-teal-700" type="range" aria-label="板书进度" aria-valuetext={hint}
          min={0} max={count} value={position} onChange={e=>jump(Number(e.target.value))}/>
        <button type="button" className={button} disabled={interrupted} onClick={()=>{
          if(position===count)onChange(0);
          play(!playing);
        }}>{playing?"暂停板书":position===count?"从头回放":"自动板书"}</button>
        <select aria-label="每步停留时间" className={button} value={delay} onChange={e=>speed(Number(e.target.value))}>
          {[3,5,10].map(n=><option key={n} value={n*1000}>每步 {n} 秒</option>)}
        </select>
        <button type="button" className={button} disabled={!position} onClick={() => jump(position-1)}>上一步</button>
        {position < count && <button type="button" className="rounded-lg bg-teal-700 px-3 py-1.5 text-white" onClick={() => jump(position+1)}>下一步</button>}
        <button type="button" className={button} onClick={() => jump(null)}>显示全部</button>
      </>)}
    {children}
  </div>;
}
