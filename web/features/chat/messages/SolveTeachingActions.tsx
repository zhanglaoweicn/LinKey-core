"use client";

import { LessonPractice } from "@/components/tutor/LessonPractice";
import { useState } from "react";
import { Compass, Lightbulb, Loader2 } from "lucide-react";
import TeachingPlanDialog from "@/components/homework/TeachingPlanDialog";
import { fetchFollowupPrompts } from "@/lib/homework-api";
import { COMPOSER_PREFILL_EVENT } from "@/components/common/AnswerStepRail";

interface FollowupItem {
  id?: string;
  label?: string;
  prompt?: string;
  focus?: string;
}

/**
 * Post-solve teaching entry: exam-point breakdown + Socratic follow-up prompts.
 * Shown on the latest completed solve/chat answer; both actions are on demand
 * so solving itself stays fast and no extra model call runs automatically.
 */
export default function SolveTeachingActions({
  question,
  solution, draw, movie, lessonId, photoOnly,
}: {
  question: string;
  lessonId?: string;
  photoOnly?: boolean;
  draw?: (q: string) => void;
  movie?: (q: string) => void;
  solution: string;
}) {
  const [planOpen, setPlanOpen] = useState(false);
  const [followups, setFollowups] = useState<FollowupItem[] | null>(null);
  const [followupOpen, setFollowupOpen] = useState(false);
  const [followupBusy, setFollowupBusy] = useState(false);
  const [followupError, setFollowupError] = useState("");

  const loadFollowups = async () => {
    if (followupBusy) return;
    if (followups) {
      setFollowupOpen((open) => !open);
      return;
    }
    setFollowupBusy(true);
    setFollowupError("");
    try {
      const res = await fetchFollowupPrompts({
        question_text: question,
        solution_text: solution,
      });
      if (!res.ok) {
        setFollowupError(res.error || "生成追问失败，请稍后再试。");
        setFollowupOpen(true);
        return;
      }
      setFollowups(Array.isArray(res.followups) ? res.followups : []);
      setFollowupOpen(true);
    } catch {
      setFollowupError("生成追问失败，请稍后再试。");
      setFollowupOpen(true);
    } finally {
      setFollowupBusy(false);
    }
  };

  const ask = (prompt: string) => {
    const text = String(prompt || "").trim();
    if (!text) return;
    window.dispatchEvent(
      new CustomEvent(COMPOSER_PREFILL_EVENT, { detail: text }),
    );
  };

  return (
    <div className="contents">
      <div className="contents">
        <button
          type="button"
          onClick={() => setPlanOpen(true)}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)]/40 hover:text-[var(--foreground)]"
        >
          <Compass size={11.5} strokeWidth={1.9} />
          考点拆解
        </button>
        <button
          type="button"
          disabled={followupBusy}
          onClick={() => void loadFollowups()}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)]/40 hover:text-[var(--foreground)] disabled:opacity-50"
        >
          {followupBusy ? (
            <Loader2 size={11.5} className="animate-spin" />
          ) : (
            <Lightbulb size={11.5} strokeWidth={1.9} />
          )}
          {followupOpen && followups ? "收起追问" : "推荐追问"}
        </button>
      </div>
      <UnderstandingCheck key={JSON.stringify([lessonId,question,solution])} lessonId={lessonId} photoOnly={photoOnly} question={question} ask={ask}/>
      {followupOpen ? (
        <div className="order-5 basis-full rounded-xl border border-[var(--border)] bg-[var(--card)] p-2.5">
          {followupBusy ? (
            <p className="flex items-center gap-1.5 text-[11.5px] text-[var(--muted-foreground)]">
              <Loader2 size={12} className="animate-spin" /> 正在准备追问…
            </p>
          ) : followupError ? (
            <p className="text-[11.5px] text-[var(--destructive)]">{followupError}</p>
          ) : followups && followups.length > 0 ? (
            <div className="space-y-1.5">
              <p className="text-[10.5px] font-medium text-[var(--muted-foreground)]">
                先别急着看答案：点一个问题继续追问（会填入输入框）
              </p>
              {followups.slice(0, 4).map((item, index) => (
                <button
                  key={item.id || index}
                  type="button"
                  onClick={() => ask(item.prompt || "")}
                  className="block w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-left text-[11.5px] leading-relaxed text-[var(--foreground)] transition-colors hover:border-[var(--primary)]/40"
                >
                  <span className="mr-1 font-medium text-[var(--primary)]">
                    {item.label || `追问 ${index + 1}`}
                  </span>
                  {item.prompt || ""}
                </button>
              ))}
            </div>
          ) : (
            <p className="text-[11.5px] text-[var(--muted-foreground)]">
              这道题暂时没有可用的追问提示。
            </p>
          )}
        </div>
      ) : null}
      <TeachingPlanDialog draw={draw} movie={movie}
        open={planOpen}
        questionText={question}
        solutionText={solution}
        onClose={() => setPlanOpen(false)}
      />
    </div>
  );
}

