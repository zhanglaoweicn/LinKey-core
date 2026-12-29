"use client";
/**
 * 板书讲解页（2026-12-01 视频课件提速 A 方案）。
 *
 * 视频课件的「秒出层」：点击「生成视频讲解」后，先用已解出的步骤
 * （step 协议）渲染成一页静态板书，让用户 <2s 内就有东西可看；
 * 完整动画课件在后台继续生成，完成后由上层无缝升级成播放器。
 *
 * 纯静态、零 Remotion、零网络：只渲染题干 + 步骤（标题 + 每步讲解）。
 * 没有步骤数据时不渲染（上层应回落现有进度条）。
 */

import { Clapperboard, ListOrdered } from "lucide-react";
import type { AnswerStep } from "@/lib/answer-steps";

export default function BoardLesson({
  question,
  steps,
  title,
}: {
  question: string;
  steps: AnswerStep[];
  title?: string;
}) {
  if (steps.length < 2) return null;

  return (
    <div className="mb-3 space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--card)]/70 p-3">
      <div className="flex items-center gap-2 text-[12px] font-medium text-[var(--foreground)]">
        <Clapperboard size={14} className="shrink-0" />
        <span className="truncate">
          {title || "板书讲解"}
        </span>
        <span className="ml-auto inline-flex items-center gap-1 rounded-full border border-[var(--border)] px-2 py-0.5 text-[10.5px] text-[var(--muted-foreground)]">
          <ListOrdered size={11} />
          {steps.length} 步
        </span>
      </div>

      {question.trim() ? (
        <p className="rounded-xl bg-[var(--muted)]/[0.35] px-3.5 py-2.5 text-[13px] leading-relaxed text-[var(--foreground)]">
          {question}
        </p>
      ) : null}

      <ol className="space-y-2">
        {steps.map((step) => (
          <li
            key={step.index}
            className="flex gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--background)]/60 px-3 py-2.5"
          >
            <span className="mt-0.5 inline-grid h-5 w-5 shrink-0 place-items-center rounded-full bg-[var(--primary)]/10 text-[11px] font-semibold text-[var(--primary)]">
              {step.index}
            </span>
            <div className="min-w-0 space-y-0.5">
              <p className="text-[12.5px] font-semibold leading-snug text-[var(--foreground)]">
                {step.title}
              </p>
              {step.text && step.text !== step.title ? (
                <p className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
                  {step.text}
                </p>
              ) : null}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
