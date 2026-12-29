"use client";
import {bbox1000} from "@/lib/bbox";
import {cropProblemImage} from "@/lib/problem-crop";
import {questionLabel} from "@/lib/question-label";

type Item={text?:string;question_text?:string;bbox?:number[]|null;figure_bbox?:number[]|null;options?:Record<string,string>|null};
type Page={n:number;image:string;problems:Item[]};
export type Scope={part?:number;extra?:string;omitPassageCard?:boolean};
const textOf=(item:Item)=>item.text||item.question_text||"";
export function partsOf(text:string){
  const nums=Array.from(text.normalize("NFKC").matchAll(/(?<![a-zA-Z0-9])[（(]\s*(\d{1,2})\s*[)）]/g),m=>Number(m[1]));
  let n=0;
  for(const i of nums)if(i===n+1)n++;
  return n>=2?Array.from({length:n},(_,i)=>i+1):[];
}
export function scopedPrompt(text:string,part?:number){
  return part?text+"\n仅讲解第（"+part+"）小问。保留共用条件，其他小问只作背景，不给出其答案。":text;
}


// Only use a passage already attributed to this question. Never infer it from
// the nearest crop (that crop often contains another question and answers).
export function sharedPassage(text:string){
  const tagged=text.match(/【材料】([\s\S]+?)【\/材料】/);
  const heading=/Read the passage and answer questions?\s+(\d{1,2})\s*(and|to|[-–])\s*(\d{1,2})\s*\.\s*\n/i.exec(text);
  let passage=tagged?.[1]?.trim()||"";
  if(!passage&&heading){
    const body=text.slice(heading.index+heading[0].length);
    const q=/^\s*(\d{1,2})[.、)]\s+/m.exec(body);
    if(!q||+q[1]<=+heading[1]||+q[1]>+heading[3]||
       (heading[2].toLowerCase()==="and"&&+q[1]!==+heading[3]))return "";
    passage=body.slice(0,q.index).trim();
  }
  return passage&&!/^\s*(?:[A-D]|\d{1,2})[.、)]\s+/m.test(passage)?passage:"";
}

