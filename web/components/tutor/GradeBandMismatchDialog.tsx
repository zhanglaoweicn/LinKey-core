"use client";
/**
 * 卷头学段与当前学习档案不一致时的提示。
 *
 * 例：在小亮（初中）档案下导入“高二化学”，识别出 senior_high；
 * 让学生选择存到哪个高中档案，或坚持留在当前档案。
 */

import { GraduationCap, Loader2, UserRound } from "lucide-react";
import type { TutorProfile } from "@/lib/tutor-profile-api";

export const BAND_LABELS: Record<string, string> = {
  senior_high: "高中",
  junior: "初中",
  primary_high: "小学",
  primary: "小学",
};

export function bandLabel(band?: string): string {
  return BAND_LABELS[band || ""] || band || "未识别";
}

export default function GradeBandMismatchDialog({
  open,
  detectedBand,
  currentProfile,
  matchingProfiles,
  busy = false,
  onStay,
  onMove,
}: {
  open: boolean;
  detectedBand: string;
  currentProfile: TutorProfile | null;
  matchingProfiles: TutorProfile[];
  busy?: boolean;
  onStay: () => void;
  onMove: (profile: TutorProfile) => void;
}) {
  if (!open) return null;
  const detected = bandLabel(detectedBand);
  const currentBand = bandLabel(currentProfile?.grade_band);
  return (
    <div className="lt-app lt-dialog-backdrop fixed inset-0 z-[95] flex items-center justify-center p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="学段与档案不一致"
        className="lt-card w-full max-w-[460px] p-5"
      >
        <div className="flex items-start gap-3">
          <span className="grid h-9 w-9 flex-none place-items-center rounded-xl bg-[rgba(225,91,56,0.12)] text-[var(--lt-coral)]">
            <GraduationCap size={17} strokeWidth={1.9} />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-[16px] font-semibold">这张卷子看起来是{detected}</h2>
            <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-muted)]">
              当前学习档案是「{currentProfile?.name || "当前档案"}」（{currentBand}）。
              存到对应的{detected}档案，之后复习和错题才会归到一起。
            </p>
          </div>
        </div>

        <div className="mt-4 space-y-2">
          {matchingProfiles.map((profile) => (
            <button
              key={profile.id}
              type="button"
              disabled={busy}
              onClick={() => onMove(profile)}
              className="flex w-full items-center gap-2 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2.5 text-left transition-colors hover:border-[var(--lt-coral)]/50 disabled:opacity-50"
            >
              <span className="grid h-7 w-7 flex-none place-items-center rounded-lg bg-[var(--lt-surface)] text-[var(--lt-coral)]">
                <UserRound size={14} strokeWidth={1.9} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[13px] font-semibold text-[var(--lt-ink)]">
                  存到「{profile.name}」（{bandLabel(profile.grade_band)}）并打开
                </span>
                <span className="mt-0.5 block text-[10.5px] text-[var(--lt-muted)]">
                  试卷和后续错题都会归到这个档案
                </span>
              </span>
              {busy ? <Loader2 size={13} className="animate-spin text-[var(--lt-muted)]" /> : null}
            </button>
          ))}
          <button
            type="button"
            disabled={busy}
            onClick={onStay}
            className="w-full rounded-xl border border-[var(--lt-line)] px-3 py-2.5 text-[12.5px] text-[var(--lt-muted)] transition-colors hover:bg-[var(--lt-surface-2)] disabled:opacity-50"
          >
            仍然保存在「{currentProfile?.name || "当前档案"}」
          </button>
        </div>

        <p className="mt-3 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
          选择“仍然保存”时，卷子归当前档案，但内容学段仍按{detected}记录，讲解不会退回{currentBand}。
        </p>
      </div>
    </div>
  );
}
