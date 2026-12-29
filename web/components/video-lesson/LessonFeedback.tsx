"use client";

import { useState } from "react";
import { CheckCircle2, Loader2, MessageCircleQuestion } from "lucide-react";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import {
  submitContentFeedback,
  type ContentFeedbackCategory,
} from "@/lib/k12-study-api";

const OPTIONS: Array<{ key: ContentFeedbackCategory; label: string }> = [
  { key: "wrong_content", label: "讲错了 / 答案不对" },
  { key: "unclear", label: "没听懂" },
  { key: "wrong_question", label: "题目或自检题有问题" },
  { key: "other", label: "其他" },
];

function cardIdFromTurn(turnId: string): string {
  if (turnId.startsWith("builtin_")) return turnId.slice("builtin_".length);
  if (turnId.startsWith("cloud_")) {
    const key = turnId.slice("cloud_".length);
    return key.endsWith("_standard") ? key.slice(0, -"_standard".length) : key;
  }
  return "";
}

/** 内容反馈：学生/家长一键报“讲错了/没听懂”，只落本地库供种子期运营核查。 */
export default function LessonFeedback({
  turnId,
  title = "",
}: {
  turnId: string;
  title?: string;
}) {
  const { activeProfile } = useTutorProfile();
  const childId = activeProfile?.id || "default";
  const [category, setCategory] = useState<ContentFeedbackCategory | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");

  if (!turnId) return null;

  const submit = async () => {
    if (!category || busy) return;
    setBusy(true);
    setError("");
    try {
      await submitContentFeedback({
        target_type: "video_lesson",
        target_id: turnId,
        card_id: cardIdFromTurn(turnId),
        lesson_title: title,
        category,
        message: message.trim(),
        child_id: childId,
      });
      setDone(true);
      setCategory(null);
      setMessage("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "提交失败，请稍后再试。");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="mt-3 rounded-2xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-4 py-3">
      {done ? (
        <div className="flex items-center gap-2 text-[11.5px] text-[var(--lt-teal)]">
          <CheckCircle2 size={13} />
          已收到反馈，内容老师会核查；感谢帮忙把课改准。
          <button
            type="button"
            onClick={() => setDone(false)}
            className="ml-auto text-[11px] text-[var(--lt-muted)] underline-offset-2 hover:underline"
          >
            再提一条
          </button>
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--lt-muted)]">
              <MessageCircleQuestion size={12} /> 这节课有问题？
            </span>
            {OPTIONS.map((option) => {
              const active = category === option.key;
              return (
                <button
                  key={option.key}
                  type="button"
                  onClick={() => setCategory(active ? null : option.key)}
                  className={`rounded-lg border px-2.5 py-1 text-[11px] transition-colors ${
                    active
                      ? "border-[var(--lt-coral)] bg-[rgba(225,91,56,0.08)] text-[var(--lt-coral)]"
                      : "border-[var(--lt-line)] text-[var(--lt-muted)] hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
                  }`}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
          {category ? (
            <div className="mt-2 space-y-2">
              <textarea data-voice="off"
                value={message}
                onChange={(event) => setMessage(event.target.value)}
                rows={2}
                placeholder={
                  category === "other"
                    ? "写一句具体问题（必填）"
                    : "可选：哪一幕/哪句话有问题，方便内容老师定位"
                }
                className="w-full resize-y rounded-lg border border-[var(--lt-line)] bg-[var(--lt-bg)] px-2.5 py-2 text-[12px] leading-relaxed outline-none focus:border-[var(--lt-coral)]/60"
              />
              <TutorInputAssist
                compact
                disabled={busy}
                onText={(text) => setMessage((prev) => `${prev}${prev ? "\n" : ""}${text}`)}
              />
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void submit()}
                  className="inline-flex items-center gap-1 rounded-lg bg-[var(--lt-coral)] px-3 py-1 text-[11px] font-medium text-white hover:opacity-90 disabled:opacity-50"
                >
                  {busy ? <Loader2 size={11} className="animate-spin" /> : null}
                  提交反馈
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setCategory(null);
                    setMessage("");
                    setError("");
                  }}
                  className="text-[11px] text-[var(--lt-muted)] hover:text-[var(--lt-ink-2)]"
                >
                  取消
                </button>
              </div>
            </div>
          ) : null}
          {error ? (
            <p className="mt-2 text-[11px] text-[var(--lt-coral)]">{error}</p>
          ) : null}
        </>
      )}
    </section>
  );
}
