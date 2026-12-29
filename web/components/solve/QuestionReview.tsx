"use client";
import { useState, useRef } from "react";
import ProblemCrop from "@/components/common/ProblemCrop";
import type { HomeworkProblem } from "@/lib/homework-api";

import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";

export function reviewMarks(text:string) {
  return Array.from(text.matchAll(/\\(?:d?frac|sqrt|log)|[+\-−^√]/g), m=>({
    at:m.index!, token:m[0],
    label:m[0].includes("frac")?"分式":m[0].includes("log")?"对数":m[0]==="^"?"指数":
      m[0].includes("sqrt")||m[0]==="√"?"根号":m[0]==="+"?"加号":"减号"
  }));
}

export function FormulaField({value,onChange,label,disabled=false,autoFocus=false,small=false}:{
  value:string;onChange:(s:string)=>void;label:string;disabled?:boolean;autoFocus?:boolean;small?:boolean;
}) {
  const ref=useRef<HTMLTextAreaElement>(null);
  const [form,setForm]=useState("");
  const [a,setA]=useState("");
  const [b,setB]=useState("");
  const fields=form==="分式"?["分子","分母"]:form==="乘方"?["底数","指数"]:["根号内"];
  const expression=form==="分式"?"\\frac{"+a+"}{"+b+"}":form==="乘方"?"{"+a+"}^{"+b+"}":"\\sqrt{"+a+"}";
  function insert(){
    const el=ref.current;
    if(!el)return;
    const start=el.selectionStart,end=el.selectionEnd;
    const left=value.slice(0,start),right=value.slice(end);
    const inMath=(left.match(/(?<!\\)\$/g)?.length??0)%2===1;
    const formula=inMath?expression:"$"+expression+"$";
    onChange(left+formula+right);
    setForm("");
    requestAnimationFrame(()=>{el.focus();el.setSelectionRange(start+formula.length,start+formula.length);});
  }
  const marks=reviewMarks(value);
  const math= /[$\\]/.test(value);
  const incomplete=(value.match(/(?<!\\)\$/g)?.length??0)%2!==0 ||
    (value.match(/{/g)?.length??0)!==(value.match(/}/g)?.length??0);
  return <div className="min-w-0 flex-1">
    {math && <div className="my-1 max-h-48 overflow-auto rounded-lg bg-[var(--lt-surface)] p-2 text-sm" aria-label={label+"预览"}>
      <RichInlineMarkdown content={value}/>
    </div>}
    {incomplete && <p role="status" className="text-xs text-amber-700">公式标记可能不成对，请检查 $ 和花括号。</p>}
    <textarea ref={ref} aria-label={label} autoFocus={autoFocus} disabled={disabled}
      rows={small?(value.length>24?2:1):3} value={value} onChange={e=>onChange(e.target.value)}
      className="w-full resize-y rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2"/>
    <details className="mt-1 text-xs">
      <summary className="cursor-pointer text-[var(--lt-blue)]">公式工具</summary>
    {marks.length>0 && <div className="my-1 flex items-center gap-1 overflow-x-auto whitespace-nowrap text-xs">
      <span>点击定位</span>
      {marks.map(({at,token,label:kind})=><button type="button" key={at} disabled={disabled}
        className="rounded-md border border-[var(--lt-line)] px-2 py-1 hover:bg-teal-50"
        title={value.slice(Math.max(0,at-6),at+token.length+6)}
        onClick={()=>{const el=ref.current;if(el){el.focus();el.setSelectionRange(at,at+token.length);}}}>{kind} · {at+1}</button>)}
    </div>}
    <div className="flex flex-wrap items-center gap-1 text-xs">
      {["分式","乘方","根式"].map(name=><button type="button" key={name} disabled={disabled}
        className="rounded-md border px-2 py-1" onClick={()=>{setForm(name);setA("");setB("");}}>＋{name}</button>)}
    </div>
    {form&&<div className="my-2 rounded-lg border p-2 text-sm">
      <p className="text-xs">在光标处插入，选中文字时会替换选区</p>
      <div className="my-2 flex gap-1">{fields.map((name,i)=><input key={name} aria-label={name} placeholder={name}
        className="min-w-0 flex-1 rounded border p-1" value={i?b:a} onChange={e=>(i?setB:setA)(e.target.value)}/>)}</div>
      <RichInlineMarkdown content={"$"+expression+"$"}/>
      <div className="mt-1 flex justify-end gap-3">
        <button type="button" onClick={()=>setForm("")}>收起</button>
        <button type="button" className="text-[var(--lt-teal)]" disabled={disabled||!a.trim()||(fields.length>1&&!b.trim())} onClick={insert}>插入公式</button>
      </div>
    </div>}
    </details>
  </div>;
}

export function OptionFields({options, onChange}: {
  options: Record<string,string>;
  onChange: (v:Record<string,string>)=>void;
}) {
  return <div className="grid gap-2 mt-2 sm:grid-cols-2">
    {Object.keys(options).sort().map(key=><div key={key} className="flex items-start gap-2 text-sm">
      <span className="pt-2 font-semibold">{key}</span>
      <FormulaField small label={"选项 "+key} value={options[key]} onChange={v=>onChange({...options,[key]:v})}/>
    </div>)}
  </div>;
}

export default function QuestionReview({problem,image,exact,onApply,onCancel}:{
  problem:HomeworkProblem;image:string;exact:boolean;
  onApply:(p:HomeworkProblem)=>void;onCancel:()=>void;
}) {
  const [text,setText]=useState(problem.question_text);
  const [options,setOptions]=useState<Record<string,string>>(()=> {
    const opts=problem.options??{};
    return Object.keys(opts).some(k=>/^[A-D]$/.test(k)) ? {A:"",B:"",C:"",D:"",...opts} : opts;
  });
  return <section className="my-2 rounded-xl border border-[var(--lt-line)] p-3">
    <p className="text-xs text-[var(--lt-muted)]">对照原图修改识别结果。缺失的选项可直接补写，空白项不会发送。</p>
    <ProblemCrop image={image} bbox={problem.bbox} figureBBox={problem.figure_bbox} expanded exact={exact}/>
    <div className="mt-2 text-sm">题干
      <FormulaField label="核对题干" value={text} onChange={setText}/>
    </div>
    {!Object.keys(options).length && <button className="my-2 text-sm text-[var(--lt-blue)]" type="button" onClick={()=>setOptions({A:"",B:"",C:"",D:""})}>添加选择题选项</button>}
    <OptionFields options={options} onChange={setOptions}/>
    <div className="sticky bottom-0 mt-2 flex justify-end gap-2 bg-[var(--lt-surface)] py-2">
      <button type="button" className="lt-btn lt-btn-ghost lt-btn-sm" onClick={onCancel}>取消</button>
      <button type="button" className="lt-btn lt-btn-primary lt-btn-sm" disabled={!text.trim()}
        onClick={()=>onApply({...problem,question_text:text.trim(),question_latex:undefined,options:Object.fromEntries(Object.entries(options).filter(([,v])=>v.trim()))})}>应用修改</button>
    </div>
  </section>;
}
