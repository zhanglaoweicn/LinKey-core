"use client";
import { confirmLearning } from "@/lib/confirm-learning";
import { daySummary } from "./learningPath";
import { useLinkedNotes, noteHref } from "./StudyLinks";
import { localDay } from "./reviewSchedule";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
/**
 * 今日学习会话卡（增量能力）：
 * 系统学习 / 快速复习 / 自由探索 → 断点续接 → 分步推进 → 今日学习报告。
 * 会话只记录结构化事实；错题、微课、训练等既有入口保持不变。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, FileText, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import {
  advanceStudyStage,
  createStudySession,
  fetchCurrentStudySession,
  fetchDailyReport,
  logStudyEvent,
  type StudyMode,
  type StudySession,
} from "@/lib/k12-study-api";

export function StudyWrapUp({ session }: { session: StudySession }) {
  const notes = useLinkedNotes(session.child_id);
  const day = session.date || localDay();
  const result = daySummary(notes, day);
  const retry = result.retry[0];
  return (
    <section aria-label="学习小结" className="mb-3 rounded-xl border border-[var(--lt-line)] p-4 text-sm leading-relaxed">
      <h3 className="font-semibold">今天的学习小结</h3>
      {session.node_title && <p className="mt-1">刚才学了 · {session.node_title}</p>}
      <p className="my-2">{result.studied
        ? `今天复习了 ${result.studied} 条笔记。`
        : "今天还没有笔记复习记录。可以用一句话说说刚才学到了什么。"}
        {result.attempts > 0 && `自测 ${result.attempts} 次，答对 ${result.right} 次。`}
        {result.recovered > 0 && `其中有 ${result.recovered} 条上次没答对，这次改对了。`}
      </p>
      {retry && <p className="mb-2">还有 {result.retry.length} 条可以再看看。
        <Link className="lt-link" href={noteHref(retry.id)}>回看第一条 →</Link>
      </p>}
      <Link className="lt-link" href={'/tutor/calendar?date=' + result.tomorrow}>
        {result.scheduled ? `明天有 ${result.scheduled} 条笔记要复习 · 查看安排` : "明天还没安排笔记复习 · 打开日历"} →
      </Link>
    </section>
  );
}

const MODE_OPTIONS: Array<{
  mode: StudyMode;
  label: string;
  budget: number;
  desc: string;
}> = [
  { mode: "full", label: "系统学习", budget: 50, desc: "预习、听讲、复述，再用小测检查" },
  { mode: "light", label: "快速复习", budget: 25, desc: "回顾知识点，重做错题" },
  { mode: "free", label: "自由探索", budget: 30, desc: "从感兴趣的问题出发，不安排小测" },
];

const STEP_HINT: Record<string, string> = {
  warmup: "先做一道到期错题，想想上次卡在哪一步。",
  lesson: "看一段今天的微课/课件；看完回到这里做复述。看过不等于掌握。",
  retell: "合上答案，用自己的话讲一遍做法和依据。讲清楚了再进入练习。",
  practice: "按今天的知识点做练习；错题会进入错题本按间隔复习。",
  quiz: "先自己做一遍。用了提示也没关系，下次再试着独立完成。",
  closure: "点一下完成，看看今天学了什么、明天复习什么。",
  review: "回看错题本里的到期题目，独立做完后再讲一遍思路。",
  explore: "自由探索想学的内容，没有小测；写下一条发现即可收工。",
};

export default function StudySessionCard() {
  const featureFlags = useFeatureFlags();
  const { activeProfile } = useTutorProfile();
  const childId = activeProfile?.id || "default";
  const [loading, setLoading] = useState(true);
  const [session, setSession] = useState<StudySession | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [reportHtml, setReportHtml] = useState("");
  const [reportOpen, setReportOpen] = useState(false);
  const [reportBusy, setReportBusy] = useState(false);
  const [reportError, setReportError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    setNotice("");
    try {
      const current = await fetchCurrentStudySession(childId);
      setSession(current);
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取今日学习状态失败");
    } finally {
      setLoading(false);
    }
  }, [childId]);

  useEffect(() => {
    void load();
  }, [load]);

  const active = Boolean(session && session.status === "active");
  const stepKey = useMemo(
    () => session?.current_step || session?.stage || "",
    [session],
  );
  const stepLabel = useMemo(() => {
    const found = session?.steps.find((s) => s.key === stepKey);
    return found?.label || session?.stage_label || "";
  }, [session, stepKey]);

  const start = async (mode: StudyMode, budget: number) => {
    if (busy) return;
    setBusy(`start:${mode}`);
    setError("");
    setNotice("");
    setReportOpen(false);
    try {
      const next = await createStudySession({
        child_id: childId,
        mode,
        budget_min: budget,
      });
      setSession(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "开始学习失败");
    } finally {
      setBusy("");
    }
  };

  const advance = async (options: { nextStage?: string; summary?: string } = {}) => {
    if (!session || !active || busy) return;
    setBusy("advance");
    setError("");
    setNotice("");
    try {
      const next = await advanceStudyStage(session.id, {
        completed_stage: stepKey,
        ...(options.nextStage ? { next_stage: options.nextStage } : {}),
        ...(options.summary ? { summary: options.summary } : {}),
      });
      setSession(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存这一步失败");
    } finally {
      setBusy("");
    }
  };

  const retell = async (quality: "full" | "partial" | "none") => {
    if (!session || !active || busy) return;
    setBusy(`retell:${quality}`);
    setError("");
    setNotice("");
    try {
      await logStudyEvent(session.id, {
        kind: "retell",
        payload: { quality },
      });
      if (quality === "full") {
        const next = await advanceStudyStage(session.id, {
          completed_stage: stepKey,
          summary: "复述通过",
        });
        setSession(next);
      } else {
        setNotice("已记录：复述还没完全讲清，可以合上答案再试一次；也可以回看课件后再讲。");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "记录复述失败");
    } finally {
      setBusy("");
    }
  };

  const finishEarly = async () => {
    if (!session || !active || busy) return;
    if (!(await confirmLearning("当前步骤会记为结束，之后可以查看今日学习报告。", "先收工"))) {
      return;
    }
    await advance({ nextStage: "done", summary: "提前收工" });
  };

  const openReport = async () => {
    if (reportBusy) return;
    setReportBusy(true);
    setReportError("");
    try {
      const data = await fetchDailyReport(childId);
      setReportHtml(data.html);
      setReportOpen(true);
    } catch (err) {
      setReportError(err instanceof Error ? err.message : "学情报告读取失败");
    } finally {
      setReportBusy(false);
    }
  };

  if (loading) {
    return (
      <section className="lt-card flex items-center gap-2 p-4 text-[12.5px] text-[var(--lt-muted)]">
        <Loader2 size={14} className="animate-spin" /> 正在读取今天的会话…
      </section>
    );
  }

  return (
    <section className="lt-card p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="lt-eyebrow">自主学习</p>
          <h2 className="mt-1 text-[15px] font-semibold">
            {active
              ? `${session?.mode_label || "今日学习"}${session?.resumed ? " · 继续上次的进度" : ""}`
              : session?.status === "completed" && session?.is_today !== false
                ? `今天已收工 · ${session.mode_label}`
                : "按时间安排学习"}
          </h2>
          {!active && session?.status !== "completed" ? (
            <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
              选择适合今天的节奏，中途离开也可以继续。
            </p>
          ) : null}
        </div>
        {active ? (
          <span className="lt-chip" data-tone="amber">
            约 {session?.budget_min || 30} 分钟
          </span>
        ) : null}
      </div>

      {error ? (
        <div role="alert" className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-[rgba(197,58,44,0.24)] bg-[rgba(197,58,44,0.07)] px-3 py-2 text-[11.5px] text-[#b23a2c]">
          <span>{error}</span>
          <button type="button" onClick={() => void load()} className="ml-auto inline-flex items-center gap-1 underline">
            <RefreshCw size={11} /> 重试
          </button>
        </div>
      ) : null}

      {!active ? (
        <div className="mt-3">
          {session?.status === "completed" && session.child_id === childId && session.date === localDay() && (
            <StudyWrapUp session={session} />
          )}
          {session?.status === "completed" ? (
            <div className="mb-3 flex flex-wrap items-center gap-2 rounded-xl bg-[var(--lt-surface-2)] px-3 py-2.5 text-[12px]">
              <span className="flex-1">想继续？在下方选一种学习方式。</span>
              <button
                type="button"
                disabled={reportBusy}
                onClick={() => void openReport()}
                className="lt-btn lt-btn-soft lt-btn-sm"
              >
                {reportBusy ? <Loader2 size={12} className="animate-spin" /> : <FileText size={12} />}
                今日学习报告
              </button>
            </div>
          ) : null}
          <div className="grid gap-2 sm:grid-cols-3">
            {MODE_OPTIONS.map((option) => (
              <button
                key={option.mode}
                type="button"
                disabled={Boolean(busy)}
                onClick={() => void start(option.mode, option.budget)}
                className="lt-card lt-card-hover flex flex-col items-start gap-1 p-3.5 text-left disabled:opacity-60"
              >
                <span className="flex w-full items-center justify-between gap-2 text-[12.5px] font-semibold">
                  {option.label}
                  <ArrowRight size={13} className="text-[var(--lt-coral)]" />
                </span>
                <span className="text-[10.5px] text-[var(--lt-muted)]">{option.desc}</span>
                <span className="text-[10.5px] text-[var(--lt-muted)]">约 {option.budget} 分钟</span>
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="mt-3">
          <ol className="flex flex-wrap gap-1.5" aria-label="今日学习步骤">
            {(session?.steps || []).map((step, index) => (
              <li
                key={step.key}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[10.5px] ${
                  step.state === "done"
                    ? "bg-[rgba(47,138,119,0.12)] text-[var(--lt-teal)]"
                    : step.state === "current"
                      ? "bg-[rgba(225,91,56,0.12)] font-semibold text-[var(--lt-coral)]"
                      : "bg-[var(--lt-surface-2)] text-[var(--lt-muted)]"
                }`}
              >
                {step.state === "done" ? <CheckCircle2 size={10} /> : <span>{index + 1}</span>}
                {step.label}
              </li>
            ))}
          </ol>

          <div className="mt-3 rounded-xl bg-[var(--lt-surface-2)] px-3.5 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[12.5px] font-semibold">当前：{stepLabel || stepKey}</span>
              {session?.subject ? <span className="lt-chip" data-tone="neutral">{session.subject}</span> : null}
            </div>
            <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
              {STEP_HINT[stepKey] || "完成当前这一步后，再进入下一步。"}
            </p>
            {notice ? <p className="mt-2 text-[11.5px] text-[var(--lt-coral)]">{notice}</p> : null}

            <div className="mt-3 flex flex-wrap items-center gap-2">
              {stepKey === "warmup" || stepKey === "practice" || stepKey === "quiz" ? (
                <Link href="/tutor/training" className="lt-btn lt-btn-soft lt-btn-sm">
                  去今日训练 <ArrowRight size={12} />
                </Link>
              ) : null}
              {stepKey === "lesson" && featureFlags.knowledgeMicroLessons ? (
                <Link href="/tutor/knowledge-lessons" className="lt-btn lt-btn-soft lt-btn-sm">
                  打开微课 <ArrowRight size={12} />
                </Link>
              ) : null}
              {stepKey === "review" ? (
                <Link href="/tutor/mistakes" className="lt-btn lt-btn-soft lt-btn-sm">
                  打开错题本 <ArrowRight size={12} />
                </Link>
              ) : null}

              {stepKey === "retell" ? (
                <>
                  <button type="button" disabled={Boolean(busy)} onClick={() => void retell("full")} className="lt-btn lt-btn-primary lt-btn-sm">
                    {busy === "retell:full" ? <Loader2 size={12} className="animate-spin" /> : null}
                    讲清了，下一步
                  </button>
                  <button type="button" disabled={Boolean(busy)} onClick={() => void retell("partial")} className="lt-btn lt-btn-soft lt-btn-sm">
                    还没讲清，再想想
                  </button>
                </>
              ) : (
                <button type="button" disabled={Boolean(busy)} onClick={() => void advance()} className="lt-btn lt-btn-primary lt-btn-sm">
                  {busy === "advance" ? <Loader2 size={12} className="animate-spin" /> : null}
                  {stepKey === "closure" ? "收尾，完成今天" : "标记这一步完成"}
                </button>
              )}
              <button type="button" disabled={Boolean(busy)} onClick={() => void finishEarly()} className="ml-auto text-[10.5px] text-[var(--lt-muted)] underline-offset-2 hover:text-[var(--lt-coral)] hover:underline">
                先收工
              </button>
            </div>
          </div>
        </div>
      )}

      {reportError ? (
        <p role="alert" className="mt-3 text-[11.5px] text-[#b23a2c]">{reportError}</p>
      ) : null}
      {reportOpen && reportHtml ? (
        <div className="mt-3 overflow-hidden rounded-xl border border-[var(--lt-line)] bg-white">
          <div className="flex items-center justify-between gap-2 border-b border-[var(--lt-line)] px-3 py-2">
            <span className="inline-flex items-center gap-1.5 text-[11.5px] font-medium">
              <Sparkles size={12} className="text-[var(--lt-coral)]" /> 今日学习报告（学生版 / 家长版可切换）
            </span>
            <button type="button" onClick={() => setReportOpen(false)} className="text-[11px] text-[var(--lt-muted)] underline">
              收起
            </button>
          </div>
          <iframe
            title="今日学习报告"
            srcDoc={reportHtml}
            sandbox="allow-scripts"
            className="h-[560px] w-full border-0"
          />
        </div>
      ) : null}
    </section>
  );
}
