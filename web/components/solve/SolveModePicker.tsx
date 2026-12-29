"use client";
/**
 * 统一的“解题方式”选择器（2026-12-07）。
 *
 * - grid：弹窗/画布题卡用。主按钮“讲这道题”整行，其余 2 列卡片。
 * - row：题目列表、相机读题结果用。5 个小按钮一行，窄屏自动换行。
 *
 * 图标/文案/顺序都来自 `lib/solve-modes`，各入口不再各写一套。
 */

import { ArrowRight, Clapperboard, Film, Lightbulb, MessageSquareText, Shapes } from "lucide-react";
import type { ComponentType } from "react";

import {
  SOLVE_MODES,
  type SolveModeId,
} from "@/lib/solve-modes";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";

const ICONS: Record<SolveModeId, ComponentType<{ size?: number; strokeWidth?: number; className?: string }>> = {
  deep_solve: MessageSquareText,
  guided: Lightbulb,
  math_animator: Film,
  visualize: Shapes,
  video_lesson: Clapperboard,
};

const TONES: Record<SolveModeId, string> = {
  deep_solve: "text-[var(--lt-coral)]",
  guided: "text-[var(--lt-amber)]",
  math_animator: "text-[var(--lt-indigo)]",
  visualize: "text-[var(--lt-indigo)]",
  video_lesson: "text-[var(--lt-teal)]",
};

export default function SolveModePicker({
  variant = "grid",
  modes,
  onSelect,
  disabled = false,
  className = "",
}: {
  variant?: "grid" | "row";
  /**
   * 只显示这几种（可选）。不传则沿用全应用统一的五种。
   *
   * 2026-12-10：拍题结果页曾只给三种，「画图讲」「生成视频」被藏起来，
   * 同一道题在原卷查看器里却有五种，用户以为功能被删。现已全部恢复，
   * 各入口都传 `INSTANT_SOLVE_MODES`（即全量），这个参数只留给将来
   * 真正需要裁剪的场景（例如某些能力不支持的科目）。
   */
  modes?: SolveModeId[];
  onSelect: (mode: SolveModeId) => void;
  disabled?: boolean;
  className?: string;
}) {
  const featureFlags = useFeatureFlags();
  const list = (modes ? SOLVE_MODES.filter((mode) => modes.includes(mode.id)) : SOLVE_MODES).filter(
    (mode) => mode.id !== "video_lesson" || featureFlags.problemVideoLessonUi,
  );
  const primary = list.find((mode) => mode.primary) ?? list[0];

  if (variant === "row") {
    return (
      <div className={`flex flex-wrap items-center gap-1.5 ${className}`} role="group" aria-label="解题方式">
        {list.map((mode) => {
          const Icon = ICONS[mode.id];
          const isPrimary = mode.id === primary.id;
          return (
            <button
              key={mode.id}
              type="button"
              disabled={disabled}
              onClick={() => onSelect(mode.id)}
              aria-label={`${mode.label}：${mode.description}`}
              className={
                isPrimary
                  ? "inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 text-[12px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-50"
                  : "inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]/40 hover:text-[var(--primary)] disabled:opacity-50"
              }
            >
              <Icon size={12} strokeWidth={2} />
              {mode.label}
            </button>
          );
        })}
      </div>
    );
  }

  const PrimaryIcon = ICONS[primary.id];
  const secondary = list.filter((mode) => mode.id !== primary.id);
  return (
    <div className={className}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => onSelect(primary.id)}
        className="lt-btn lt-btn-primary mt-3 !h-11 w-full justify-between !rounded-xl px-3.5 disabled:opacity-50"
      >
        <span className="flex items-center gap-2">
          <PrimaryIcon size={14} strokeWidth={2.2} />
          <span className="flex flex-col items-start leading-tight">
            <span className="text-[13px] font-semibold">{primary.label}</span>
            <span className="text-[10.5px] font-normal opacity-80">{primary.description}</span>
          </span>
        </span>
        <ArrowRight size={14} />
      </button>

      <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-2">
        {secondary.map((mode) => {
          const Icon = ICONS[mode.id];
          return (
            <button
              key={mode.id}
              type="button"
              disabled={disabled}
              onClick={() => onSelect(mode.id)}
              className="flex min-h-[62px] flex-col items-start justify-center gap-1 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2.5 text-left transition-colors hover:border-[rgba(225,91,56,0.35)] hover:bg-[rgba(225,91,56,0.05)] disabled:opacity-50"
            >
              <span className="flex items-center gap-1.5 text-[12px] font-medium text-[var(--lt-ink)]">
                <Icon size={12} strokeWidth={2} className={TONES[mode.id]} />
                {mode.label}
              </span>
              <span className="text-[10.5px] leading-snug text-[var(--lt-muted)]">{mode.description}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
