"use client";
/**
 * 课程目录侧栏（2026-12-16）：把知识点微课放回教材章节序列。
 *
 * 显示同年级同章节的知识点、每节是否有课、观看进度（只记录看过，
 * 不代表掌握），当前课高亮，可折叠章节；无课的知识点去知识点页。
 */

import { useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDashed,
  Play,
} from "lucide-react";
import type { LessonContextPayload } from "@/lib/lesson-context-api";

function fmtTime(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export default function LessonOutline({ context }: { context: LessonContextPayload }) {
  const [openMap, setOpenMap] = useState<Record<string, boolean>>({});
  const summary = context.progress_summary;
  const denominator = Math.max(0, summary.with_lesson);
  const pct = denominator > 0 ? Math.min(100, (summary.completed / denominator) * 100) : 0;

  return (
    <section>
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">
          课程目录
        </p>
        <span className="text-[10.5px] text-[var(--lt-muted)]">
          已看 {summary.completed}/{denominator}
        </span>
      </div>
      <h2 className="mt-1 text-[13px] font-semibold leading-snug">
        {[context.kp.grade, context.kp.chapter].filter(Boolean).join(" · ") || "本册课程"}
      </h2>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[var(--lt-surface-2)]">
        <div
          className="h-full rounded-full bg-[var(--lt-coral)] transition-[width] duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>
      <p className="mt-1.5 text-[10px] leading-relaxed text-[var(--lt-muted)]">
        观看进度只记录看过，不代表已经掌握；掌握度以练习和复述为准。
      </p>

      <div className="mt-3 space-y-2">
        {context.outline.map((group) => {
          const hasCurrent = group.items.some((item) => item.current);
          const open = openMap[group.chapter] ?? hasCurrent;
          const watchedCount = group.items.filter((item) => item.completed).length;
          return (
            <div
              key={group.chapter}
              className="overflow-hidden rounded-xl border border-[var(--lt-line)] bg-[var(--lt-background)]/40"
            >
              <button
                type="button"
                onClick={() =>
                  setOpenMap((prev) => ({ ...prev, [group.chapter]: !open }))
                }
                className="flex w-full items-center gap-1.5 px-2.5 py-2 text-left text-[12px] font-medium text-[var(--lt-ink)] transition-colors hover:bg-[var(--lt-surface-2)]/60"
                aria-expanded={open}
              >
                {open ? (
                  <ChevronDown size={13} className="flex-none text-[var(--lt-muted)]" />
                ) : (
                  <ChevronRight size={13} className="flex-none text-[var(--lt-muted)]" />
                )}
                <span className="min-w-0 flex-1 truncate">{group.chapter}</span>
                <span className="flex-none text-[10px] font-normal text-[var(--lt-muted)]">
                  {watchedCount > 0 ? `${watchedCount}/` : ""}
                  {group.items.length}
                </span>
              </button>

              {open ? (
                <ul className="border-t border-[var(--lt-line)] p-1.5">
                  {group.items.map((item) => {
                    const href = item.has_lesson
                      ? `/tutor/courseware/player?turn=${encodeURIComponent(item.turn_id)}`
                      : `/tutor/kp/${encodeURIComponent(item.id)}`;
                    const stateLabel = item.completed
                      ? "已看"
                      : item.watched
                        ? "看过"
                        : item.has_lesson
                          ? "讲解"
                          : "待生成";
                    return (
                      <li key={item.id}>
                        <Link
                          href={href}
                          aria-current={item.current ? "page" : undefined}
                          className={`flex items-start gap-2 rounded-lg px-2 py-1.5 transition-colors ${
                            item.current
                              ? "bg-[rgba(225,91,56,0.08)] text-[var(--lt-ink)]"
                              : "text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]/70"
                          }`}
                        >
                          <span className="mt-0.5 flex-none">
                            {item.completed ? (
                              <CheckCircle2 size={13} className="text-emerald-600" />
                            ) : item.has_lesson ? (
                              <Play
                                size={13}
                                className={item.current ? "text-[var(--lt-coral)]" : "text-[var(--lt-muted)]"}
                              />
                            ) : (
                              <CircleDashed size={13} className="text-[var(--lt-muted)]" />
                            )}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span
                              className={`line-clamp-2 text-[11.5px] leading-snug ${
                                item.current ? "font-semibold" : ""
                              }`}
                            >
                              {item.title}
                            </span>
                            <span className="mt-0.5 flex items-center gap-1.5 text-[10px] text-[var(--lt-muted)]">
                              {item.has_lesson && item.duration_s > 0 ? (
                                <span>{fmtTime(item.duration_s)}</span>
                              ) : null}
                              {!item.has_lesson ? <span>去知识点页</span> : null}
                              <span className="ml-auto flex-none">{stateLabel}</span>
                            </span>
                          </span>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              ) : null}
            </div>
          );
        })}
      </div>
    </section>
  );
}
