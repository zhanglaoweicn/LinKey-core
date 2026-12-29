"use client";

import { useEffect, useState } from "react";

type Pair = [number, number];
function isPair(v: unknown): v is Pair {
  return Array.isArray(v) && v.length === 2 && v.every(Number.isInteger)
    && v[1] > 0 && v[0] >= 0 && v[0] <= v[1] && v[1] <= 24;
}

function gcd(a: number, b: number): number {
  return b ? gcd(b, a % b) : a;
}

export default function FractionBars({ data }: { data: unknown }) {
  const values = (data as { values?: unknown })?.values;
  if (Array.isArray(values) && values.length === 2 && isPair(values[0]) && isPair(values[1])) {
    const div = values[0][1] * values[1][1] / gcd(values[0][1], values[1][1]);
    if (div <= 48) return <Bars key={JSON.stringify(values)} pairs={[values[0], values[1]]} div={div} />;
  }
  return <p role="alert">这组分数无法用等长分数条表示，请检查分母和数值。</p>;
}

function Bars({pairs, div}: {pairs: [Pair, Pair]; div: number}) {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [guess,setGuess]=useState("");
  const [first, setFirst] = useState(pairs[0][0]);
  const [second, setSecond] = useState(pairs[1][0]);
  useEffect(() => {
    if (!playing) return;
    const id = window.setTimeout(() => {
      setStep(step + 1);
      if (step >= 1) setPlaying(false);
    }, 2400);
    return () => window.clearTimeout(id);
  }, [playing, step]);

  const nums = [first, second];
  const [a,b] = pairs.map(([,den], i) => nums[i] * (div / den));
  const label = (i: number) => nums[i] + "/" + pairs[i][1];
  const changed = pairs.some(([n],i) => n !== nums[i]);
  const title = ["先看同一个整体", "按分母等分", "把每一小格变得一样大", "比较涂色长度"];
  const notes = [
    "两条纸带一样长，每一整条都表示 1。",
    "分母告诉我们平均分几份，分子告诉我们涂几份。先猜猜哪条涂得长？",
    "把两条都分成 " + div + " 格。分界线变了，涂色的长度变了吗？",
    label(0) + (a === b ? " = " : a < b ? " < " : " > ") + label(1) +
      "。每格都是 1/" + div + "，上面涂了 " + a + " 格，下面涂了 " + b + " 格。",
  ];
  const jump = (i:number) => { if(i<2)setGuess(""); setPlaying(false); setStep(i); };
  const btn = "rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium disabled:opacity-40 hover:bg-slate-100";
  return <section aria-label="等长分数条" className="mx-auto max-w-3xl rounded-2xl border border-slate-200 bg-white p-5 text-slate-800">
    <div className="flex items-center justify-between">
      <strong>{title[step]}</strong><span className="text-sm text-slate-500">{changed ? "自由探索 · " : ""}{step+1} / 4</span>
    </div>
    {pairs.map(([,den],i) => {
      const color = i ? "#b55724" : "#087e79";
      const n = nums[i];
      return <div key={i} className="my-5">
        <div className="mb-2 flex items-center gap-3">
          <b style={{color}}>{step ? label(i) : "1"}</b>
          {step >= 2 && den !== div && <span>= {n * (div / den)}/{div}</span>}
          {step > 0 && <input className="ml-auto w-1/2" type="range" style={{accentColor:color}}
            aria-label={i ? "下方涂色份数" : "上方涂色份数"} min={0} max={den} value={n}
            onChange={e=>{setPlaying(false);setGuess(""); (i ? setSecond : setFirst)(Number(e.target.value));}} />}
        </div>
        <div className="relative h-12 overflow-hidden rounded-md border border-slate-400 bg-slate-100">
          <div className="h-full motion-safe:transition-[width] motion-safe:duration-500"
            style={{width:(step ? 100*n/den : 100)+"%",background:color}} />
          {step===3 && a!==b && (i===0?a>b:b>a) && <span data-testid="fraction-difference" className="absolute inset-y-0 border-2 border-amber-800"
            style={{left:100*Math.min(a,b)/div+"%",width:100*Math.abs(a-b)/div+"%",background:"repeating-linear-gradient(45deg,#fff9 0 3px,transparent 3px 7px)"}}/>}
          {Array.from({length:div-1},(_,k)=>{
            const original = (k+1) % (div/den) === 0;
            return <span key={k} className="absolute inset-y-0 motion-safe:transition-opacity motion-safe:duration-500"
              style={{left:100*(k+1)/div+"%",borderLeft:original ? "2px solid #172f44" : "1px dashed #64748b",
                boxShadow:"1px 0 #ffffff99",opacity: step>=2 || (original && step>0) ? 1 : 0}} />;
          })}
        </div>
      </div>;
    })}
    <p className="rounded-lg bg-slate-50 p-3 leading-7" aria-live="polite">{notes[step]}</p>
    {step===2&&<div className="mt-3 flex flex-wrap items-center gap-2">比较上、下两条
      {["上面长","一样长","下面长"].map((item,i)=><button type="button" key={item} className={btn}
        onClick={()=>{setGuess(i===(a>b?0:a===b?1:2)?"判断正确。":"再数一数涂色的小格。");jump(3);}}>{item}</button>)}
    </div>}
    {step===3&&<p role="status" className="mt-2">{guess}{a===b?"两条的涂色长度相等。":"斜纹部分相差 "+Math.abs(a-b)+" 格，每格是整体的 1/"+div+"。"}</p>}
    <div className="mt-4 flex flex-wrap gap-2">
      <button type="button" className={btn} onClick={()=>{if(step===3){setGuess("");setStep(0);}setPlaying(!playing);}}>{playing?"暂停":step===3?"重播":"播放"}</button>
      <button type="button" className={btn} disabled={!step} onClick={()=>jump(step-1)}>上一步</button>
      <button type="button" className={btn} disabled={step===3} onClick={()=>jump(step+1)}>下一步</button>
      <button type="button" className={btn} onClick={()=>{jump(0);setFirst(pairs[0][0]);setSecond(pairs[1][0]);}}>恢复原题</button>
    </div>
  </section>;
}
