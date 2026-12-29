"use client";
/**
 * /today — 今日作业（v4 默认首页）。
 *
 * v4 设计对齐（prototype/linkey-demo-v4.html renderToday）：
 * - 学生端概览，所有「继续」动作都回到对话页完成讲解；
 * - 统计行四卡：待订正错题 / 薄弱知识点 / 可生成课件 / 拍题导入；
 * - 「今晚要处理的三件事」：取最近错题前 3 条，每行带源卷信息与
 *   「去对话讲解」——pending payload 交接（与错题本同一条链路）。
 *
 * 数据源：/api/homework/mistakes 与 /summary（错题本同一数据层，零新后端）。
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  BookX,
  Camera,
  Clapperboard,
  Dumbbell,
  Lightbulb,
  MessageSquareText,
  Network,
  Shapes,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import {
  listMistakeSummary,
  listMistakes,
  type MistakeEntry,
  errorTagLabels,
} from "@/lib/homework-api";
import { setPendingPromptPayload } from "@/lib/pending-prompt";
import { problemKey, startHintMode } from "@/lib/ask-question";
import { buildSolvePrompt, type SolveModeId } from "@/lib/solve-modes";
import CheckinCard from "@/components/checkin/CheckinCard";
import { EmptyState } from "@/shared/ui/EmptyState";

function fmtDate(ts?: number): string {
  if (!ts) return "";
  try {
    return new Date(ts * 1000).toLocaleDateString(undefined, {
      month: "numeric",
      day: "numeric",
    });
  } catch {
    return "";
  }
}

function ExplainButtons({ text, subject }: { text: string; subject?: string }) {
  const { t } = useTranslation();
  const router = useRouter();
  const go = (capability: string) => {
    // 「先讲思路」对齐 canvas 的 explainHint：走 hintMode，之后能"再提示一步"。
    // hint 的 key 用纯题面（不带交接指令），与各入口的历史行为一致。
    if (capability === "guided") startHintMode(problemKey(text));
    // 讲法文案只有一份（lib/solve-modes，2026-12-11）：这里原来复制了
    // homework 页的整段 if-else，改一处漏一处，同一道题在不同入口的
    // 指令措辞就不一样。
    setPendingPromptPayload({
      text: buildSolvePrompt(capability as SolveModeId, { text }),
      capability: capability === "guided" ? "deep_solve" : capability,
      tools: [],
      subject,
    });
    router.push("/chat");
  };
  return (
    <span className="inline-flex shrink-0 flex-col items-end gap-1">
      <button
        type="button"
        onClick={() => go("deep_solve")}
        className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-2.5 text-[12px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95"
      >
        <MessageSquareText size={12} strokeWidth={2} />
        {t("Chat solve")}
      </button>
      <span className="flex flex-wrap justify-end gap-1">
        <button
          type="button"
          onClick={() => go("visualize")}
          className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] px-2 text-[11px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
        >
          <Shapes size={11} strokeWidth={2} />
          {t("Diagram solve")}
        </button>
        <button
          type="button"
          onClick={() => go("video_lesson")}
          className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] px-2 text-[11px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
        >
          <Clapperboard size={11} strokeWidth={2} />
          {t("Video solve")}
        </button>
        <button
          type="button"
          onClick={() => go("guided")}
          className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] px-2 text-[11px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
        >
          <Lightbulb size={11} strokeWidth={2} />
          {t("Guide me")}
        </button>
      </span>
    </span>
  );
}

export default function TodayPage() {
  const { t } = useTranslation();
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [groupCount, setGroupCount] = useState(0);
  const [dueCount, setDueCount] = useState(0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [list, summary, due] = await Promise.all([
          listMistakes(),
          listMistakeSummary(),
          listMistakes("default", true),
        ]);
        if (cancelled) return;
        setMistakes(list);
        setTotal(summary.total);
        setGroupCount(summary.groups.length);
        setDueCount(due.length);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // 今晚要处理的三件事：最近错题前 3 条（v4 语义——都回对话里讲）
  const tonight = mistakes.slice(0, 3);

  // 行动优先级：待订正 → 今日复习 → 拍题 → 薄弱点（只读信息殿后）。
  const stats = [
    {
      href: "/mistakes",
      icon: BookX,
      value: total,
      label: t("Mistakes to correct"),
    },
    {
      href: "/today/train",
      icon: Dumbbell,
      value: dueCount,
      label: t("Today's training"),
    },
    {
      href: "/homework",
      icon: Camera,
      value: null as unknown as number,
      label: t("Capture & import"),
    },
    {
      href: "/mistakes",
      icon: Network,
      value: groupCount,
      label: t("Weak knowledge points"),
    },
  ];

  return (
    <div className="mx-auto flex h-full w-full max-w-[880px] flex-col gap-5 overflow-y-auto p-4 pb-16">
      <header className="flex flex-col gap-1">
        <h1 className="text-[20px] font-semibold">{t("Today's homework")}</h1>
        <p className="text-[13px] text-[var(--muted-foreground)]">
          {loading
            ? t("Loading…")
            : total > 0
              ? t("{{n}} mistakes to correct · {{due}} due for review now", {
                  n: total,
                  due: dueCount,
                })
              : t("A blank page today — capture one to get started.")}
        </p>
      </header>

      {loading ? (
        <div className="flex flex-col gap-3" aria-busy="true">
          <div className="h-[128px] animate-pulse rounded-xl bg-[var(--muted)]" />
          <div className="h-16 animate-pulse rounded-xl bg-[var(--muted)]" />
        </div>
      ) : (
        <>
          {/* 行动入口优先：首屏先看到"今天要做什么"，打卡与清单随后 */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {stats.map((s) => (
              <Link
                key={s.label}
                href={s.href}
                className="group flex flex-col gap-2 rounded-2xl border border-[var(--border)] bg-[var(--popover)] p-4 transition-[border-color] hover:border-[var(--primary)]"
              >
                <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--primary)]/12 text-[var(--primary)]">
                  <s.icon size={18} strokeWidth={1.8} />
                </span>
                <span className="font-serif text-[24px] leading-tight text-[var(--primary)]">
                  {s.value === null ? "→" : s.value}
                </span>
                <span className="text-[11.5px] text-[var(--muted-foreground)]">
                  {s.label}
                </span>
              </Link>
            ))}
          </div>

          <CheckinCard compact />

          {/* 今晚要处理的三件事 */}
          <section className="flex flex-col gap-3 rounded-xl border border-[var(--border)] p-4">
            <div className="flex items-center justify-between">
              <h2 className="text-[14px] font-medium">
                {t("Three things to handle tonight")}
              </h2>
              <Link
                href="/mistakes"
                className="text-[12px] text-[var(--muted-foreground)] transition-colors hover:text-[var(--primary)]"
              >
                {t("View all mistakes")} →
              </Link>
            </div>
            {tonight.length === 0 ? (
              <EmptyState
                compact
                icon={<Camera size={18} strokeWidth={1.7} />}
                title={t("Nothing to review yet")}
                description={t("Capture a page of homework to start your mistake notebook.")}
                action={
                  <Link
                    href="/homework"
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-[13px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95"
                  >
                    <Camera size={14} strokeWidth={1.9} />
                    {t("Homework capture")}
                  </Link>
                }
              />
            ) : (
              tonight.map((m, i) => (
                <div
                  key={m.id}
                  className={`flex items-start gap-3 ${i > 0 ? "border-t border-[var(--border)] pt-3" : ""}`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-[12.5px] font-medium text-[var(--foreground)]">
                        {t(`subject.${m.subject}`)}
                        {m.structure_title ? (
                          <span className="ml-1.5 rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11px] text-[var(--primary)]">
                            {m.structure_title}
                          </span>
                        ) : null}
                      </span>
                      {m.needs_review ? (
                        <span className="rounded-full bg-amber-500/15 px-1.5 py-0.5 text-[10.5px] font-medium text-amber-600">
                          {t("To confirm")}
                        </span>
                      ) : null}
                    </div>
                    <div className="mt-1 line-clamp-2 text-[13px] leading-relaxed text-[var(--muted-foreground)]">
                      <RichInlineMarkdown content={m.question_text} />
                    </div>
                    <div className="mt-1 text-[11px] text-[var(--muted-foreground)]">
                      {t("Added")} {fmtDate(m.updated_at || m.created_at)}
                      {m.error_tags?.length
                        ? ` · ${errorTagLabels(m.error_tags.slice(0, 2), t, " · ")}`
                        : ""}
                    </div>
                  </div>
                  <ExplainButtons text={m.question_text} subject={m.subject} />
                </div>
              ))
            )}
          </section>
        </>
      )}
    </div>
  );
}
