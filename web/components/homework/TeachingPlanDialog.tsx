"use client";
/**
 * TeachingPlanDialog —— 讲解前定位考点/关键点，讲解后给分步拆解与推荐。
 * 推荐中的动画微课如实标出“暂停/本地可用”，不把不可用课程写成可点。
 */
import {snapshot,evidenceOf,type EvidenceSnapshot} from "@/lib/review-evidence";
import {planReview,scheduleReason,retestReady} from "@/lib/review-schedule";
import {Repair} from "./Repair";
import { useEffect, useState } from "react";
import {learningEvent} from "@/lib/learning-event";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import Link from "next/link";
import { BookOpen, Compass, ExternalLink, Loader2, X } from "lucide-react";
import { getTeachingPlan, type TeachingPlanResult } from "@/lib/homework-api";

const LESSON_STATUS: Record<string, string> = {
  paused: "微课已暂停",
  local: "本地微课",
  available_if_cloud: "云端（如已配置）",
};

export default function TeachingPlanDialog({
  open,
  questionText,
  solutionText,
  subject,
  gradeBand,
  onClose, draw, movie,
}: {
  open: boolean;
  questionText: string;
  solutionText: string;
  subject?: string;
  gradeBand?: string;
  draw?: (q: string) => void;
  movie?: (q: string) => void;
  onClose: () => void;
}) {
  const [loading, setLoading] = useState(false);
  const [plan, setPlan] = useState<TeachingPlanResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setLoading(true);
    setError("");
    setPlan(null);
    getTeachingPlan({
      question_text: questionText,
      solution_text: solutionText,
      subject,
      grade_band: gradeBand,
    })
      .then((res) => {
        if (!alive) return;
        if (!res.ok) {
          setError(res.error || "生成教学拆解失败");
          return;
        }
        setPlan(res);
      })
      .catch(() => {
        if (alive) setError("生成教学拆解失败，请稍后重试。");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [open, questionText, solutionText, subject, gradeBand]);

  if (!open) return null;

  const exam = plan?.exam_point;
  const recs = plan?.recommendations;

  return (
    <div className="fixed inset-0 z-[130] flex items-center justify-center bg-black/45 p-4" onClick={onClose}>
      <div
        className="lt-card flex max-h-[92vh] w-full max-w-[780px] flex-col overflow-hidden p-0"
        role="dialog"
        aria-modal="true"
        aria-label="考点拆解与推荐"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-[var(--lt-line)] px-4 py-3">
          <Compass size={15} className="text-[var(--lt-coral)]" />
          <div className="min-w-0 flex-1">
            <div className="text-[13.5px] font-semibold">考点拆解与后续推荐</div>
            <div className="mt-0.5 text-[10.5px] text-[var(--lt-muted)]">
              先定位考点和关键点，再用大白话分步追问；讲完推荐相关动画课与练习
            </div>
          </div>
          <button type="button" onClick={onClose} aria-label="关闭" className="grid h-8 w-8 place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]">
            <X size={16} />
          </button>
        </div>

        <div className="lt-scroll min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-10 text-[12.5px] text-[var(--lt-muted)]">
              <Loader2 size={15} className="animate-spin" /> 正在定位考点和关键点…
            </div>
          ) : error ? (
            <p className="rounded-lg border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">{error}</p>
          ) : plan ? (
            <>
              <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="lt-chip" data-tone="teal">
                    {exam?.matched ? "已定位考点" : "未匹配到知识卡"}
                  </span>
                  {exam?.card_id ? <span className="text-[10.5px] text-[var(--lt-muted)]">{exam.card_id}</span> : null}
                  {exam?.grade ? <span className="text-[10.5px] text-[var(--lt-muted)]">{exam.grade}</span> : null}
                </div>
                <div className="mt-1.5 text-[13px] font-semibold text-[var(--lt-ink)]">{exam?.title || "未定位到考点"}</div>
                {exam?.one_liner ? <p className="mt-1 text-[12px] text-[var(--lt-ink-2)]">{exam.one_liner}</p> : null}
                {exam?.definition ? <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">{exam.definition}</p> : null}
              </div>

              {plan.review_card && exam?.card_id && (
                <ReviewCard owner={getActiveChildId()} cardId={exam.card_id} key={getActiveChildId() + exam.card_id + questionText} card={plan.review_card}
                  question={questionText} title={exam.title || ""} close={onClose} draw={draw} movie={movie}/>
              )}
              {plan.key_points?.length ? (
                <div>
                  <div className="text-[11px] font-medium text-[var(--lt-muted)]">解题关键点</div>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {plan.key_points.map((point, index) => (
                      <span key={index} className="rounded-lg border border-teal-200 bg-teal-50 px-2 py-1 text-[11.5px] leading-relaxed text-teal-800">{point}</span>
                    ))}
                  </div>
                </div>
              ) : null}

              {plan.mastery_evidence?.length || plan.diagnostic ? (
                <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2.5">
                  <div className="text-[11px] font-medium text-[var(--lt-muted)]">掌握检查（知识卡 v3 试点，待教研复核）</div>
                  {plan.mastery_evidence?.length ? (
                    <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11.5px] leading-relaxed text-[var(--lt-ink-2)]">
                      {plan.mastery_evidence.slice(0, 4).map((item, index) => <li key={index}>{item}</li>)}
                    </ul>
                  ) : null}
                  {!plan.review_card && plan.diagnostic?.response_levels ? (
                    <div className="mt-2 space-y-1 text-[11px] leading-relaxed">
                      {plan.diagnostic.response_levels.gap ? (
                        <p><span className="font-medium text-amber-800">未掌握表现：</span>{plan.diagnostic.response_levels.gap}</p>
                      ) : null}
                      {plan.diagnostic.response_levels.partial ? (
                        <p><span className="font-medium text-sky-800">部分掌握：</span>{plan.diagnostic.response_levels.partial}</p>
                      ) : null}
                      {plan.diagnostic.response_levels.full ? (
                        <p><span className="font-medium text-emerald-800">完全掌握参考：</span>{plan.diagnostic.response_levels.full}</p>
                      ) : null}
                    </div>
                  ) : null}
                  {!plan.review_card && plan.diagnostic?.error_patterns?.length ? (
                    <div className="mt-2 space-y-1">
                      {plan.diagnostic.error_patterns.slice(0, 2).map((item, index) => (
                        <div key={item.id || index} className="rounded-lg bg-[var(--lt-surface-2)] px-2 py-1.5 text-[11px] leading-relaxed">
                          <span className="font-medium">{item.pattern}</span>
                          {item.next_move ? <span className="text-[var(--lt-muted)]"> → {item.next_move}</span> : null}
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              ) : null}

              {plan.breakdown?.length ? (
                <div>
                  <div className="text-[11px] font-medium text-[var(--lt-muted)]">分步拆解（大白话 + 对应形式化步骤）</div>
                  <div className="mt-1.5 space-y-2">
                    {plan.breakdown.map((step, index) => (
                      <div key={index} className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2">
                        <div className="flex items-start gap-2">
                          <span className="grid h-5 w-5 flex-none place-items-center rounded-full bg-[var(--lt-coral)]/10 text-[11px] font-semibold text-[var(--lt-coral)]">{step.index || index + 1}</span>
                          <div className="min-w-0 flex-1">
                            <div className="text-[12px] font-semibold">{step.title}</div>
                            <p className="mt-0.5 text-[12px] leading-relaxed text-[var(--lt-ink-2)]">{step.plain}</p>
                            {step.formal && step.formal !== step.plain ? (
                              <p className="mt-1 rounded-md bg-[var(--lt-surface-2)] px-2 py-1 text-[11px] text-[var(--lt-muted)]">{step.formal}</p>
                            ) : null}
                            {step.self_check ? <p className="mt-1 text-[11px] text-[var(--lt-teal)]">自问：{step.self_check}</p> : null}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              {plan.traps?.length ? (
                <div>
                  <div className="text-[11px] font-medium text-[var(--lt-muted)]">易错提醒</div>
                  <div className="mt-1.5 space-y-1">
                    {plan.traps.map((trap, index) => (
                      <div key={index} className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11.5px] leading-relaxed text-amber-900">
                        <span className="font-medium">{trap.trap}</span>
                        {trap.fix ? <span className="text-amber-800"> → {trap.fix}</span> : null}
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              {plan.followups?.length ? (
                <div>
                  <div className="text-[11px] font-medium text-[var(--lt-muted)]">讲完先追问（比直接给答案更有用）</div>
                  <div className="mt-1.5 space-y-1.5">
                    {plan.followups.slice(0, 4).map((item, index) => (
                      <div key={item.id || index} className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12px] leading-relaxed">
                        <span className="mr-1 font-medium text-[var(--lt-coral)]">{item.label || `追问 ${index + 1}`}</span>
                        {item.prompt}
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              {recs ? (
                <div className="space-y-2 rounded-xl border border-dashed border-[var(--lt-line)] p-3">
                  <div className="flex items-center gap-1.5 text-[12px] font-semibold">
                    <BookOpen size={13} className="text-[var(--lt-teal)]" />
                    讲完推荐：动画课 + 练习
                  </div>
                  {recs.lessons?.length ? (
                    <div className="space-y-1">
                      {recs.lessons.map((lesson) => (
                        <div key={lesson.card_id} className="flex flex-wrap items-center gap-2 rounded-lg bg-[var(--lt-surface-2)] px-2.5 py-1.5 text-[11.5px]">
                          <span className="font-medium">{lesson.title || lesson.card_id}</span>
                          <span className="rounded-full bg-white px-1.5 py-0.5 text-[10px] text-[var(--lt-muted)]">
                            {LESSON_STATUS[lesson.availability || ""] || lesson.availability || "未知"}
                          </span>
                          {lesson.note ? <span className="w-full text-[10.5px] text-[var(--lt-muted)]">{lesson.note}</span> : null}
                          {lesson.availability === "local" && lesson.card_id ? (
                            <Link href={`/tutor/courseware/player?turn=${encodeURIComponent(`builtin_${lesson.card_id}`)}`} className="inline-flex items-center gap-0.5 text-[11px] text-[var(--lt-blue)] hover:underline">
                              看微课 <ExternalLink size={10} />
                            </Link>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-[11.5px] text-[var(--lt-muted)]">未匹配到可推荐的知识点微课。</p>
                  )}
                  {recs.practice?.length ? (
                    <div className="space-y-1">
                      <div className="text-[11px] font-medium text-[var(--lt-muted)]">同考点练习</div>
                      {recs.practice.map((item, index) => (
                        <div key={`${item.card_id}-${index}`} className="rounded-lg border border-[var(--lt-line)] px-2.5 py-1.5 text-[11.5px] leading-relaxed">
                          <div className="text-[10.5px] text-[var(--lt-muted)]">
                            {item.title || item.card_id}
                            {item.mistake_count ? ` · 已有 ${item.mistake_count} 道错题` : ""}
                          </div>
                          <div>{item.question}</div>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  {recs.next_steps?.length ? (
                    <ul className="list-disc space-y-0.5 pl-4 text-[11.5px] text-[var(--lt-ink-2)]">
                      {recs.next_steps.map((step, index) => <li key={index}>{step}</li>)}
                    </ul>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : null}
        </div>

        <div className="flex justify-end gap-2 border-t border-[var(--lt-line)] px-4 py-3">
          <button type="button" onClick={onClose} className="lt-btn lt-btn-soft lt-btn-sm">关闭</button>
        </div>
      </div>
    </div>
  );
}

type Progress = {reason?:string;evidence?:EvidenceSnapshot;title?: string; level: "再练一次" | "提示后完成" | "独立完成" | "复测通过"; due: number};
export function readProgress(key: string): Progress | null {
  if (!key) return null;
  try {
    const value = JSON.parse(localStorage.getItem(key) || "null");
    return value && Number.isFinite(value.due) && ["再练一次","提示后完成","独立完成","复测通过"].includes(value.level) ? value : null;
  } catch { return null; }
}

export function ReviewCard({card, before, question, title, close, draw, movie, owner, cardId, closeLabel}: {
  before?: {id:string;name:string;strength?:string}[];
  closeLabel?: string;
  owner?: string;
  cardId?: string;
  card: NonNullable<TeachingPlanResult["review_card"]>;
  question: string;
  title: string;
  close: () => void;
  draw?: (q: string) => void;
  movie?: (q: string) => void;
}) {
  const [selected, select] = useState(-1);
  const storage = owner && cardId ? "linkey.review.v1/" + encodeURIComponent(owner) + "/" + encodeURIComponent(cardId) : "";
  const [record, setRecord] = useState(() => readProgress(storage));
  const [temporary, setTemporary] = useState(false);
  const [choice, choose] = useState(-1);
  const [show, reveal] = useState(false);
  const [transfer, practice] = useState(false);
  const [helped, help] = useState(false);
  const [exposed,setExposed]=useState([false,false]);
  const evidence=evidenceOf(record?.evidence);
  const [oral, said] = useState(false);
  const [draft, edit] = useState("");
  const [seen, markSeen] = useState(false);
  const [checked, check] = useState(false);
  const reference = transfer ? card.transfer_answer : card.answer;
  const exact = checked && reference && draft.trim() === reference.trim();
  const probe = card.probe;
  const missed = probe && choice >= 0 && choice !== probe.correct;
  const error = card.errors[selected];
  const due = record && Date.now() >= record.due;
  const ready=retestReady(record,Date.now());
  function remember(level: Exclude<Progress["level"],"复测通过">) {
    const attempt=snapshot(draft,reference,seen,helped,transfer);
    const next:Progress={title,evidence:attempt,...planReview(record,level,attempt)};
    setRecord(next);
    try {
      if (storage && owner === getActiveChildId()) {localStorage.setItem(storage, JSON.stringify(next)); learningEvent(owner,next.level,"self_rating"); window.dispatchEvent(new Event("linkey-progress"));}
      else setTemporary(true);
    } catch { setTemporary(true); }
  }
  function switchTask(next: boolean) {
    said(false);
    setExposed(prev=>prev.map((v,i)=>v||(i===Number(transfer)&&(seen||helped))));
    markSeen(false); practice(next); edit(""); reveal(false); check(false); help(exposed[Number(next)]); select(-1); choose(-1);
  }
  function run(action: (q: string) => void) {
    const focus = error ? [error.prerequisite, error.pattern, error.hint].filter(Boolean).join("。") : missed && probe ? probe.feedback[choice] : title;
    close();
    action(question + "\n请围绕「" + title + "」讲解。重点澄清：" + focus + "。最后回到原题验证。");
  }
  const chip = "rounded-lg border border-[var(--lt-line)] px-3 py-1.5 hover:bg-[var(--lt-surface-2)]";
  return <section aria-label="知识卡自测" className="space-y-2 rounded-xl border border-[var(--lt-line)] p-3 text-xs leading-relaxed">
    <h3 className="font-semibold">知识卡 · 先试一题</h3>
    {ready && <div className="space-y-1 rounded-lg border p-2">
      <strong>延迟复测 · 先凭记忆作答</strong>
      <p>距上次独立作答已满一天。请先写答案，再打开参考核对。仅独立作答、文本一致并自评独立完成时延长至一周。不同写法请人工核对。</p>
      {card.transfer && !transfer && <button className={chip} type="button" onClick={()=>switchTask(true)}>用变式复测（清空本题草稿）</button>}
    </div>}
    {card.location && <p className="text-[var(--lt-muted)]">章节索引 · {card.location}</p>}
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" aria-pressed={!transfer} className={chip+" aria-pressed:bg-teal-500/10"} onClick={()=>{if(transfer) switchTask(false)}}>基础自测</button>
      {card.transfer && <button type="button" aria-pressed={transfer} className={chip+" aria-pressed:bg-teal-500/10"} onClick={()=>{if(!transfer) switchTask(true)}}>换一题试试</button>}
    </div>
    {transfer && card.variant && <div className="rounded-lg bg-[var(--lt-surface-2)] p-2">沿用基础题条件 · {card.check}</div>}
    <p className="whitespace-pre-wrap">{transfer ? card.transfer : card.check}</p>
    {(cardId==="math-001" || cardId==="math-002") && <NumberLine onHelp={()=>help(true)}/>}
    <div className="lk-picks"><button type="button" aria-pressed={oral} onClick={()=>said(!oral)}>{oral?"我已说完，可以核对了":"我已经口头回答了"}</button><span>可以说给自己听，也可以写在纸上。不录音，只记自评。</span></div>
    <textarea aria-label="我的作答" className="min-h-16 w-full rounded-lg border border-[var(--lt-line)] bg-transparent p-2"
      placeholder="写下答案或思路，仅本次可见" value={draft} onChange={e=>{if(seen) help(true);edit(e.target.value);check(false)}}/>
    {reference && <button className={chip} type="button" onClick={()=>{
      if(!draft.trim() && !oral) help(true);
      markSeen(true);check(!show); reveal(!show);
    }}>{show ? "收起参考" : "做完再看参考"}</button>}
    {show && <div className="space-y-1 rounded-lg bg-[var(--lt-surface-2)] p-2">
      {draft.trim() && <p>{exact ? "与参考文本一致" : "请对照关键步骤自评，写法不同也可能正确。"}</p>}
      <p className="whitespace-pre-wrap">{reference}</p>
    </div>}
    {probe && <fieldset className="space-y-1">
      <legend className="font-medium">辨一辨 · {probe.prompt}</legend>
      {probe.choices.map((item,i)=><button key={i} type="button" className={chip+" mr-1 aria-pressed:bg-teal-500/10"} aria-pressed={choice===i}
        onClick={()=>{choose(i);if(i!==probe.correct) help(true)}}>{item}</button>)}
      {choice>=0 && <p aria-live="polite">{missed ? "再想想 · " : "选对了 · "}{probe.feedback[choice]}</p>}
    </fieldset>}
    {card.contrast && <details onToggle={e=>{if(e.currentTarget.open)help(true)}}><summary className="cursor-pointer">易混对照</summary>{card.contrast}</details>}
    {!!card.errors.length && <fieldset className="grid gap-1.5">
      <legend className="mb-1 font-medium">哪一步容易出错？</legend>
      {card.errors.map((e,i) => <button type="button" key={i} aria-pressed={selected===i}
        className={chip+" text-left aria-pressed:border-teal-600 aria-pressed:bg-teal-500/10"}
        onClick={()=>{help(true);select(selected===i ? -1 : i)}}>{e.pattern}</button>)}
    </fieldset>}
    {error && <div role="status" className="rounded-lg bg-[var(--lt-surface-2)] p-2">
      {error.prerequisite && <p>先复习 · {error.prerequisite}</p>}
      {error.hint}
    </div>}
    <div className="flex flex-wrap gap-2">
      {draw && <button type="button" className={chip} onClick={()=>run(draw)}>画图解题{error ? " · 易错点" : ""}</button>}
      {movie && <button type="button" className={chip} onClick={()=>run(movie)}>视频解题</button>}
    </div>
    {before&&owner&&cardId&&<Repair key={JSON.stringify([owner,cardId,transfer,selected,choice])} before={before}
     owner={owner} cardId={cardId} missed={!!missed} error={error?.pattern} needed={error?.prerequisite}
     level={record?.level} onHelp={()=>help(true)}/>}
    {storage && <div className="space-y-2 border-t border-[var(--lt-line)] pt-2">
      {record?.level==="复测通过" && <p>复测记录仅供安排复习，不能证明已经掌握。</p>}
      <p className="font-medium">本次自评 · {record ? record.level : "初次学习"}</p>
      {record && <p className="text-[var(--lt-muted)]">学习依据 · {evidence ? [evidence.task,evidence.basis,evidence.comparison].join(" · ") : "历史自评，未记录作答依据"}。自评和文本比对均不判定掌握。</p>}
      {record && scheduleReason(record.reason) && <p>排期依据 · {scheduleReason(record.reason)}</p>}
      {record && <p aria-live="polite">{due ? "已到复习时间" : "建议复习 "+new Date(record.due).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"})}{temporary ? "（仅本次有效）" : " · 仅保存在本机"}</p>}
      <div className="flex flex-wrap gap-2">
        {(["再练一次","提示后完成","独立完成"] as const).map(level=><button key={level} type="button"
          disabled={level==="独立完成" && (helped || (!draft.trim() && !oral))}
          className={chip+" disabled:opacity-40"} onClick={()=>remember(level)}>{level}</button>)}
      </div>
      <p className="text-[var(--lt-muted)]">先说出或写下答案，再选下面的学习情况。看过提示后，可换题独立练习。</p>
    </div>}
    <button type="button" className={chip} onClick={close}>{closeLabel||"回到原题核对"}</button>
  </section>;
}

function NumberLine({onHelp}:{onHelp:()=>void}){
  const [n,move]=useState(-3);
  return <details className="rounded-lg bg-[var(--lt-surface-2)] p-3" onToggle={e=>{if(e.currentTarget.open)onHelp()}}>
    <summary className="cursor-pointer">动手试 · 拖动数轴上的点</summary>
    <svg viewBox="0 0 360 65" className="mx-auto max-w-lg" aria-label={"数轴上的点 "+n}>
      <path d="M20 30H340" stroke="currentColor"/>
      {Array.from({length:21},(_,i)=><g key={i} transform={"translate("+(20+i*16)+",30)"}>
        <path d="M0 -4V4" stroke="currentColor"/>{i%2===0 && <text y="20" fontSize="10" fill="currentColor" textAnchor="middle">{i-10}</text>}
      </g>)}
      <path d={"M180 30H"+(180+16*n)} stroke="#0d9488" strokeWidth="4"/>
      <circle cx={180+16*n} cy={30} r={6} fill="#ea580c"/>
    </svg>
    <input className="w-full accent-teal-700" aria-label="数轴位置" type="range" min="-10" max="10" value={n} onChange={e=>move(Number(e.target.value))}/>
    <p aria-live="polite">{n} {n===0?"在原点":n<0?"在原点左边":"在原点右边"}，距原点 {Math.abs(n)} 个单位。</p>
  </details>;
}
