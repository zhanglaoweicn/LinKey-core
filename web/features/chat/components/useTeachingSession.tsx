"use client";
import {useEffect,useRef,useState} from "react";
import type {MessageAttachment, MessageItem} from "@/features/chat/ChatStateAdapter";
import {visibleQuestionText} from "@/lib/visible-user-content";
import {extractAnswerSteps} from "@/lib/answer-steps";
import {getActiveChildId} from "@/lib/tutor-profile-api";
import {learningEvent} from "@/lib/learning-event";
import {stopSpeech} from "@/lib/speech-focus";

export function command(text:string){
  const q=text.replace(/[，。？！,.!?\s]+/g,"");
  if(text.length>30)return "";
  if(/^(请)?(停一下|暂停|先停一下|停止讲解|先别讲了)$/.test(q))return "pause";
  if(/^(?:(?:我想|让我)?自己(?:试试|做|试一下|来)|先别告诉我答案)$/.test(q))return "try";
  if(/^(继续|继续讲|接着讲|下一步)$/.test(q))return "next";
  if(/^(再画一遍|画图讲|再画一次|用图讲|画出来)$/.test(q))return "draw";
  if(/^(生成视频课件|生成课件|做成课件)$/.test(q))return "video";
  if(/^(换个方法|换一种方法|换个讲法|换个思路)$/.test(q))return "other";
  if(/^(再讲一遍|重讲|重新讲一遍)$/.test(q))return "again";
  if(/^(简短点|简单说|简短回答)$/.test(q))return "short";
  if(/^(一步一步讲|分步讲|一步一步来)$/.test(q))return "step";
  if(/^(上一步|前一步)(为什么|为什么这样|怎么来的)?$/.test(q))return "previous";
  if(/^(这一步|这步|这里)(为什么|怎么来的|怎么做)$/.test(q))return "why";
  if(/^(这个|那个|为什么|这里)$/.test(q))return "clarify";
  if(/^第([1-9]|1[0-2]|[一二三四五六七八九十])步(为什么|怎么做|怎么来的)?$/.test(q))return "index";
  return "";
}

export function locate(text:string,current:number,total:number){
  const op=command(text);
  const index=op==="previous"?current-1:op==="next"?current+1:op==="step"?1:
    op==="index"?(Number(text.match(/\d+/)?.[0])||"〇一二三四五六七八九十".indexOf(text.replace(/\s/g,"")[1])):current;
  return index>=1 && index<=total?index:0;
}