export function practiceFor(question:string) {
  const m=question.trim().normalize("NFKC").match(/^(?:计算|求值)?\s*[:：]?\s*\$?(\d{1,3})\s*([+\-−×*÷/])\s*(\d{1,3})\s*\$?\s*(?:=\s*[?？_]*|[?？。])?$/);
  if(!m)return null;
  const a=Number(m[1]),b=Number(m[3]),op=m[2];
  if(op==="÷"||op==="/"){
    if(!b||a%b)return null;
    return {task:(a+b)+" ÷ "+b,answer:a/b+1,hint:"用商乘除数，看看能否得到被除数。"};
  }
  const n=a+1;
  if(op==="×"||op==="*")return {task:n+" × "+b,answer:n*b,hint:"比原题多一组，每组有 "+b+" 个。"};
  if(op==="+")return {task:n+" + "+b,answer:n+b,hint:"第一个加数增加了 1，另一个没有变。"};
  return {task:n+" − "+b,answer:n-b,hint:"被减数增加了 1，减数没有变。"};
}

function UnderstandingCheck({question,ask,lessonId,photoOnly}:{question:string;lessonId?:string;photoOnly?:boolean;ask:(text:string)=>void}){
  const variant=practiceFor(question);
  const [reply,setReply]=useState("");
  const [feedback,setFeedback]=useState("");
  const [checked, setChecked] = useState<boolean>();
  return <details className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-sm open:order-5 open:basis-full open:pb-3">
    <summary className="cursor-pointer text-xs font-medium leading-[30px] text-[var(--lt-teal)]">随堂自测</summary>
    <p className="my-2">{variant?"换一个数，试算 "+variant.task+" = ?":"不看答案，用自己的话说说关键一步用了哪个条件，为什么能这样做？"}</p>
    <div className="flex items-center gap-2">
      <input aria-label="我的回答" value={reply} className="min-w-0 flex-1 rounded-lg border bg-transparent px-2 py-1.5"
        onChange={e=>{setReply(e.target.value);setFeedback("");setChecked(undefined);}}/>
      <button type="button" disabled={!reply.trim()} className="rounded-lg border px-3 py-1.5 disabled:opacity-50"
        onClick={()=>{
          if(!variant){ask("我对刚才这道题的理解是："+reply.trim()+"。请根据题目判断我用的条件和推理是否成立，只提示需要改进的一步，先别重讲答案。");setFeedback("已填入对话框，确认后发送。");return;}
          const value=reply.trim().normalize("NFKC").replace("−","-");
          if (!/^[+-]?\d+(?:\.\d+)?$/.test(value)) {
            setFeedback("请输入一个数。");
            return;
          }
          const correct = Number(value) === variant.answer;
          setChecked(correct);
          setFeedback(correct ? "答对了！再想想，为什么结果这样变化？" : "再试一次。" + variant.hint);
        }}>{variant?"核对":"填入追问"}</button>
    </div>
    {feedback&&<p role="status" className="mt-2">{feedback}</p>}
    {lessonId && <LessonPractice id={lessonId} question={photoOnly ? "" : question}
      task={variant?.task} checked={checked} reply={reply.trim()} />}
  </details>;
}
