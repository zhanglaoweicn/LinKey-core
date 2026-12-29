"use client";
/**
 * /courseware — 视频课件（v4 课程页，形态 A：应用内可交互播放）。
 *
 * v4 设计对齐（prototype/linkey-demo-v4.html renderCourseware）：交付形态是
 * Remotion 产物 lesson.html + 应用内播放器，不是 MP4。生成效果严格走
 * deeptutor 原生 video_lesson capability 全管线（LLM 按 kit.tsx 组件库现写
 * Lesson.tsx → esbuild + QuickJS WASM 逐帧校验 → edge-tts 旁白 → headless
 * Chrome 布局检查 → 自包含 lesson.html → 消息内播放器），本页只负责"选题"
 * 与"发起"——选中错题后以 video_lesson 能力交接进对话，进度与播放都在
 * 对话消息流里完成（与 v4"解题只在对话里发生"同一原则）。
 *
 * 数据源：错题本同一数据层（/api/homework/mistakes），零新后端。
 */

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Clapperboard, Play } from "lucide-react";
import { EmptyState } from "@/shared/ui/EmptyState";
import { useTranslation } from "react-i18next";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { listMistakes, type MistakeEntry, errorTagLabels } from "@/lib/homework-api";
import { setPendingPromptPayload } from "@/lib/pending-prompt";
import { buildSolvePrompt } from "@/lib/solve-modes";