type Inputs={
  messages:MessageItem[]; scope:string; busy:boolean; enabled:boolean; video:boolean;
  cancel:()=>void;
  tool:(kind:"draw"|"video"|"chat",text:string,images:MessageAttachment[])=>void;
};
type Lesson={scope:string;source:string;position:number;root:number;answer:string;end:number;rootId?:number;pending?:string;stepMode:boolean};
export function useTeachingSession({messages,scope,busy,enabled,video,cancel,tool}:Inputs){
  const owner=getActiveChildId();
  const identity=JSON.stringify([owner,scope]);
  const ref=useRef<Lesson|null>(null);
  const ownerOfThread=useRef({owner,scope});
  if(ownerOfThread.current.scope!==scope || !messages.length)ownerOfThread.current={owner,scope};
  const [notice,setNotice]=useState({key:"",text:""});
  const [attempt,setAttempt]=useState("");
  const [writing,write]=useState(false);
  const live=useRef("");
  let end=messages.length-1;
  while(end>=0 && messages[end].role!=="user")end--;
  const last=messages[end];
  const source=last?visibleQuestionText(last.content).trim():"";
  const key=JSON.stringify([identity,end,last?.id,source]);
  live.current=key;
  useEffect(()=>{
    setAttempt("");write(false);
    if(ref.current?.scope!==identity)ref.current=null;
  },[identity,end,source]);
  useEffect(()=>{live.current=key;return ()=>{live.current=""}},[key]);
  function act(text:string){
    const action=command(text);
    if(!action || !enabled)return false;
    if(live.current!==key || getActiveChildId()!==owner)return true;
    function tell(message:string){setNotice({key,text:message});return true}
    if(action==="pause"){
      stopSpeech();
      learningEvent(owner,"pause","interaction");
      if(busy)cancel();
      return tell(busy?"正在请求停止，结束后可继续。":"已暂停。可以追问某一步，也可以说「继续」。");
    }
    if(ownerOfThread.current.owner!==owner)return tell("学生已切换，请打开当前学生的题目。");
    if(busy)return tell("正在讲解，请先暂停再切换。");
    if(!last || (!source && !last.attachments?.length))return tell("请先发一道题，或指出要讲的步骤。");
    let s=ref.current;
    const root=s && messages[s.root];
    const same=s && s.scope===identity && root && root.id===s.rootId && visibleQuestionText(root.content).trim()===s.source &&
      ((s.end===end && source===s.source) || (s.end<end && s.pending===source &&
        !messages.slice(s.end+1,end).some(m=>m.role==="user")));
    if(!s || !same){
      const answer=messages.slice(end+1).filter(m=>m.role==="assistant").map(m=>m.content).join("\n");
      const steps=extractAnswerSteps(answer);
      const rail=Array.from(document.querySelectorAll<HTMLElement>("[data-lk-step]")).pop();
      const position=rail && steps.some(x=>x.anchor===rail.dataset.lkAnchor)?Number(rail.dataset.lkStep):steps.length;
      s={scope:identity,root:end,rootId:last.id,end,source,answer,position,stepMode:false};
      ref.current=s;
    }
    const lesson=s;
    if(lesson.end!==end){lesson.end=end;lesson.pending=undefined}
    const base=messages[lesson.root];
    const question=lesson.source || "请根据所附原题图片讲解";
    const steps=extractAnswerSteps(lesson.answer);
    const images=(base.attachments||[]).filter(a=>a.type==="image");
    if(!lesson.source && !images.length)return tell("请指定一道题或补充题图。");
    const event=(kind:string)=>learningEvent(owner,kind,kind==="independent_attempt"?"attempt_only":"interaction",lesson.position);
    if(action==="try"){
      stopSpeech();event(action);write(true);
      return tell("先自己写下思路，草稿不会发送。准备好后点继续。");
    }
    if(action==="clarify")return tell("你指的是题目条件、某一步推导，还是最后的答案？可以说「第2步为什么」。");
    if(action==="video" && !video)return tell("当前没有开启视频课件。");
    if(action==="next" && writing && notice.key===key && attempt.trim())event("independent_attempt");
    setAttempt("");
    write(false);stopSpeech();
    const target=locate(text,lesson.position,steps.length);
    if(["index","previous","why"].includes(action) && !target)
      return tell(steps.length?"没有对应的步骤，请指定第 1 至 "+steps.length+" 步。":"没找到明确的步骤编号，请引用想追问的那句话。");
    if(target)lesson.position=target;
    event(action);
    const step=steps.find(x=>x.index===target);
    if(action==="step" && steps.length)lesson.stepMode=true;
    if(action==="other" || action==="again")lesson.stepMode=false;
    if(step && (action==="step" || (action==="next" && lesson.stepMode))){
      return tell("第 "+target+" 步 · "+step.text+"　想好后再继续。");
    }
    if(action==="next" && lesson.stepMode && steps.length && !target)return tell("已经是最后一步。试着独立复述解法吧。");
    const kind=action==="draw"?"draw":action==="video"?"video":"chat";
    const goal=action==="other"?"换一种解法，先说明与上次的区别。":
      action==="again"?"用更浅显的说法重新讲解。":action==="short"?"用不超过三句话回答。":
      action==="next"?"从刚才停下的位置继续，只讲下一步，然后等待学生。":
      action==="step"?"只讲第一步，留一个思考问题，然后等待学生。":"简短解释这一步的依据，不提前给出后续答案。";
    lesson.pending=question;
    lesson.end=end;
    setNotice({key,text:""});
    const focus=step?"第"+step.index+"步「"+step.text.slice(0,400)+"」":"";
    tool(kind,kind==="chat"?goal+focus+"\n题目："+question:question,images);
    return true;
  }
  const shown=notice.key===key;
  return {act,scope:key,controls:enabled && (last || shown)?<div className="min-w-0 flex-1 space-y-1 text-xs">
    {shown && notice.text && <p role="status" className="rounded-lg bg-[var(--lt-surface-2)] p-2">{notice.text}</p>}
    {shown && writing && <textarea aria-label="独立尝试草稿" className="w-full rounded border bg-transparent p-2" value={attempt} onChange={e=>setAttempt(e.target.value)} placeholder="先自己试试，切题后清空"/>}
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {(busy ? [["停一下","暂停讲解"]] : [
        ["上一步为什么","解释上一步"], ["换个方法","换种解法"],
        ...(shown && (writing || notice.text) ? [["继续","继续讲解"]] : [["让我自己试试","打草稿"]])
      ]).map(([cmd,label]) =>
        <button type="button" key={cmd} className="py-1 text-[var(--muted-foreground)] hover:text-[var(--primary)]" onClick={()=>act(cmd)}>{label}</button>)}
    </div>
  </div>:null};
}
