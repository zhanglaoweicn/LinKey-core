"use client";
/**
 * 学生壳「知识地图」：用课程先修关系展示知识点，不是文档实体图。
 * 学段来自当前学习档案，避免小学生看到高中内容。
 */

import {CardShelf} from "@/components/tutor/CardShelf";
import {WorkEvidence} from "@/components/camera/WorkReview"
import {Coverage} from "./Coverage"
import { MasteryMap } from "@/components/tutor/StudyEvidence";
import Link from "next/link";
import {apiFetch,apiUrl} from "@/lib/api";
import { Suspense,useEffect,useState } from "react";
import { useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import ContentTabs from "@/components/tutor/ContentTabs";
import KnowledgeMap from "@/components/knowledge/KnowledgeMap";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";

function KnowledgeMapPageInner() {
  const { activeProfile } = useTutorProfile();
  const searchParams = useSearchParams();
  const focusId = searchParams.get("focus") || searchParams.get("kp") || undefined;
  const [graph,show]=useState(Boolean(focusId));
  const stage =
    activeProfile.grade_band === "junior"
      ? "junior"
      : activeProfile.grade_band === "senior_high"
        ? "senior"
        : activeProfile.grade_band === "primary_low" ||
            activeProfile.grade_band === "primary_high"
          ? "primary"
          : "";

  if(!graph)return <div className="lt-page lt-scroll"><ContentTabs/>
    <CardShelf key={activeProfile.id+stage} owner={activeProfile.id} stage={stage} openGraph={()=>show(true)}/>
    </div>;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="shrink-0 px-6 pt-3">
        <ContentTabs />
      </div>
      <header className="shrink-0 px-6 pb-3 pt-4">
        <p className="lt-eyebrow">学习内容</p>
        <button className="lt-btn lt-btn-primary" onClick={()=>show(false)}>← 返回知识卡目录</button>
        <p className="lt-sub">选学科后，用滚轮放大，点一个知识点看详情。「先修」就是学它之前要先会的内容。</p>
      {focusId&&<WorkEvidence key={JSON.stringify([activeProfile.id,focusId])} owner={activeProfile.id} kp={focusId}/>}
      {stage==="primary" && <PilotShelf/>}
      <Coverage key={stage} stage={stage}/>
      <MasteryMap profile={activeProfile.id}/></header>
      <div className="min-h-0 flex-1">
        <KnowledgeMap stage={stage} focusId={focusId} />
      </div>
    </div>
  );
}

export default function KnowledgeMapPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-[50vh] items-center justify-center text-[13px] text-[var(--muted-foreground)]">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
      }
    >
      <KnowledgeMapPageInner />
    </Suspense>
  );
}

export function PilotShelf(){
  const [subject,pick]=useState("");
  const [items,fill]=useState<{id:string;title:string}[]|null>(null);
  useEffect(()=>{
    if(!subject)return;
    const controller=new AbortController();
    apiFetch(apiUrl("/api/knowledge-cards?subject="+subject),{signal:controller.signal})
      .then(r=>r.json()).then(data=>{
        if(!controller.signal.aborted)fill(data.cards.filter((c:{id:string})=>c.id.startsWith("pilot61-")).sort((a:{id:string},b:{id:string})=>Number(a.id.split("-").pop())-Number(b.id.split("-").pop())));
      }).catch(()=>{if(!controller.signal.aborted)fill([])});
    return ()=>controller.abort();
  },[subject]);
  return <div className="mt-2 space-y-2">
    <div className="flex flex-wrap items-center gap-2 text-xs"><span>三年级试学</span>
      {[["science","科学"],["chinese","语文"],["english","英语"]].map(([id,label])=>
      <button type="button" key={id} aria-pressed={subject===id}
        onClick={()=>{fill(null);pick(subject===id?"":id)}}
        className="rounded-full border px-3 py-1 aria-pressed:bg-[var(--primary)] aria-pressed:text-white">{label}</button>)}</div>
    {subject && <div className="max-h-[24vh] overflow-y-auto rounded-lg bg-[var(--lt-surface-2)] p-2 text-xs">
      <p className="mb-2 text-[var(--lt-muted)]">原创试学单元 · 尚未按指定教材审定</p>
      {items===null?"正在读取…":!items.length?"暂未找到试学卡片":<div className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">{items.map((c,i)=>
        <Link key={c.id} className="rounded px-2 py-1.5 hover:bg-teal-500/10" href={"/tutor/kp/"+encodeURIComponent(c.id)}>{i+1}. {c.title}</Link>)}</div>}
    </div>}
  </div>
}
