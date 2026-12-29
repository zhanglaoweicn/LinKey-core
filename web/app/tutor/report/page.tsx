"use client";
import { Daily } from "@/components/tutor/StudyEvidence";

/**
 * LinkTutor · 家长报告（2026-11-19）
 *
 * 定位：只读报告，不是监管。
 * - 不审批错题、不改判、不限时、不排名；
 * - 只给“这周发生了什么 + 可以怎么和孩子聊”；
 * - 数据来自本机 /api/parent/overview，不上传。
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  BookOpenCheck,
  CalendarCheck,
  CheckCircle2,
  Download,
  FileText,
  Flame,
  Loader2,
  MessageCircle,
  Printer,
  TriangleAlert,
} from "lucide-react";
import { apiFetch, apiUrl } from "@/lib/api";
import { readWithin } from "@/lib/family-read";
import { fetchDailyReport } from "@/lib/k12-study-api";
import { fetchTutorProfile, type TutorProfileData } from "@/lib/tutor-study-api";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import { logSeedEvent } from "@/lib/seed-log";
import { familyAdvice } from "@/components/tutor/learningPath";
import { useLinkedNotes } from "@/components/tutor/StudyLinks";
import { localDay, shift } from "@/components/tutor/reviewSchedule";
import { useSessionRole } from "@/lib/session-role";

interface Overview {
  ok?: boolean;
  checkin?: { streak?: number; checked_today?: boolean; today_note?: string };
  week?: {
    minutes?: number;
    problems_done?: number;
    series?: Array<{ date?: string; minutes?: number; problems?: number }>;
  };
  mistakes?: {
    total_active?: number;
    week_new?: number;
    due?: number;
    due_7d?: number;
    graduating?: number;
    review_week_done?: number;
    review_week_correct?: number;
  };
  talk_points?: Array<{ tag?: string; label?: string; count?: number; advice?: string }>;
  pending_grading?: unknown[];
}

const TAG_TALK: Record<string, string> = {
  reread_question: "我们再读一遍题，看看哪些条件容易漏掉？",
  calculation: "你想从哪一步开始检查计算？",
  misread: "用自己的话说说，这道题想让我们求什么？",
  modeling_failure: "题里哪两个条件可以连起来？画个图会不会更清楚？",
  reasoning_break: "你是怎么从这一步想到下一步的？",
};

function fmtMinutes(n?: number): string {
  const v = Math.max(0, Math.round(n || 0));
  if (v < 60) return `${v} 分钟`;
  return `${Math.floor(v / 60)} 小时 ${v % 60} 分`;
}

/** 报告读取结果与"属于哪个孩子"绑在一起：换孩子时旧报告立刻失效，不会先闪上一个孩子的数据。 */
type ReportState =
  | { kind: "loading" }
  | { kind: "error" }
  | { kind: "ready"; data: Overview };

function PracticeFeedback({ profile, band }: { profile: string; band: string }) {
  const notes = useLinkedNotes(profile);
  const today = localDay();
  const start = shift(today, -6);
  const tests = notes.flatMap(n => n.tests ?? []).filter(t =>
    t.date >= start && t.date <= today && typeof t.correct === "boolean"
  );
  if (!tests.length) return null;
  return <div className="mt-3 rounded-xl bg-[var(--lt-surface-2)] p-3 text-sm leading-relaxed">
    <strong>最近 7 天的笔记自测</strong>
    <p>核对了 {tests.length} 次，答对 {tests.filter(t => t.correct).length} 次。复述和自己打分不计入。</p>
    <p>{familyAdvice(notes, today, band)}</p>
  </div>;
}

export default function TutorReportPage() {
  const { activeProfile } = useTutorProfile();
  const role = useSessionRole();
  return <FamilyReport key={JSON.stringify([activeProfile?.id, role])} />;
}