function passageCard(passage:string){
  if(passage.length>2400)return "";
  const canvas=document.createElement("canvas");
  canvas.width=1080;
  const ctx=canvas.getContext("2d");
  if(!ctx)return "";
  const font="30px sans-serif";
  ctx.font=font;
  const lines:string[]=[];
  for(const para of passage.split(/\r?\n/)){
    let line="";
    for(const word of para.match(/[a-zA-Z0-9'’-]+|\s+|./gu)||[]){
      if(ctx.measureText(word).width>1000)return "";
      if(ctx.measureText(line+word).width>1000){lines.push(line);line=""}
      line+=word;
    }
    lines.push(line);
  }
  if(lines.length>28)return "";
  canvas.height=90+lines.length*44;
  ctx.fillStyle="#eff7f6";ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.font="bold 26px sans-serif";ctx.fillStyle="#00675f";
  ctx.fillText("共用材料 · 识别文字，请与原文核对",36,42);
  ctx.font=font;ctx.fillStyle="#173148";
  lines.forEach((line,i)=>ctx.fillText(line,36,92+i*44));
  return canvas.toDataURL("image/png");
}

export function candidates(pages:Page[],b:number,i:number){
  return pages.flatMap((pg,j)=>Math.abs(j-b)>1?[]:pg.problems.flatMap((item,k)=>{
    if(j===b&&k===i)return [];
    const text=textOf(item);
    const shared=/Read the passage|阅读下列|共用|材料[一二三四\d]|根据材料|回答下列|完成.{0,8}题/i.test(text);
    const adjacent=(j===b+1&&k===0&&i===pages[b].problems.length-1)||
      (j===b-1&&k===pg.problems.length-1&&i===0);
    return [{key:j+"-"+k,item,pg,after:j>b||j===b&&k>i,
      label:(shared?"材料候选 · ":adjacent?"跨页候选 · ":"")+"第 "+pg.n+" 页 "+questionLabel(pg.problems,k)+" "+text.slice(0,32),
      rank:shared?0:adjacent?1:2}];
  })).sort((a,b)=>a.rank-b.rank);
}

export function QuestionScope({pages,b,i,value,change}:{
  pages:Page[];b:number;i:number;value:Scope;change:(v:Scope)=>void;
}){
  const pg=pages[b],item=pg?.problems[i];
  if(!item)return null;
  const passage=sharedPassage(textOf(item));
  const parts=partsOf(textOf(item));
  const list=candidates(pages,b,i);
  const box=bbox1000(item.bbox);
  const clipped=box&&(box[1]<=3||box[1]+box[3]>=997);
  const figure=/如图|见图|下图|图中|如下图/.test(textOf(item))&&!item.figure_bbox;
  const current=list.find(c=>c.key===value.extra);
  return <div className="my-2 space-y-2 text-xs">
    {passage&&<div className="rounded-xl bg-teal-50 p-3 text-slate-800">
      <b>本题含共用材料</b>
      <p className="my-1 max-h-24 overflow-auto whitespace-pre-wrap break-words">{passage}</p>
      <p>材料已随题干发送。请核对原文，图表请另选题块补充。</p>
      {passage.length<=2400&&pg.image&&<label className="flex items-center gap-2 py-1">
        <input type="checkbox" checked={!value.omitPassageCard} onChange={e=>change({...value,omitPassageCard:!e.target.checked})}/>
        在裁图上方附识别文字（长文仅保留在题干中）
      </label>}
    </div>}
    {(clipped||figure)&&<p role="status" className="text-amber-700">{clipped?"题框贴近页边，请核对是否跨页或截断。":""}{figure?"题干提到配图，请检查题框是否包含图形。":""}</p>}
    {parts.length>0&&<div className="flex flex-wrap items-center gap-1">讲解范围
      {[0,...parts].map(n=><button key={n} type="button" aria-pressed={(value.part||0)===n}
        className="rounded-lg border px-2 py-1 aria-pressed:bg-teal-700 aria-pressed:text-white"
        onClick={()=>change({...value,part:n||undefined})}>{n?"第 "+n+" 问":"整题"}</button>)}</div>}
    {list.length>0&&<details open={current?true:undefined}>
      <summary className="cursor-pointer py-1 text-[var(--lt-teal)]">补充共用材料或跨页内容{list.some(c=>c.rank<2)?" · 有候选":""}</summary>
      <select aria-label="补充题块" className="my-1 w-full rounded-lg border bg-[var(--lt-surface)] p-2" value={current?.key||""}
        onChange={e=>change({...value,extra:e.target.value||undefined})}>
        <option value="">仅发送当前题</option>
        {list.map(c=><option key={c.key} value={c.key}>{c.label}</option>)}
      </select>
      {current&&<p className="max-h-28 overflow-auto break-words">{textOf(current.item)}</p>}
      <p>仅本次讲解附带所选题块的文字和可用裁图，不改原卷。</p>
    </details>}
  </div>;
}

async function stack(a:string,b:string){
  const images=await Promise.all([a,b].map(async src=>{
    const img=new Image();img.src=src;await img.decode();return img;
  }));
  const w=Math.max(...images.map(x=>x.naturalWidth));
  const h=images.reduce((n,x)=>n+x.naturalHeight,16);
  const scale=Math.min(1,2200/Math.max(w,h));
  const canvas=document.createElement("canvas");
  canvas.width=Math.ceil(w*scale);canvas.height=Math.ceil(h*scale);
  const ctx=canvas.getContext("2d");
  if(!ctx)throw Error("canvas");
  ctx.scale(scale,scale);ctx.fillStyle="white";ctx.fillRect(0,0,w,h);
  ctx.drawImage(images[0],0,0);ctx.drawImage(images[1],0,images[0].naturalHeight+16);
  return canvas.toDataURL("image/jpeg",.92);
}

export async function combineQuestion(pages:Page[],b:number,i:number,scope:Scope,text:string,image?:string){
  const c=candidates(pages,b,i).find(x=>x.key===scope.extra);
  if(scope.extra&&!c)throw Error("stale selection");
  const passage=sharedPassage(textOf(pages[b]?.problems[i]||{}));
  if(passage){
    if(!text.includes(passage))text="【材料】"+passage+"【/材料】\n"+text;
    if(!scope.omitPassageCard&&image&&image!==pages[b].image){
      const card=passageCard(passage);
      if(card)image=await stack(card,image);
    }
  }
  if(c){
    const other=c.item;
    const crop=c.pg.image&&other.bbox?await cropProblemImage(c.pg.image,other.bbox,1400,other.figure_bbox,0):"";
    if(c.pg.image&&other.bbox&&!crop)throw Error("crop");
    const extra=[textOf(other),...Object.entries(other.options||{}).map(([k,v])=>k+". "+v)].join("\n");
    text="【当前题】\n"+text+"\n【补充材料或续题，第 "+c.pg.n+" 页】\n"+extra+"\n结合补充内容讲解当前题，不单独解答无关题目。";
    if(crop)image=image?(c.after?await stack(image,crop):await stack(crop,image)):crop;
  }
  return {text:scopedPrompt(text,scope.part),image};
}