export default function CoursewarePage() {
  const { t } = useTranslation();
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [note, setNote] = useState("");
  // 选项卡（2026-11-16 用户拍板）：不用上下堆叠——两个功能 tab 切换
  const [tab, setTab] = useState<"lessons" | "create">("lessons");
  // 已生成课件索引（2026-11-16）：列出历史 lesson.html，减少重复生成的 token 浪费
  const [lessons, setLessons] = useState<Array<{ turn_id: string; title: string; url: string; mtime: number }>>([]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await listMistakes();
        if (!cancelled) setMistakes(list);
        try {
          const idx = await fetch("/api/homework/video-lessons").then((r) => r.json());
          if (!cancelled && idx.ok) setLessons(idx.lessons ?? []);
        } catch {
          /* 索引失败不影响选题主功能 */
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const selected = useMemo(
    () => mistakes.find((m) => m.id === selectedId) ?? null,
    [mistakes, selectedId],
  );

  /** 错题 → video_lesson 交接文本（2026-12-11：与全应用共用一份讲法文案）。 */
  const lessonPrompt = (m: MistakeEntry): string => {
    // 复盘信息（我当时写的/正确答案/知识点/错误原因）跟在题面后面，
    // 统一放在「题目：」之后 —— 后端 clean_question_text 靠这个标记剥出
    // 纯题面，标题和同题缓存键就不会再混进"Please make a video lesson…"。
    const extra: string[] = [];
    if (m.wrong_answer) extra.push(`${t("My answer")}: ${m.wrong_answer}`);
    if (m.correct_answer) extra.push(`${t("Correct answer")}: ${m.correct_answer}`);
    if (m.knowledge_points?.length) {
      extra.push(`${t("Knowledge points")}: ${m.knowledge_points.join("、")}`);
    }
    if (m.error_tags?.length) {
      extra.push(`${t("Error causes")}: ${errorTagLabels(m.error_tags, t)}`);
    }
    if (note.trim()) extra.push(`${t("What I want the lesson to cover")}: ${note.trim()}`);
    if (extra.length) extra.push(t("Focus on why I got it wrong and teach the concept step by step."));
    return buildSolvePrompt("video_lesson", {
      text: [m.question_text, ...extra].filter(Boolean).join("\n"),
    });
  };

  return (
    <div className="mx-auto flex h-full w-full max-w-[880px] flex-col gap-5 overflow-y-auto p-4 pb-16">
      <header className="flex flex-col gap-1">
        <h1 className="text-[20px] font-semibold">{t("Video lessons")}</h1>
        <p className="text-[13px] text-[var(--muted-foreground)]">
          {t(
            "Watch lessons you have already generated, or create a new one from a mistake in your notebook.",
          )}
        </p>
      </header>

      {/* 选项卡栏 */}
      <div className="flex shrink-0 items-center gap-1 border-b border-[var(--border)]">
        {([
          ["lessons", t("Generated lessons ({{count}})", { count: lessons.length })],
          ["create", t("Generate a new lesson")],
        ] as const).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`-mb-px rounded-t-lg border-x border-t px-4 py-2 text-[13px] transition-colors ${
              tab === key
                ? "border-[var(--border)] bg-[var(--popover)] font-medium text-[var(--foreground)]"
                : "border-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "lessons" ? (
        <>
          {lessons.length > 0 ? (
            <section className="rounded-xl border border-[var(--border)] p-4">
              <ul className="flex flex-col gap-1.5">
                {lessons.map((lesson) => (
                  <li key={lesson.turn_id}>
                    <a
                      href={`/viewer?url=${encodeURIComponent(lesson.url)}&title=${encodeURIComponent(lesson.title)}`}
                      className="flex items-center gap-2.5 rounded-lg border border-[var(--border)] px-3 py-2.5 transition-colors hover:border-[var(--primary)]"
                    >
                      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--primary)]/12 text-[var(--primary)]">
                        <Play size={15} strokeWidth={1.8} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[13px] font-medium text-[var(--foreground)]">
                          {lesson.title}
                        </span>
                        <span className="mt-0.5 block text-[11px] text-[var(--muted-foreground)]">
                          {new Date(lesson.mtime * 1000).toLocaleString()}
                        </span>
                      </span>
                      <span className="shrink-0 rounded-full bg-[var(--primary)]/10 px-2 py-1 text-[11px] text-[var(--primary)]">
                        {t("Watch")}
                      </span>
                    </a>
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            <EmptyState
              compact
              title={t("No lessons generated yet")}
              description={t("Pick a mistake in the next tab to create one.")}
            />
          )}
        </>
      ) : loading ? (
        <div className="flex flex-col gap-2.5" aria-busy="true">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-[68px] animate-pulse rounded-xl bg-[var(--muted)]" />
          ))}
        </div>
      ) : mistakes.length === 0 ? (
        <EmptyState
          title={t("No mistakes yet")}
          description={t("Capture a page to get started.")}
        />
      ) : (
        <>
          {/* 生成新课件：错题来源 = 错题本（MistakeStore） */}
          <section className="rounded-xl border border-[var(--border)] p-4">
            <p className="mb-3 text-[12px] text-[var(--muted-foreground)]">
              {t("Pick a mistake from your mistake notebook — narration uses the AgentPlan voice.")}
            </p>
            {mistakes.map((m) => {
              const on = m.id === selectedId;
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setSelectedId(on ? "" : m.id)}
                  className={`mb-1.5 flex w-full flex-col gap-2 rounded-xl border p-3.5 text-left transition-colors ${
                    on
                      ? "border-[var(--primary)] bg-[var(--primary)]/5"
                      : "border-[var(--border)] hover:border-[var(--primary)]/60"
                  }`}
                >
                  <span className="flex items-center gap-2 text-[12px] text-[var(--muted-foreground)]">
                    <span
                      className={`inline-grid size-4.5 place-items-center rounded-full border ${
                        on
                          ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                          : "border-[var(--border)]"
                      }`}
                    >
                      {on ? "✓" : ""}
                    </span>
                    <span className="line-clamp-2 text-[13.5px] leading-relaxed text-[var(--foreground)]">
                      <RichInlineMarkdown content={m.question_text} />
                    </span>
                    {m.structure_title ? (
                      <span className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11px] text-[var(--primary)]">
                        {m.structure_title}
                      </span>
                    ) : null}
                  </span>
                </button>
              );
            })}
          </section>

          {/* 生成 */}
          <section className="flex flex-col gap-3 rounded-xl border border-[var(--border)] p-4">
            <h2 className="text-[14px] font-medium">{t("2. Generate the lesson")}</h2>
            <p className="text-[12px] text-[var(--muted-foreground)]">
              {t(
                "Generation runs in the chat: the lesson writer drafts the scenes, the frame checker validates them, and narration is added automatically.",
              )}
            </p>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={t("Anything the lesson should focus on? (optional)")}
              className="min-h-[64px] w-full resize-y rounded-lg border border-[var(--border)] bg-[var(--background)] p-2.5 text-[13px] outline-none focus:border-[var(--primary)]"
            />
            <button
              type="button"
              disabled={!selected}
              onClick={() => {
                if (!selected) return;
                setPendingPromptPayload({
                  text: lessonPrompt(selected),
                  capability: "video_lesson",
                  // 题目在手上，不挂联网/执行工具（与 solves 其他入口一致）。
                  tools: [],
                });
                router.push("/chat");
              }}
              className="inline-flex h-9 items-center justify-center gap-1.5 self-start rounded-lg bg-[var(--primary)] px-4 text-[13px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-40"
            >
              <Clapperboard size={15} strokeWidth={1.9} />
              {t("Generate video lesson")}
            </button>
          </section>
        </>
      )}
    </div>
  );
}
