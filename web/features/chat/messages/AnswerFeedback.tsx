"use client";
/**
 * 讲解反馈（2026-11-19，LinkTutor 种子期）。
 *
 * 学生只需点一下：讲得对 / 讲错了 / 没看懂。反馈写本地 JSONL，
 * 不上传；用于每周人工抽检和 prompt 迭代。刷新后保留本机选择。
 */

import { useEffect, useState } from "react";
import { HelpCircle, MessageSquareText, ThumbsDown, ThumbsUp, type LucideIcon } from "lucide-react";
import { submitAnswerFeedback, type AnswerFeedbackVerdict } from "@/lib/homework-api";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { logSeedEvent } from "@/lib/seed-log";
import { COMPOSER_PREFILL_EVENT } from "@/components/common/AnswerStepRail";
import { teachBackPrompt } from "@/lib/teach-back";
import Tooltip from "@/shared/ui/Tooltip";

interface Props {
  sessionId?: string | null;
  messageId?: string | number | null;
  turnId?: string | null;
  capability?: string | null;
  question?: string;
  answer?: string;
}

const OPTIONS: Array<{
  verdict: AnswerFeedbackVerdict;
  label: string;
  icon: LucideIcon;
  tone: string;
}> = [
  { verdict: "correct", label: "讲得对", icon: ThumbsUp, tone: "emerald" },
  { verdict: "wrong", label: "讲错了", icon: ThumbsDown, tone: "red" },
  { verdict: "confused", label: "没看懂", icon: HelpCircle, tone: "amber" },
];

export function AnswerFeedback({
  sessionId,
  messageId,
  turnId,
  capability,
  question,
  answer,
}: Props) {
  const [choice, setChoice] = useState<AnswerFeedbackVerdict | null>(null);
  const [state, setState] = useState<"idle" | "sending" | "done" | "error">("idle");
  const [addedToMistakes, setAddedToMistakes] = useState(false);
  const storageKey =
    messageId != null && String(messageId)
      ? `linkey.answer-feedback.${sessionId || "draft"}.${messageId}`
      : "";

  useEffect(() => {
    if (!storageKey) return;
    try {
      const saved = window.localStorage.getItem(storageKey);
      if (saved === "correct" || saved === "wrong" || saved === "confused") {
        setChoice(saved);
        setState("done");
      }
    } catch {
      /* localStorage 不可用不影响反馈 */
    }
  }, [storageKey]);

  const submit = async (verdict: AnswerFeedbackVerdict) => {
    if (state === "sending" || state === "done") return;
    setChoice(verdict);
    setState("sending");
    try {
      const res = await submitAnswerFeedback({
        verdict,
        child_id: getActiveChildId(),
        session_id: sessionId ?? null,
        message_id: messageId == null ? null : String(messageId),
        turn_id: turnId ?? null,
        capability: capability ?? null,
        question: (question || "").slice(0, 1200),
        answer: (answer || "").slice(0, 1200),
      });
      if (!res.ok) throw new Error(res.error || "feedback failed");
      setAddedToMistakes(Boolean(res.mistake_id));
      if (storageKey) {
        try {
          window.localStorage.setItem(storageKey, verdict);
        } catch {
          /* ignore */
        }
      }
      logSeedEvent("answer_feedback", {
        verdict,
        capability: capability ?? undefined,
        message_id: messageId == null ? undefined : String(messageId),
        mistake_id: res.mistake_id ?? undefined,
      });
      setState("done");
    } catch {
      setChoice(null);
      setState("error");
    }
  };

  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11.5px] text-[var(--muted-foreground)]">
      <span className="mr-0.5">讲解反馈</span>
      {OPTIONS.map((option) => {
        const Icon = option.icon;
        const active = choice === option.verdict;
        return (
          <button
            key={option.verdict}
            type="button"
            disabled={state === "sending" || state === "done"}
            onClick={() => void submit(option.verdict)}
            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 transition-colors ${
              active
                ? option.tone === "emerald"
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
                  : option.tone === "red"
                    ? "border-red-500/40 bg-red-500/10 text-red-700 dark:text-red-400"
                    : "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-400"
                : "border-[var(--border)] hover:border-[var(--muted-foreground)]/40 hover:text-[var(--foreground)]"
            } disabled:cursor-default`}
          >
            <Icon size={11.5} strokeWidth={1.9} />
            {option.label}
          </button>
        );
      })}
      {question?.trim() ? (
        <Tooltip label="把讲解交给孩子复述，检查是不是真懂" side="top">
          <button
            type="button"
            onClick={() =>
              window.dispatchEvent(
                new CustomEvent(COMPOSER_PREFILL_EVENT, {
                  detail: teachBackPrompt(question),
                }),
              )
            }
            className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] px-2 py-0.5 transition-colors hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
          >
            <MessageSquareText size={11.5} strokeWidth={1.9} />
            复述练习
          </button>
        </Tooltip>
      ) : null}
      {state === "done" ? (
        <span className="text-emerald-600 dark:text-emerald-400">
          {addedToMistakes ? "已记录，并收进错题本待复习" : "已记录，谢谢"}
        </span>
      ) : null}
      {state === "done" && (choice === "confused" || choice === "wrong") && (
        <button type="button" className="lt-link" onClick={() => {
          const prompt = choice === "confused"
            ? "请换一个简单的例子，先讲第一步，然后停下来让我试一试。"
            : "请从题目条件开始重新核对，指出上次讲解中可能出错的步骤。";
          window.dispatchEvent(new CustomEvent(COMPOSER_PREFILL_EVENT, {
            detail: prompt + (question?.trim() ? "\n原题：" + question.trim().slice(0, 600) : ""),
          }));
        }}>{choice === "confused" ? "换个例子讲 · 填入追问" : "请重新检查 · 填入追问"}</button>
      )}
      {state === "error" ? (
        <span className="text-[var(--destructive)]">记录失败，可再点一次</span>
      ) : null}
    </div>
  );
}
