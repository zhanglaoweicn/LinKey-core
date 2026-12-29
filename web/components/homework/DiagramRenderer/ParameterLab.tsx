"use client";
import {useState} from "react";

const labs={
 杠杆:{inputs:[["阻力","N",100,30],["阻力臂","cm",60,10],["动力臂","cm",60,20]],
   formula:"水平轻杆平衡，两力垂直杆且力矩相反。动力 = 阻力 × 阻力臂 ÷ 动力臂。",
   result:"平衡所需动力",unit:"N",compute:([f,r,l]:number[])=>f*r/l},
 滑轮:{inputs:[["物重","N",100,40],["承重绳段数","段",6,2],["提升高度","m",10,2]],
   formula:"理想滑轮组，承重绳竖直，忽略摩擦及绳和滑轮重力。匀速拉力 = 物重 ÷ 承重绳段数。",
   result:"拉力",unit:"N",compute:([g,n]:number[])=>g/n},
 电路:{inputs:[["电源电压","V",12,6],["电阻 R₁","Ω",50,10],["电阻 R₂","Ω",50,20]],
   formula:"理想直流电源与两个定值电阻串联。电流 = 电源电压 ÷ 两电阻之和。",
   result:"电流",unit:"A",compute:([u,r,s]:number[])=>u/(r+s)}
} as const;
type Lab=keyof typeof labs;
const fmt=(n:number)=>Number(n.toFixed(4));
function Run({kind}:{kind:Lab}){
 const model=labs[kind];
 const defaults=model.inputs.map(x=>Number(x[3]));
 const [values,set]=useState<number[]>(defaults);
 const [base,save]=useState<number[]|null>(null);
 const [a,b,c]=values;
 const result=model.compute(values);
 const changed=model.inputs.filter((_,i)=>base&&base[i]!==values[i]);
 return <div className="space-y-2">
   <p>{model.formula}</p>
   {model.inputs.map(([name,unit,max],i)=><label className="flex flex-wrap items-center gap-2" key={name}>
     <span className="w-28">{name}</span>
     <input className="min-w-20 flex-1 accent-teal-700" type="range" aria-label={name} min={1} max={max}
       value={values[i]} onChange={e=>set(values.map((v,j)=>j===i?Number(e.target.value):v))}/>
     <span className="w-16">{values[i]} {unit}</span>
   </label>)}
   <div className="rounded-lg bg-teal-500/10 p-2" aria-live="polite">
     <strong>{model.result} ≈ {fmt(result)} {model.unit}</strong>
     <p>{kind==="滑轮"?`拉绳距离 ${b*c} m，做功 ${a*c} J`:kind==="杠杆"?`两侧力矩大小均为 ${fmt(a*b/100)} N·m`:`分压约为 ${fmt(result*b)} V 和 ${fmt(result*c)} V`}</p>
     {base&&<>
       <p>基准组 · {base.map((v,i)=>model.inputs[i][0]+" "+v+" "+model.inputs[i][1]).join("，")} → {fmt(model.compute(base))} {model.unit}</p>
       <p>{changed.length>1?"多个参数已变化，不能单独归因。":changed.length===1?
         `只改变了${changed[0][0]}，${model.result}${result===model.compute(base)?"不变":(result>model.compute(base)?"增加 ":"减少 ")+fmt(Math.abs(result-model.compute(base)))+" "+model.unit}`:"先预测，再改变一个参数观察结果。"}</p>
     </>}
   </div>
   <div className="flex flex-wrap gap-3">
    <button type="button" onClick={()=>save(values)}>设为基准组</button>
    {base&&<button type="button" onClick={()=>set(base)}>恢复基准</button>}
    <button type="button" onClick={()=>{set(defaults);save(null)}}>重置实验</button>
   </div>
 </div>
}
export function ParameterLab({circuit}:{circuit:boolean}){
 const [kind,select]=useState<Lab>(circuit?"电路":"杠杆");
 return <details className="my-2 space-y-2 rounded-xl border p-3 text-sm print:hidden">
  <summary className="cursor-pointer font-medium">参数实验 · {circuit?"串联电路":"杠杆与滑轮"}</summary>
  <p>独立示例，参数不取自原题。仅用于模拟。</p>
  {!circuit&&(["杠杆","滑轮"] as const).map(k=><button className="mr-2 rounded border px-3 py-1 aria-pressed:bg-teal-600 aria-pressed:text-white" type="button" key={k} aria-pressed={kind===k} onClick={()=>select(k)}>{k}</button>)}
  <Run key={kind} kind={kind}/>
 </details>
}