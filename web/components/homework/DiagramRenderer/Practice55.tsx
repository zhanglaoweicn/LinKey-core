"use client";
import {useState} from "react";

export function ChoiceCheck({prompt,choices,answer,hint,reason,advance}:{
  prompt:string;choices:string[];answer:string;hint:string;reason:string;advance?:()=>void
}){
  const [pick,setPick]=useState("");
  const [tries,setTries]=useState(0);
  const solved=pick===answer;
  if(choices.length<2||!choices.includes(answer))return null;
  return <div className="my-2 rounded-xl border p-3 text-sm">
    <p>{prompt}</p>
    <div className="my-2 flex flex-wrap gap-2">{choices.map(c=><button key={c} type="button"
      className="rounded-lg border px-3 py-1 aria-pressed:bg-teal-700 aria-pressed:text-white"
      aria-pressed={pick===c} disabled={solved} onClick={()=>{setPick(c);setTries(t=>t+1)}}>{c}</button>)}</div>
    <p role="status">{solved?"答对了。"+reason:tries>1?"看示范。"+reason:tries?hint:""}</p>
    {(solved||tries>1)&&advance&&<button type="button" className="mt-2 text-teal-700" onClick={advance}>看下一步</button>}
    {tries>0&&<button type="button" className="ml-3 text-xs" onClick={()=>{setPick("");setTries(0)}}>再试一次</button>}
  </div>
}

// Restrict practice to neutral molecular formulae with explicit, flat atom counts.
const symbols=new Set("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Cr Mn Fe Co Ni Cu Zn Br Ag Sn I Ba Pt Au Hg Pb".split(" "));
export function atoms(term:string){
  const formula=term.trim().replace(/^\d+\s*/,"").replace(/[₀-₉]/g,c=>String("₀₁₂₃₄₅₆₇₈₉".indexOf(c)));
  const counts:Record<string,number>={};
  const tokens=formula.match(/[A-Z][a-z]?\d*/g);
  if(!tokens||tokens.join("")!==formula||formula.length>60)return null;
  for(const token of tokens){
    const key=token.replace(/\d/g,""),n=Number(token.slice(key.length)||1);
    if(!symbols.has(key)||n<1||n>99)return null;
    counts[key]=(counts[key]||0)+n;
  }
  return counts;
}
export function BalanceLab({left,right}:{left:string[];right:string[]}){
  const all=[...left,...right];
  const [coeff,setCoeff]=useState(()=>all.map(()=>1));
  const [product,setProduct]=useState(false);
  const [tries,setTries]=useState(0);
  const [checked,setChecked]=useState(false);
  if(!left.length||!right.length||all.length>8||all.some(t=>typeof t!=="string"))return null;
  const data=all.map(atoms);
  if(data.some(a=>!a))return null;
  const elements=Array.from(new Set(data.flatMap(a=>Object.keys(a!))));
  const totals=elements.map(e=>{
    const sum=(isLeft:boolean)=>data.reduce((s,a,i)=>s+((i<left.length)===isLeft?(a![e]||0)*coeff[i]:0),0);
    return {e,l:sum(true),r:sum(false)};
  });
  if(totals.some(t=>!t.l||!t.r))return null;
  const off=totals.find(t=>t.l!==t.r);
  const gcd=(a:number,b:number):number=>b?gcd(b,a%b):a;
  const factor=coeff.reduce(gcd);
  return <details className="my-2 rounded-xl border p-3 text-sm">
    <summary className="cursor-pointer font-medium">动手配平 · 数一数原子</summary>
    <p className="my-2">只改分子式前的系数。每个色块表示一个式子，系数决定它的份数。</p>
    <div className="flex flex-wrap items-center gap-2">{all.map((term,i)=><div key={i} className="flex items-center gap-1">
      {i===left.length?"→":i?"+":""}
      <label className="rounded-lg bg-teal-50 p-2 text-teal-950">
        <select aria-label={"系数 "+(i+1)} className="mr-1 rounded border bg-white" value={coeff[i]}
          onChange={e=>{setCoeff(coeff.map((v,j)=>j===i?Number(e.target.value):v));setProduct(false);setChecked(false)}}>
          {Array.from({length:24},(_,j)=><option key={j}>{j+1}</option>)}
        </select>{term.replace(/^\d+\s*/,"")}
      </label></div>)}</div>
    {totals.map(({e,l,r})=><div key={e} className="my-2 grid grid-cols-[2rem_1fr_auto_1fr] items-center gap-2">
      <b>{e}</b><div className="flex justify-end"><div className="h-2 rounded bg-teal-600" style={{width:100*l/Math.max(l,r)+"%"}}/></div>
      <span>{l} {l===r?"=":"≠"} {r}</span><div className="h-2 rounded bg-orange-500" style={{width:100*r/Math.max(l,r)+"%"}}/>
    </div>)}
    {totals.reduce((sum,t)=>sum+t.l+t.r,0)<=96&&<div className="my-3 rounded-lg bg-slate-50 p-3 text-slate-800">
      <div className="flex flex-wrap items-center gap-3">
        <b>{product?"生成物":"反应物"} · 原子分组</b>
        <button type="button" className="rounded border bg-white px-2 py-1" disabled={!!off}
          onClick={()=>setProduct(v=>!v)}>{off?"配平后可切换分组":product?"看反应前":"看反应后"}</button>
      </div>
      <div className="my-2 flex flex-wrap gap-2">{data.map((group,i)=>
        (i>=left.length)===product&&Array.from({length:coeff[i]},(_,copy)=>
          <div key={i+"-"+copy} className="flex flex-wrap gap-0.5 rounded-lg border border-slate-300 bg-white p-1">
            {Object.entries(group!).flatMap(([symbol,n])=>Array.from({length:n},(_,a)=>
              <span key={symbol+a} className="grid h-7 w-7 place-items-center rounded-full text-xs font-bold text-white"
                style={{backgroundColor:["#126d72","#ba4727","#5344a0","#245396"][elements.indexOf(symbol)%4]}}>{symbol}</span>))}
          </div>))}</div>
      <small>每框对应一份化学式，仅表示原子数量，不表示键形或空间构型。</small>
    </div>}
    <button type="button" className="rounded-lg border px-3 py-1" onClick={()=>{setChecked(true);setTries(t=>t+1)}}>检查配平</button>
    <button type="button" className="ml-3" onClick={()=>{setCoeff(all.map(()=>1));setTries(0);setProduct(false);setChecked(false)}}>重置系数</button>
    {checked&&<p role="status" className="mt-2">{off?"先看 "+off.e+"，"+(off.l<off.r?"左":"右")+"边少 "+Math.abs(off.l-off.r)+" 个原子。"+(tries>1?"用系数乘下标，再把同侧数量相加。":""):factor>1?"原子守恒，所有系数还可以同时除以 "+factor+"。":"配平正确。每种元素的原子数都相等，系数已化简。"}</p>}
  </details>
}
