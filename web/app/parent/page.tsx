"use client";
/**
 * /parent — 家长中心（2026-11-16，LinkDesk 家长端逻辑复用）。
 *
 * 门禁与首启 Setup 在 /lock 双门页（应用启动即区分家长/学生入口）：
 *   /lock → 家长门（首启 Setup 或 PIN 验证）→ 本页家长中心。
 * 本页只承载已解锁的家长中心；未解锁（无 role/未过 PIN）一律回 /lock——
 * 保证孩子与家长的切换每次都过门，学生无法停留在家长中心。
 *
 * 场景（handoff §28/§30）：家长每次停留 ≤3 分钟，动机是「看看孩子怎么样
 * + 处理该我做的事 + 带一句话去聊」。因此信息按此排序：
 *   身份条 → 本周状态快照（数字化）→ 需要你做的（唯一行动区）
 *   → 复习健康度 + 和孩子聊什么（并排）→ 设置。
 * 设计红线：不给排名、不给操作流水；所有数据只在本机。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Flame,
  Loader2,
  Lock,
  MessageCircle,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import CheckinCard from "@/components/checkin/CheckinCard";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { listMistakeSummary } from "@/lib/homework-api";
import { apiUrl } from "@/lib/api";

interface ParentProfile {
  ok: boolean;
  has_pin: boolean;
  grade_band: string;
  limits?: Record<string, unknown>;
}

interface PendingMistake {
  id: string;
  question_text: string;
  wrong_answer: string;
  correct_answer: string;
  options: Record<string, string>;
  teacher_verdict: string;
  mistake_analysis: string;
  subject: string;
  error_tags: string[];
  created_at: number;
}

interface TalkPoint {
  tag: string;
  label: string;
  count: number;
  advice: string;
}

interface ParentOverview {
  ok: boolean;
  checkin: { streak?: number; checked_today?: boolean; today_quote?: string };
  week: { minutes?: number; problems_done?: number };
  mistakes: {
    total_active: number;
    week_new: number;
    teacher_week: { correct: number; incorrect: number; unknown: number };
    due: number;
    due_7d: number;
    graduating: number;
    review_week_done: number;
    review_week_correct: number;
  };
  talk_points: TalkPoint[];
  tag_scope: string;
  pending_grading: PendingMistake[];
}

const BANDS = ["primary_low", "primary_high", "junior", "senior_high"] as const;

export default function ParentCenterPage() {
  const { t } = useTranslation();
  const router = useRouter();
  const [profile, setProfile] = useState<ParentProfile | null>(null);
  const [overview, setOverview] = useState<ParentOverview | null>(null);
  const [summary, setSummary] = useState<{ groups?: Array<{ structure_title?: string; count?: number }> } | null>(null);
  const [loading, setLoading] = useState(true);
  const [gate, setGate] = useState<"checking" | "locked" | "open">("checking");
  const [verdictBusy, setVerdictBusy] = useState("");
  const [verdictError, setVerdictError] = useState("");
  const needsYouRef = useRef<HTMLElement | null>(null);

  // 身份门：role=parent 且已过 PIN 才显示家长中心；否则回 /lock（家长门展开）
  useEffect(() => {
    const role = sessionStorage.getItem("linkey-role") || "";
    const unlockedNow = sessionStorage.getItem("linkey-parent-unlocked") === "1";
    if (role === "parent" && unlockedNow) {
      setGate("open");
    } else {
      setGate("locked");
      router.replace("/lock?mode=parent");
    }
  }, [router]);

  const loadCenter = useCallback(async () => {
    const [ov, s] = await Promise.all([
      fetch(apiUrl("/api/parent/overview")).then((r) => r.json()).catch(() => null),
      listMistakeSummary().catch(() => null),
    ]);
    if (ov?.ok) setOverview(ov);
    setSummary(s);
    setLoading(false);
  }, []);

  useEffect(() => {
    if (gate !== "open") return;
    void loadCenter();
    void (async () => {
      try {
        const res = await fetch(apiUrl("/api/parent/profile"));
        const p = await res.json();
        if (p?.ok) setProfile(p);
      } catch {
        // 静默：学段按钮回落到无选中态，点按即写入
      }
    })();
  }, [gate, loadCenter]);

  const setBand = async (band: string) => {
    const res = await fetch(apiUrl("/api/parent/grade-band"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ band }),
    });
    const resJson = await res.json();
    if (resJson.ok) setProfile((p) => (p ? { ...p, grade_band: band } : p));
  };

  // 待确认判分队列的定夺：incorrect=确认是错题（进复习调度）correct=其实做对了（出队）
  const applyVerdict = async (id: string, verdict: "correct" | "incorrect") => {
    setVerdictBusy(id);
    setVerdictError("");
    try {
      const res = await fetch(apiUrl("/api/parent/mistake-verdict"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, verdict }),
      });
      const body = await res.json();
      if (!body.ok) setVerdictError(body.message || t("Save failed — try again."));
      void loadCenter();
    } catch {
      setVerdictError(t("Save failed — try again."));
    } finally {
      setVerdictBusy("");
    }
  };

  const weak = [...(summary?.groups ?? [])]
    // 只展示已归因的薄弱点：structure_title 为空（匹配器拿不准）的组
    // 是系统内部状态，不该当作"薄弱点"丢给家长（handoff §6 归因契约）。
    .filter((g) => (g.count ?? 0) > 0 && Boolean(g.structure_title))
    .sort((a, b) => (b.count ?? 0) - (a.count ?? 0))
    .slice(0, 5);

  // 门禁未过 → /lock 重定向过渡帧
  if (gate !== "open") {
    return (
      <div className="flex h-full items-center justify-center bg-[var(--background)]">
        <Loader2 size={18} className="animate-spin text-[var(--muted-foreground)]" />
      </div>
    );
  }

  const gradeBandLabel = profile?.grade_band ? t(`band.${profile.grade_band}`) : "";
  const mk = overview?.mistakes;
  const pending = overview?.pending_grading ?? [];
  const talkPoints = overview?.talk_points ?? [];
  const teacherJudged = (mk?.teacher_week?.correct ?? 0) + (mk?.teacher_week?.incorrect ?? 0);
  const weekQuiet = !loading && (overview?.week?.problems_done ?? 0) === 0 && (overview?.week?.minutes ?? 0) === 0;

  const Stats = [
    { label: t("Check-in days"), value: overview?.checkin?.streak ?? 0, icon: <Flame size={14} /> },
    { label: t("Minutes studied"), value: overview?.week?.minutes ?? 0 },
    { label: t("Problems done"), value: overview?.week?.problems_done ?? 0 },
    { label: t("New mistakes"), value: mk?.week_new ?? 0 },
  ];

  return (
    <div className="mx-auto flex h-full w-full max-w-[880px] flex-col gap-4 overflow-y-auto p-4 pb-16">
      {/* 身份条：谁在看、看的是什么数据、如何回去 */}
      <header className="flex items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-[20px] font-semibold">
            {t("Parent view")}
            {gradeBandLabel ? (
              <span className="rounded-full bg-[var(--primary)]/10 px-2.5 py-1 text-[11.5px] font-normal text-[var(--primary)]">
                {gradeBandLabel}
              </span>
            ) : null}
          </h1>
          <p className="mt-1 flex items-center gap-1 text-[11.5px] text-[var(--muted-foreground)]">
            <ShieldCheck size={12} />
            {t("Every data point stays on this computer.")}
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            // 返回孩子视图 = 退出家长中心：清身份与解锁标记，
            // 重新进入家长视图需要再过一次 PIN（孩子隔离）。
            sessionStorage.removeItem("linkey-role");
            sessionStorage.removeItem("linkey-parent-unlocked");
            router.push("/lock");
          }}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        >
          <ArrowLeft size={14} />
          {t("Back to student view")}
        </button>
      </header>

      {loading ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-[var(--border)] p-10">
          <Loader2 size={16} className="animate-spin" />
        </div>
      ) : (
        <>
          {/* 本周状态快照：四个数字 + 一句结论，取代孤立统计卡 */}
          <section className="rounded-xl border border-[var(--border)] p-4">
            <h2 className="mb-3 text-[13px] font-semibold text-[var(--muted-foreground)]">
              {t("Your child's week")}
            </h2>
            <div className="grid grid-cols-4 gap-2">
              {Stats.map((s) => (
                <div key={s.label} className="flex flex-col gap-0.5">
                  <span className="flex items-center gap-1 text-[22px] font-semibold leading-tight text-[var(--foreground)]">
                    {s.value}
                    {s.icon ? <span className="text-[var(--primary)]">{s.icon}</span> : null}
                  </span>
                  <span className="text-[11.5px] text-[var(--muted-foreground)]">{s.label}</span>
                </div>
              ))}
            </div>
            <p className="mt-3 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
              {weekQuiet
                ? t("A quiet week so far — a gentle nudge to capture one page of homework.")
                : <>
                    {t("{{n}} new mistakes this week", { n: mk?.week_new ?? 0 })}
                    {teacherJudged > 0
                      ? "，" +
                        t("teacher graded {{judged}} of them ({{wrong}} marked wrong)", {
                          judged: teacherJudged,
                          wrong: mk?.teacher_week?.incorrect ?? 0,
                        })
                      : ""}
                    {"，" + t("{{n}} in the notebook now", { n: mk?.total_active ?? 0 })}
                  </>}
            </p>
            {pending.length > 0 ? (
              <button
                type="button"
                onClick={() => needsYouRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })}
                className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-[var(--primary)]/10 px-3 py-1.5 text-[12px] font-medium text-[var(--primary)] transition-colors hover:bg-[var(--primary)]/20"
              >
                <AlertCircle size={13} />
                {t("{{n}} grading questions need your call", { n: pending.length })}
              </button>
            ) : null}
          </section>

          <CheckinCard readOnly compact />

          {/* 需要你做的：待确认判分队列（唯一必须家长参与的功能）+ 薄弱点 */}
          <section ref={needsYouRef} className="scroll-mt-4 rounded-xl border border-[var(--border)] p-4">
            <h2 className="mb-3 flex items-center gap-1.5 text-[14px] font-semibold">
              {t("Needs your attention")}
              {pending.length > 0 ? (
                <span className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11px] font-normal text-[var(--primary)]">
                  {pending.length}
                </span>
              ) : null}
            </h2>
            {pending.length === 0 ? (
              <p className="flex items-center gap-2 text-[12.5px] text-[var(--muted-foreground)]">
                <CheckCircle2 size={14} className="text-[var(--primary)]" />
                {t("Nothing pending — all caught up.")}
              </p>
            ) : (
              <div className="flex flex-col gap-2.5">
                <p className="text-[12px] text-[var(--muted-foreground)]">
                  {t("Grading could not decide these — you make the call, then they enter the review schedule.")}
                </p>
                {verdictError ? (
                  <p className="flex items-center gap-1.5 text-[12px] text-[var(--destructive,#dc2626)]">
                    <AlertCircle size={12} />
                    {verdictError}
                  </p>
                ) : null}
                {pending.map((m) => (
                  <div key={m.id} className="rounded-lg border border-[var(--border)] bg-[var(--muted)]/30 p-3">
                    <p className="text-[13.5px] leading-relaxed text-[var(--foreground)]">
                      <RichInlineMarkdown content={m.question_text} />
                    </p>
                    {Object.keys(m.options || {}).length > 0 ? (
                      <div className="mt-2 grid grid-cols-1 gap-x-4 gap-y-0.5 sm:grid-cols-2">
                        {Object.entries(m.options).map(([k, v]) => (
                          <span key={k} className="min-w-0 truncate text-[12px] text-[var(--muted-foreground)]">
                            {k}. {v}
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {m.wrong_answer ? (
                      <p className="mt-1.5 text-[12px] text-[var(--muted-foreground)]">
                        {t("Child's answer")}: {m.wrong_answer}
                      </p>
                    ) : null}
                    {m.mistake_analysis ? (
                      <p className="mt-1.5 border-l-2 border-[var(--primary)]/30 pl-2 text-[12px] leading-relaxed text-[var(--muted-foreground)]">
                        {m.mistake_analysis}
                      </p>
                    ) : null}
                    <div className="mt-2.5 flex gap-2">
                      <button
                        type="button"
                        disabled={verdictBusy === m.id}
                        onClick={() => void applyVerdict(m.id, "incorrect")}
                        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--primary)] bg-[var(--primary)]/10 px-3 py-1.5 text-[12px] font-medium text-[var(--primary)] transition-colors hover:bg-[var(--primary)]/20 disabled:opacity-50"
                      >
                        <XCircle size={13} />
                        {t("Confirm it is a mistake")}
                      </button>
                      <button
                        type="button"
                        disabled={verdictBusy === m.id}
                        onClick={() => void applyVerdict(m.id, "correct")}
                        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
                      >
                        <CheckCircle2 size={13} />
                        {t("Actually correct")}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {weak.length > 0 ? (
              <div className="mt-4 border-t border-[var(--border)] pt-3">
                <div className="mb-2 text-[12.5px] text-[var(--muted-foreground)]">{t("Weak knowledge points")}</div>
                <div className="flex flex-wrap gap-1.5">
                  {weak.map((g, i) => (
                    <span
                      key={g.structure_title || i}
                      className="rounded-full bg-[var(--primary)]/10 px-2.5 py-1 text-[12px] text-[var(--primary)]"
                    >
                      {g.structure_title || t("Unclassified")} ×{g.count}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}
          </section>

          {/* 下半区并排：复习健康度（在转吗）+ 和孩子聊什么（带话术） */}
          <div className="grid grid-cols-1 items-start gap-4 md:grid-cols-2">
            <section className="rounded-xl border border-[var(--border)] p-4">
              <h2 className="mb-3 text-[14px] font-semibold">{t("Review health")}</h2>
              <div className="grid grid-cols-3 gap-2">
                {[
                  { label: t("Due now"), value: mk?.due ?? 0 },
                  { label: t("Due in 7 days"), value: mk?.due_7d ?? 0 },
                  { label: t("Reviews this week"), value: mk?.review_week_done ?? 0 },
                ].map((s) => (
                  <div key={s.label} className="flex flex-col gap-0.5">
                    <span className="text-[18px] font-semibold leading-tight text-[var(--foreground)]">{s.value}</span>
                    <span className="text-[11px] leading-snug text-[var(--muted-foreground)]">{s.label}</span>
                  </div>
                ))}
              </div>
              {(mk?.graduating ?? 0) > 0 || (mk?.review_week_correct ?? 0) > 0 ? (
                <p className="mt-3 border-t border-[var(--border)] pt-2.5 text-[12px] leading-relaxed text-[var(--primary)]">
                  {(mk?.graduating ?? 0) > 0
                    ? t("{{n}} mistakes are one step from graduating", { n: mk?.graduating ?? 0 })
                    : ""}
                  {(mk?.graduating ?? 0) > 0 && (mk?.review_week_correct ?? 0) > 0 ? " · " : ""}
                  {(mk?.review_week_correct ?? 0) > 0
                    ? t("{{n}} review answers correct this week", { n: mk?.review_week_correct ?? 0 })
                    : ""}
                </p>
              ) : null}
            </section>

            <section className="rounded-xl border border-[var(--border)] p-4">
              <h2 className="mb-3 flex items-center gap-1.5 text-[14px] font-semibold">
                <MessageCircle size={15} className="text-[var(--primary)]" />
                {t("What to talk about with your child")}
              </h2>
              {talkPoints.length === 0 ? (
                <p className="text-[12.5px] text-[var(--muted-foreground)]">{t("No error-type data yet.")}</p>
              ) : (
                <div className="flex flex-col gap-2.5">
                  {talkPoints.map((p) => (
                    <div key={p.tag} className="rounded-lg bg-[var(--muted)]/30 p-2.5">
                      <span className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11.5px] text-[var(--primary)]">
                        {p.label} ×{p.count}
                      </span>
                      <p className="mt-1.5 text-[12.5px] leading-relaxed text-[var(--foreground)]">{p.advice}</p>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* 设置区：学段 + PIN */}
          <section className="rounded-xl border border-[var(--border)] p-4">
            <h2 className="mb-3 text-[14px] font-semibold">{t("Settings")}</h2>
            <div className="mb-4">
              <div className="mb-2 text-[12.5px] text-[var(--muted-foreground)]">
                {t("Child's grade band (affects lesson tone and paper sorting)")}
              </div>
              <div className="grid grid-cols-4 gap-1.5">
                {BANDS.map((b) => (
                  <button
                    key={b}
                    type="button"
                    onClick={() => void setBand(b)}
                    className={`min-h-9 rounded-lg border px-2 py-2 text-[12.5px] transition-colors ${
                      profile?.grade_band === b
                        ? "border-[var(--primary)] bg-[var(--primary)]/10 text-[var(--primary)]"
                        : "border-[var(--border)] text-[var(--muted-foreground)] hover:border-[var(--primary)]/60"
                    }`}
                  >
                    {t(`band.${b}`)}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Lock size={13} className="text-[var(--muted-foreground)]" />
              <span className="text-[12.5px] text-[var(--muted-foreground)]">
                {t("Parent PIN is set. Changing it requires the old PIN (coming in the next update).")}
              </span>
            </div>
          </section>

          <p className="text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
            {t(
              "Tip: discuss open questions with your child instead of judging scores. The mistake notebook is for practising, not for ranking.",
            )}
          </p>
        </>
      )}
    </div>
  );
}
