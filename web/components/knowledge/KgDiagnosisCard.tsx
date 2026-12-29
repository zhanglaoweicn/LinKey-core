"use client";
/**
 * 本地图谱诊断卡：告诉学生「为什么卡住、先补什么、依据在哪」。
 * 只展示后端本地确定性诊断结果；不接云端、不上传学生数据。
 */

import Link from "next/link";
import { BookOpen, Compass, Loader2, Sparkles, Target } from "lucide-react";
import Tooltip from "@/shared/ui/Tooltip";
import type { KgDiagnosisResult } from "@/lib/homework-api";

interface Props {
  diagnosis: KgDiagnosisResult | null;
  loading?: boolean;
  /** 紧凑模式用于训练批改后的反馈区域内嵌展示。 */
  compact?: boolean;
}

function statusBadge(reviewed?: boolean, status?: string): { text: string; tone: string } {
  if (reviewed || status === "reviewed") {
    return { text: "已审核关系", tone: "bg-emerald-500/12 text-emerald-700" };
  }
  return { text: "待复核 · 学习顺序建议", tone: "bg-amber-500/12 text-amber-700" };
}

export default function KgDiagnosisCard({ diagnosis, loading, compact }: Props) {
  if (loading) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--popover)] px-3 py-3 text-[12px] text-[var(--muted-foreground)]">
        <Loader2 size={14} className="animate-spin" /> 正在做本地图谱诊断…
      </div>
    );
  }
  if (!diagnosis || !diagnosis.ok) return null;

  const {
    target,
    probable_causes: causes,
    gaps,
    prerequisites,
    evidence,
    actions,
    notes,
  } = diagnosis;
  const useful = Boolean(
    target || causes.length || gaps.length || evidence.length || notes.length,
  );
  if (!useful) return null;

  const prereqHints = prerequisites.filter((p) => !p.is_gap).slice(0, 3);
  const linkActions = actions.filter((a) => a.href);

  return (
    <section
      className={
        compact
          ? "mt-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3"
          : "lt-card p-4"
      }
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="grid h-8 w-8 place-items-center rounded-xl bg-[rgba(91,110,225,0.12)] text-[#5b6ee1]">
          <Compass size={15} />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="flex flex-wrap items-center gap-1.5 text-[13.5px] font-semibold">
            图谱诊断
            <span className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[9.5px] font-normal text-[var(--muted-foreground)]">
              本地 · 不上传
            </span>
          </h2>
          {target ? (
            <p className="mt-0.5 truncate text-[11px] text-[var(--muted-foreground)]">
              定位到：{target.title}
              {target.chapter ? ` · ${target.chapter}` : ""}
              {target.grade ? ` · ${target.grade}` : ""}
            </p>
          ) : (
            <p className="mt-0.5 text-[11px] text-[var(--muted-foreground)]">
              暂未在本地图谱中定位到具体知识点，先根据错因给建议。
            </p>
          )}
        </div>
      </div>

      {causes.length > 0 ? (
        <div className="mt-3 space-y-2">
          <div className="text-[11.5px] font-semibold text-[var(--foreground)]">
            可能卡在哪里
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {causes.map((cause) => (
              <div
                key={cause.code}
                className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-2.5"
              >
                <div className="flex items-center gap-1.5">
                  <Sparkles size={12} className="text-[var(--lt-coral,#e15b38)]" />
                  <span className="text-[12px] font-semibold">{cause.label}</span>
                  {cause.count > 0 ? (
                    <span className="ml-auto text-[10px] text-[var(--muted-foreground)]">
                      {cause.count} 次
                    </span>
                  ) : null}
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-[var(--muted-foreground)]">
                  {cause.detail}
                </p>
                <p className="mt-1 text-[11px] leading-relaxed text-[var(--foreground)]">
                  先这样做：{cause.hint}
                </p>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {gaps.length > 0 ? (
        <div className="mt-3 rounded-xl border border-amber-500/25 bg-amber-500/5 p-2.5">
          <div className="text-[11.5px] font-semibold text-amber-800">
            建议先补的前置
          </div>
          <div className="mt-1.5 space-y-1.5">
            {gaps.map((gap, index) => {
              const badge = statusBadge(gap.reviewed, gap.status);
              return (
                <div key={gap.id || `${gap.name}-${index}`} className="text-[11.5px] leading-relaxed">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium text-[var(--foreground)]">{gap.name}</span>
                    <span className={`rounded-full px-1.5 py-0.5 text-[9.5px] ${badge.tone}`}>
                      {badge.text}
                    </span>
                  </div>
                  <div className="text-[11px] text-[var(--muted-foreground)]">{gap.reason}</div>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}

      {prereqHints.length > 0 ? (
        <div className="mt-2.5 text-[11px] text-[var(--muted-foreground)]">
          <span className="font-medium text-[var(--foreground)]">学习顺序参考：</span>
          {prereqHints
            .map((p) => `${p.name}${p.reviewed ? "（已审核）" : "（待复核）"}`)
            .join("；")}
        </div>
      ) : null}

      {evidence.length > 0 ? (
        <div className="mt-3">
          <div className="flex items-center gap-1.5 text-[11.5px] font-semibold">
            <BookOpen size={13} /> 教材依据
          </div>
          <ul className="mt-1.5 space-y-1.5">
            {evidence.map((item, index) => (
              <li
                key={`${item.book_id || ""}-${item.section_id || ""}-${index}`}
                className="rounded-lg bg-[var(--muted)] px-2.5 py-1.5 text-[11px] leading-relaxed"
              >
                <div className="text-[var(--foreground)]">{item.label || item.book_title || item.book_id}</div>
                {item.quote ? (
                  <div className="mt-0.5 text-[var(--muted-foreground)]">“{item.quote}”</div>
                ) : null}
                {item.note ? (
                  <div className="mt-0.5 text-[10px] text-[var(--muted-foreground)]">{item.note}</div>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {linkActions.length > 0 ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {linkActions.map((action) => (
            <Tooltip key={action.id} label={action.reason || action.label} side="top">
              <Link
                href={action.href || "#"}
                className={
                  action.kind === "training" || action.kind === "prerequisite"
                    ? "inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--primary,#e15b38)] px-2.5 text-[11.5px] font-medium text-[var(--primary-foreground,#fff)] transition-transform active:scale-[0.98]"
                    : "inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-[11.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
                }
              >
                {action.kind === "training" ? <Target size={12} /> : null}
                {action.label}
              </Link>
            </Tooltip>
          ))}
        </div>
      ) : null}

      {notes.length > 0 ? (
        <div className="mt-2 space-y-0.5 text-[10.5px] leading-relaxed text-[var(--muted-foreground)]">
          {notes.map((note, index) => (
            <div key={index}>· {note}</div>
          ))}
        </div>
      ) : null}
    </section>
  );
}