function FamilyReport() {
  const { activeProfile } = useTutorProfile();
  const router = useRouter();
  const role = useSessionRole();
  const allowed = role === "parent";
  const [entry, setEntry] = useState<{ childKey: string; state: ReportState } | null>(null);
  const [unified, setUnified] = useState<TutorProfileData | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [dailyHtml, setDailyHtml] = useState("");
  const [dailyOpen, setDailyOpen] = useState(false);
  const [dailyBusy, setDailyBusy] = useState(false);
  const [dailyError, setDailyError] = useState("");
  const childKey = activeProfile?.id ?? "";

  // 家长报告是家长专用：孩子侧没有任何入口；直接改 URL 也会被送回
  // 家长视图的 PIN 门，验证通过后才允许读取 /api/parent/overview。
  useEffect(() => {
    // First client commit has the server snapshot role === "". Wait for the
    // live sessionStorage value before deciding to redirect, otherwise a
    // direct load/refresh bounces a parent back to /tutor/parent.
    if (!role) return;
    if (allowed) return;
    router.replace("/tutor/parent");
  }, [allowed, role, router]);

  useEffect(() => {
    if (!allowed) return;
    let alive = true;
    const key = activeProfile?.id ?? "";
    const child = activeProfile?.id || getActiveChildId();
    readWithin(apiFetch(apiUrl(`/api/parent/overview?child_id=${encodeURIComponent(child)}`))
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      }))
      .then((d: Overview) => {
        if (!alive) return;
        if (!d || d.ok === false || !d.week || typeof d.week !== "object") throw new Error("overview failed");
        logSeedEvent("report.open", { talks: d.talk_points?.length || 0, due: d.mistakes?.due || 0 });
        setEntry({ childKey: key, state: { kind: "ready", data: d } });
      })
      .catch(() => {
        if (alive) setEntry({ childKey: key, state: { kind: "error" } });
      });
    return () => {
      alive = false;
    };
  }, [allowed, activeProfile?.id, reloadKey]);

  const state: ReportState =
    entry && entry.childKey === childKey ? entry.state : { kind: "loading" };
  const data = state.kind === "ready" ? state.data : null;

  useEffect(() => {
    setUnified(null);
    if (role !== "parent" || !data) return;
    let alive = true;
    void fetchTutorProfile(activeProfile.id)
      .then((data) => {
        if (alive) setUnified(data);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [activeProfile.id, role, data]);

  const topTalk = data?.talk_points?.[0];
  const talkLine = TAG_TALK[topTalk?.tag || ""] || ({
    primary_low: "今天学到了什么？画给我看看好吗？",
    primary_high: "这周哪道题最有意思？你能教我怎么做吗？",
    junior: "这周有没有一道题，开始不会，后来想明白了？",
    senior_high: "这周哪种解题方法最有用？换个条件还能用吗？",
  } as Record<string, string>)[activeProfile?.grade_band] || "这周你最想和我分享什么？";

  const suggestions = useMemo(() => {
    const m = data?.mistakes;
    const out: string[] = [];
    if ((m?.due || 0) > 0) out.push(`今晚有 ${m?.due} 道题要复习，提醒他打开“今日训练”即可，不用讲题。`);
    if ((m?.week_new || 0) > 0) out.push(`这周新增 ${m?.week_new} 道错题，先消化已讲的，不用急着加量。`);
    if ((m?.graduating || 0) > 0) out.push(`有 ${m?.graduating} 道题快过关了，让孩子自己讲一遍方法，比再做十道更有用。`);
    if (!out.length) out.push("让孩子自己选一个想学的内容，一起定个小目标。");
    return out.slice(0, 3);
  }, [data]);

  useEffect(() => {
    setDailyHtml("");
    setDailyOpen(false);
    setDailyError("");
  }, [activeProfile?.id]);

  const openDailyReport = async () => {
    if (dailyBusy) return;
    setDailyBusy(true);
    setDailyOpen(false);
    setDailyHtml("");
    setDailyError("");
    try {
      const data = await readWithin(fetchDailyReport(activeProfile?.id || getActiveChildId()));
      if (!data.html?.trim()) throw new Error("empty report");
      setDailyHtml(data.html);
      setDailyOpen(true);
    } catch {
      setDailyError("今日报告未能加载。请再点一次「今日学习报告」，本周报告仍可查看。");
    } finally {
      setDailyBusy(false);
    }
  };

  const downloadDailyReport = () => {
    if (!dailyHtml) return;
    const blob = new Blob([dailyHtml], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `学情报告-${activeProfile?.name || "学习档案"}-${new Date().toISOString().slice(0, 10)}.html`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  if (!allowed) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--lt-muted)]">
        <Loader2 size={16} className="animate-spin" /> 正在验证家长身份…
      </div>
    );
  }

  if (state.kind === "loading") {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--lt-muted)]">
        <Loader2 size={16} className="animate-spin" /> 正在整理本周报告…
      </div>
    );
  }

  if (state.kind === "error") {
    return (
      <div className="lt-page lt-page-narrow">
        <div className="lt-card flex items-start gap-3 p-5">
          <TriangleAlert size={18} className="mt-0.5 text-[var(--lt-coral)]" />
          <div className="min-w-0 flex-1">
            <p className="text-[13px] font-semibold">报告读取失败</p>
            <p className="mt-1 text-[12px] text-[var(--lt-muted)]">
              本机服务可能还没就绪。稍等几秒再试一次；一直失败就退回家长视图。
            </p>
            <button
              type="button"
              className="lt-btn lt-btn-ghost lt-btn-sm mt-3"
              onClick={() => { setEntry(null); setReloadKey((k) => k + 1); }}
            >
              重新读取
            </button>
          </div>
        </div>
      </div>
    );
  }

  const childName = activeProfile?.name || "孩子";
  const week = data?.week;
  const m = data?.mistakes;
  const series = week?.series ?? [];
  const maxMinutes = Math.max(1, ...series.map((p) => Number(p.minutes || 0)));

  return (
    <div className="lt-page lt-page-narrow lt-scroll lt-report">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link href="/tutor/parent" className="mb-3 inline-flex items-center gap-1 text-[11.5px] text-[var(--lt-muted)] hover:text-[var(--lt-coral)]">
            <ArrowLeft size={12} /> 回家长视图
          </Link>
          <h1 className="lt-h1">{childName}的本周报告</h1>
          <p className="lt-sub">先和孩子挑一道最近的错题，聊聊哪一步还需要帮忙。这里只统计本机记录，笔记自测单独列出。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={dailyBusy}
            onClick={() => void openDailyReport()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--lt-ink-2)] hover:border-[var(--lt-coral)] hover:text-[var(--lt-coral)] disabled:opacity-60"
          >
            {dailyBusy ? <Loader2 size={12} className="animate-spin" /> : <FileText size={12} />}
            今日学习报告
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--lt-ink-2)] hover:border-[var(--lt-coral)] hover:text-[var(--lt-coral)]"
          >
            <Printer size={12} /> 打印 / 存 PDF
          </button>
        </div>
      </header>


      {dailyError ? (
        <p role="alert" className="mt-3 text-[11.5px] text-[#b23a2c]">{dailyError}</p>
      ) : null}
      {dailyOpen && dailyHtml ? (
        <section className="lt-card mt-4 overflow-hidden p-0">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--lt-line)] px-4 py-2.5">
            <span className="inline-flex items-center gap-1.5 text-[11.5px] font-medium">
              <FileText size={12} className="text-[var(--lt-coral)]" /> 今日学习报告（学生版 / 家长版可切换）
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={downloadDailyReport}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2 py-1 text-[10.5px] text-[var(--lt-ink-2)] hover:border-[var(--lt-coral)] hover:text-[var(--lt-coral)]"
              >
                <Download size={11} /> 下载 HTML
              </button>
              <button
                type="button"
                onClick={() => setDailyOpen(false)}
                className="text-[10.5px] text-[var(--lt-muted)] underline"
              >
                收起
              </button>
            </div>
          </div>
          <iframe
            title="今日学习报告"
            srcDoc={dailyHtml}
            sandbox="allow-scripts"
            className="h-[640px] w-full border-0 bg-white"
          />
        </section>
      ) : null}

      <section className="lt-card mt-4 p-5" aria-label="本周小结">
        <h2 className="text-base font-semibold">这周做了什么</h2>
        <p className="mt-2 text-sm leading-relaxed">
          {week?.minutes || week?.problems_done || m?.review_week_done || m?.week_new
            ? [
                week?.minutes && `学习了 ${fmtMinutes(week.minutes)}`,
                week?.problems_done && `完成了 ${week.problems_done} 道题`,
                m?.review_week_done && `复习了 ${m.review_week_done} 道错题`,
                m?.week_new && `新增了 ${m.week_new} 道错题`,
              ].filter(Boolean).join("，") + "。"
            : "本周还没有做题或复习记录（笔记自测另计）。"}
        </p>
        <p className="mt-2 text-sm leading-relaxed">
          <strong>今天可以这样陪孩子：</strong>
          {m?.due ? `有 ${m.due} 道错题到了复习时间。打开孩子首页，选一道一起看。`
            : m?.review_week_done ? "让孩子挑一道复习过的题，讲讲这次是怎么想的。"
            : "听孩子讲一件刚学会的事，遇到难处再一起想办法。"}
        </p>
        <PracticeFeedback profile={childKey} band={activeProfile.grade_band} />
      </section>
      {/* 一句话总结 */}
      <section className="lt-card mt-4 p-5">
        <div className="flex items-center gap-2 text-[11px] font-semibold tracking-[0.08em] text-[var(--lt-muted)]">
          <MessageCircle size={13} className="text-[var(--lt-coral)]" /> 一句可以聊的话
        </div>
        <p className="mt-2 text-[15px] font-medium leading-relaxed text-[var(--lt-ink)]">
          “{talkLine}”
        </p>
        <p className="mt-2 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
          先听孩子讲完，再问一句哪里需要帮忙。
        </p>
      </section>

      <Daily profile={activeProfile.id} />
      <details className="lk-fold mt-4">
        <summary>查看每天的学习时间、错题和下周建议</summary>
      {/* 本周概览 */}
      <section className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="lt-card p-4">
          <div className="text-[11px] text-[var(--lt-muted)]">本周学习</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">{fmtMinutes(week?.minutes)}</div>
          <div className="mt-0.5 text-[11px] text-[var(--lt-muted)]">完成 {week?.problems_done || 0} 题</div>
        </div>
        <div className="lt-card p-4">
          <div className="text-[11px] text-[var(--lt-muted)]">错题复习</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">{m?.review_week_done || 0}</div>
          <div className="mt-0.5 text-[11px] text-[var(--lt-muted)]">答对 {m?.review_week_correct || 0}</div>
        </div>
        <div className="lt-card p-4">
          <div className="text-[11px] text-[var(--lt-muted)]">错题本</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">{m?.total_active || 0}</div>
          <div className="mt-0.5 text-[11px] text-[var(--lt-muted)]">本周新增 {m?.week_new || 0}</div>
        </div>
        <div className="lt-card p-4">
          <div className="text-[11px] text-[var(--lt-muted)]">连续打卡</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">{data?.checkin?.streak || 0} 天</div>
          <div className="mt-0.5 text-[11px] text-[var(--lt-muted)]">{data?.checkin?.checked_today ? "今天已打卡" : "今天还没打卡"}</div>
        </div>
      </section>

      {/* 一周节奏 */}
      <section className="lt-card mt-3 p-5">
        <div className="flex items-center gap-2">
          <CalendarCheck size={14} className="text-[var(--lt-teal)]" />
          <h2 className="text-[13px] font-semibold">这一周的节奏</h2>
        </div>
        {series.some((p) => Number(p.minutes || 0) > 0) ? (
          <div className="mt-4 flex h-24 items-end gap-2">
            {series.slice(-7).map((p, i) => {
              const h = Math.max(4, Math.round((Number(p.minutes || 0) / maxMinutes) * 72));
              return (
                <div key={`${p.date || i}`} className="flex min-w-0 flex-1 flex-col items-center gap-1">
                  <div
                    className="w-full rounded-t-md bg-[var(--lt-coral)]/70"
                    style={{ height: `${h}px` }}
                    title={`${p.date || ""} · ${p.minutes || 0} 分钟`}
                  />
                  <span className="text-[9px] text-[var(--lt-muted)]">
                    {p.date ? new Date(`${p.date}T00:00:00`).toLocaleDateString("zh-CN", { weekday: "short" }) : ""}
                  </span>
                </div>
              );
            })}
          </div>
        ) : (
          <p className="mt-2 text-[12px] text-[var(--lt-muted)]">这周还没有学习记录。</p>
        )}
      </section>

      {/* 卡点与建议 */}
      <section className="mt-3 grid gap-3 lg:grid-cols-2">
        <div className="lt-card p-5">
          <div className="flex items-center gap-2">
            <TriangleAlert size={14} className="text-[var(--lt-coral)]" />
            <h2 className="text-[13px] font-semibold">这周卡在哪</h2>
          </div>
          {(data?.talk_points?.length || 0) > 0 ? (
            <ul className="mt-3 space-y-2">
              {data?.talk_points?.slice(0, 3).map((p) => (
                <li key={p.tag || p.label} className="rounded-xl bg-[var(--lt-surface-2)] px-3 py-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[12.5px] font-medium">{p.label || "还没分析出错因"}</span>
                    <span className="text-[10.5px] text-[var(--lt-muted)]">{p.count || 0} 道</span>
                  </div>
                  <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">{p.advice}</p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-[12px] text-[var(--lt-muted)]">这周没有明显卡点，保持节奏就好。</p>
          )}
        </div>

        <div className="lt-card p-5">
          <div className="flex items-center gap-2">
            <BookOpenCheck size={14} className="text-[var(--lt-indigo)]" />
            <h2 className="text-[13px] font-semibold">下周可以这样做</h2>
          </div>
          <ul className="mt-3 space-y-2">
            {suggestions.map((s) => (
              <li key={s} className="flex items-start gap-2 text-[12px] leading-relaxed text-[var(--lt-ink-2)]">
                <CheckCircle2 size={13} className="mt-0.5 shrink-0 text-[var(--lt-teal)]" />
                {s}
              </li>
            ))}
          </ul>
        </div>
      </section>

      {unified ? (
        <section className="lt-card mt-3 p-5">
          <div className="flex items-center gap-2">
            <BookOpenCheck size={14} className="text-[var(--lt-indigo)]" />
            <h2 className="text-[13px] font-semibold">还有哪些练习和计划</h2>
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2 text-[12px] sm:grid-cols-4">
            <div className="rounded-xl bg-[var(--lt-surface-2)] p-3">
              <div className="text-[10.5px] text-[var(--lt-muted)]">题库总题数</div>
              <div className="mt-1 text-[16px] font-semibold tabular-nums">{unified.bank?.total || 0}</div>
            </div>
            <div className="rounded-xl bg-[var(--lt-surface-2)] p-3">
              <div className="text-[10.5px] text-[var(--lt-muted)]">题库待复习</div>
              <div className="mt-1 text-[16px] font-semibold tabular-nums">{unified.bank?.due || 0}</div>
            </div>
            <div className="rounded-xl bg-[var(--lt-surface-2)] p-3">
              <div className="text-[10.5px] text-[var(--lt-muted)]">已掌握的知识点 / 共记录</div>
              <div className="mt-1 text-[16px] font-semibold tabular-nums">
                {unified.mastery?.counts?.verified || 0} / {unified.mastery?.counts?.total || 0}
              </div>
            </div>
            <div className="rounded-xl bg-[var(--lt-surface-2)] p-3">
              <div className="text-[10.5px] text-[var(--lt-muted)]">计划剩余目标</div>
              <div className="mt-1 text-[16px] font-semibold tabular-nums">{unified.plan?.remaining || 0}</div>
            </div>
          </div>
          {unified.weak_knowledge_points?.length ? (
            <p className="mt-2 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
              当前薄弱点：
              {unified.weak_knowledge_points.slice(0, 5).map((item) => item.title).join("、")}
            </p>
          ) : null}
        </section>
      ) : null}

      {/* 错题复习安排 */}
      <section className="lt-card mt-3 p-5">
        <div className="flex items-center gap-2">
          <Flame size={14} className="text-[var(--lt-coral)]" />
          <h2 className="text-[13px] font-semibold">错题复习安排</h2>
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2 text-[12px] sm:grid-cols-4">
          <div className="rounded-xl bg-[var(--lt-surface-2)] p-3">
            <div className="text-[10.5px] text-[var(--lt-muted)]">今天到期</div>
            <div className="mt-1 text-[16px] font-semibold tabular-nums">{m?.due || 0}</div>
          </div>
          <div className="rounded-xl bg-[var(--lt-surface-2)] p-3">
            <div className="text-[10.5px] text-[var(--lt-muted)]">7 天内到期</div>
            <div className="mt-1 text-[16px] font-semibold tabular-nums">{m?.due_7d || 0}</div>
          </div>
          <div className="rounded-xl bg-[var(--lt-surface-2)] p-3">
            <div className="text-[10.5px] text-[var(--lt-muted)]">快过关了</div>
            <div className="mt-1 text-[16px] font-semibold tabular-nums">{m?.graduating || 0}</div>
          </div>
          <div className="rounded-xl bg-[var(--lt-surface-2)] p-3">
            <div className="text-[10.5px] text-[var(--lt-muted)]">本周复习</div>
            <div className="mt-1 text-[16px] font-semibold tabular-nums">{m?.review_week_done || 0}</div>
          </div>
        </div>
      </section>

      </details>
      <p className="mt-4 pb-8 text-center text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
        这是只读报告。只帮助了解情况，不改变孩子的学习安排；学习数据保存在这台电脑上。
      </p>
    </div>
  );
}
