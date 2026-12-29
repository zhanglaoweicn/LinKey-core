"use client";

/**
 * 随堂小测（步骤 checkpoint）：把课件里的每一步变成「先想一想再继续」。
 * 题目来自 LessonSpec 的 scene.checkpoint，经 meta.json / 课件详情接口透传；
 * 选择后即时判对错并展开解释，点「回到这一步」跳到对应帧重看。
 */

import { messageFor, type CheckResult } from "./useLessonAnswers";
import { useState } from "react";
import { CheckCircle2, Lightbulb, Play, XCircle } from "lucide-react";
import { apiFetch, apiUrl } from "@/shared/api/client";

export interface LessonCheckpoint {
  scene_index?: number;
  scene?: number;
  frame?: number;
  start_s?: number;
  title?: string;
  question: string;
  options: string[];
  answer: number;
  hint?: string;
  explain?: string;
  option_feedback?: string[];
}

function letterOf(index: number): string {
  return String.fromCharCode(65 + index);
}

function fmtSec(seconds?: number): string {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export default function LessonCheckpoints({
  checkpoints,
  onJump,
  turnId = "",
  childId = "",
  gradeBand = "",
}: {
  checkpoints: LessonCheckpoint[];
  onJump: (frame: number) => void;
  turnId?: string;
  childId?: string;
  gradeBand?: string;
}) {
  const [picked, setPicked] = useState<Record<number, number>>({});
  const [hintOpen, setHintOpen] = useState<Record<number, boolean>>({});
  const [saved, setSaved] = useState<Record<number, string>>({});
  const [tried, setTried] = useState<Record<number, number>>({});
  const [hintSeen, setHintSeen] = useState<Record<number, boolean>>({});
  if (!checkpoints.length) return null;

  const choose = (index: number, cp: LessonCheckpoint, optionIndex: number) => {
    setPicked((prev) => ({ ...prev, [index]: optionIndex }));
    const count = tried[index] || 0;
    setTried(prev => ({...prev, [index]:count+1}));
    if (!turnId || count >= 2) return;
    setSaved((prev) => ({ ...prev, [index]: "saving" }));
    void apiFetch(apiUrl(`/api/homework/video-lessons/${encodeURIComponent(turnId)}/checkpoints`), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        child_id: childId || "default",
        scene_index: Number(cp.scene_index ?? index),
        selected: optionIndex,
        grade_band: gradeBand, retry:count > 0,
        hint_used: Boolean(hintSeen[index]),
      }),
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((data: CheckResult | null) => {
        setSaved((prev) => ({ ...prev, [index]: messageFor(data) }));
      })
      .catch(() => {
        setSaved((prev) => ({ ...prev, [index]: messageFor(null) }));
      });
  };

  return (
    <section className="mt-4 rounded-2xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="text-[11px] font-semibold tracking-[0.12em] text-[var(--lt-coral)]">
            随堂小测
          </p>
          <h2 className="mt-1 text-[15px] font-semibold">讲到这一步，先想一想</h2>
        </div>
        <span className="text-[10.5px] text-[var(--lt-muted)]">
          共 {checkpoints.length} 题 · 不计入掌握度
        </span>
      </div>

      <div className="mt-3 space-y-3">
        {checkpoints.map((cp, index) => {
          const chosen = picked[index];
          const answered = typeof chosen === "number";
          const correct = chosen === cp.answer;
          const guided = answered && !correct && tried[index] === 1;
          const wrongReason =
            answered && !correct
              ? String(cp.option_feedback?.[chosen] || "").trim()
              : "";
          const step = cp.scene || (cp.scene_index ?? index) + 1;
          return (
            <div
              key={`${cp.scene_index ?? index}-${cp.question.slice(0, 12)}`}
              className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-bg)] p-3"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-full bg-[rgba(225,91,56,0.1)] px-2 py-0.5 text-[10px] font-semibold text-[var(--lt-coral)]">
                  第 {step} 步 · {fmtSec(cp.start_s)}
                </span>
                {cp.title ? (
                  <span className="min-w-0 flex-1 truncate text-[11px] text-[var(--lt-muted)]">
                    {cp.title}
                  </span>
                ) : (
                  <span className="flex-1" />
                )}
                <button
                  type="button"
                  onClick={() => onJump(Number(cp.frame) || 0)}
                  className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2 py-0.5 text-[10.5px] text-[var(--lt-muted)] transition-colors hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
                >
                  <Play size={10} fill="currentColor" /> 回到这一步
                </button>
              </div>

              <p className="mt-2 whitespace-pre-wrap text-[12.5px] font-medium leading-relaxed">
                {cp.question}
              </p>

              <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
                {cp.options.map((option, optionIndex) => {
                  const selected = chosen === optionIndex;
                  const isAnswer = !guided && optionIndex === cp.answer;
                  let tone =
                    "border-[var(--lt-line)] bg-[var(--lt-surface)] hover:border-[var(--lt-coral)]/50";
                  if (answered) {
                    if (isAnswer) {
                      tone = "border-[#2f8f5b]/55 bg-[rgba(47,143,91,0.08)]";
                    } else if (selected) {
                      tone = "border-[#c23b2e]/45 bg-[rgba(194,59,46,0.07)]";
                    } else {
                      tone = "border-[var(--lt-line)] bg-[var(--lt-surface)] opacity-70";
                    }
                  }
                  return (
                    <button
                      key={optionIndex}
                      type="button"
                      disabled={answered}
                      onClick={() => choose(index, cp, optionIndex)}
                      className={`flex items-start gap-2 rounded-lg border px-2.5 py-2 text-left text-[12px] leading-relaxed transition-colors disabled:cursor-default ${tone}`}
                    >
                      <span className="mt-0.5 grid h-4 w-4 flex-none place-items-center rounded-full border border-[var(--lt-line)] text-[9.5px] font-semibold">
                        {letterOf(optionIndex)}
                      </span>
                      <span className="min-w-0 flex-1">{option}</span>
                      {answered && isAnswer ? (
                        <CheckCircle2 size={14} className="mt-0.5 flex-none text-[#2f8f5b]" />
                      ) : null}
                      {answered && selected && !isAnswer ? (
                        <XCircle size={14} className="mt-0.5 flex-none text-[#c23b2e]" />
                      ) : null}
                    </button>
                  );
                })}
              </div>

              <div className="mt-2 flex flex-wrap items-center gap-2">
                {cp.hint && !answered ? (
                  <button
                    type="button"
                    onClick={() => {
                      setHintSeen(prev => ({...prev, [index]:true}));
                      setHintOpen((prev) => ({ ...prev, [index]: !prev[index] }));
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11px] text-[var(--lt-muted)] hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
                  >
                    <Lightbulb size={11} /> {hintOpen[index] ? "收起提示" : "看提示"}
                  </button>
                ) : null}
                {guided ? (
                  <button
                    disabled={saved[index] === "saving"}
                    type="button"
                    onClick={() => {
                      setPicked((prev) => {
                        const next = { ...prev };
                        delete next[index];
                        return next;
                      });
                      setSaved((prev) => {
                        const next = { ...prev };
                        delete next[index];
                        return next;
                      });
                    }}
                    className="text-[10.5px] text-[var(--lt-muted)] hover:text-[var(--lt-coral)]"
                  >
                    再答一次
                  </button>
                ) : null}
                {saved[index] ? (
                  <span className="text-[10.5px] text-[var(--lt-muted)]" role="status">
                    {saved[index] === "saving"
                      ? "正在记录…"
                      : saved[index]}
                  </span>
                ) : null}
              </div>

              {cp.hint && hintOpen[index] && !answered ? (
                <p className="mt-2 rounded-lg bg-[rgba(221,154,46,0.08)] px-2.5 py-1.5 text-[11px] leading-relaxed text-[#8a6a24]">
                  {cp.hint}
                </p>
              ) : null}

              {answered ? (
                <div
                  role="status"
                  className={`mt-2 rounded-lg px-2.5 py-2 text-[11.5px] leading-relaxed ${
                    correct
                      ? "bg-[rgba(47,143,91,0.08)] text-[#236b44]"
                      : "bg-[rgba(194,59,46,0.07)] text-[#8d2d23]"
                  }`}
                >
                  <span className="font-semibold">
                    {correct ? "回答正确。" : guided ? "再想一想。"+(wrongReason ? "" : cp.hint || "回看这一步再试。") : `正确答案是 ${letterOf(cp.answer)}。`}
                  </span>
                  {!correct && wrongReason ? (
                    <span className="ml-1">{wrongReason}</span>
                  ) : null}
                  {!guided && cp.explain ? <span className="ml-1">{cp.explain}</span> : null}
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
    </section>
  );
}
