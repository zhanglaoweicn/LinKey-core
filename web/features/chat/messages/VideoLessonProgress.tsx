"use client";
/**
 * 视频课件生成进度（2026-11-20）。
 *
 * 后端 video_lesson 已经会发 stage/progress 事件，但之前只混在通用活动轨迹里。
 * 这里给课件一条明确的流水线：写代码 → 配语音 → 编译检查 → 出课件；
 * 失败时把原因和“重试”放在正文上方，不用学生翻轨迹。
 */

import { useEffect, useMemo, useState } from "react";
import { AlertCircle, Clapperboard, Loader2, RefreshCw } from "lucide-react";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { extractAnswerSteps } from "@/lib/answer-steps";
import {OpeningAudio} from "./OpeningAudio";
import BoardLesson from "@/components/video-lesson/BoardLesson";

const phases: Record<string,string> = {
  input:"识别题图", code_generation:"设计分镜", review:"核对解法",
  media:"准备配音和画面", check:"检查画面与字幕", render_output:"整理视频解题",
};
function phaseLabel(event?: StreamEvent) {
  const phase = String(event?.metadata?.phase || event?.stage || "");
  if (phase === "render_check" && !event?.metadata?.phase) return "准备视频解题";
  return Object.prototype.hasOwnProperty.call(phases,phase) ? phases[phase] : "准备讲解";
}

function eventTime(event: StreamEvent | undefined): number {
  if (!event) return Date.now();
  const raw = event.timestamp as unknown;
  if (typeof raw === "number") {
    return raw > 10_000_000_000 ? raw : raw * 1000;
  }
  const parsed = Date.parse(String(raw || ""));
  return Number.isFinite(parsed) ? parsed : Date.now();
}

function formatElapsed(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

interface Props {
  events: StreamEvent[];
  isStreaming: boolean;
  onRetry?: () => void;
}

export function VideoLessonProgress({ events, isStreaming, onRetry }: Props) {
  const progressEvents = useMemo(
    () =>
      events.filter(
        (event) =>
          event.type === "progress" &&
          event.source === "video_lesson" &&
          String(event.content || "").trim().length > 0,
      ),
    [events],
  );
  // 原始 trace 行（如 "Write lesson"）是调试信息，优先展示能力自己发的
  // 面向学生的进度文案。
  const studentFacing = progressEvents.filter((event) => {
    const text = String(event.content || "").trim();
    if (!text || /^(Write lesson|Fix lesson)/i.test(text)) return false;
    return (event.metadata as { trace_layer?: string } | undefined)?.trace_layer !== "raw";
  });
  const latest = (studentFacing.length ? studentFacing : progressEvents).at(-1);
  const terminalError = useMemo(
    () =>
      [...events]
        .reverse()
        .find(
          (event) =>
            event.type === "error" &&
            Boolean((event.metadata as { turn_terminal?: boolean } | undefined)?.turn_terminal),
        ),
    [events],
  );
  const openingToken = useMemo(() => {
    for (let i=progressEvents.length-1;i>=0;i--) {
      const event=progressEvents[i];
      if(event.stage==="code_generation" || event.metadata?.first_line!=null) break;
      const token=event.metadata?.first_audio;
      if(typeof token==="string" && /^[a-f0-9]{48}$/.test(token)) return token;
    }
    return "";
  },[progressEvents]);
  const opening = useMemo(() => {
    for (let n=progressEvents.length-1; n>=0; n--) {
      const event=progressEvents[n];
      if (event.stage==="code_generation") break;
      const line=event.metadata?.first_line;
      if (typeof line==="string") return line.slice(0,140);
    }
    return "";
  }, [progressEvents]);
  const [now, setNow] = useState(() => Date.now());

  // 秒出板书页（2026-12-01）：后端先用轻量解题产「答案 + 编号步骤」，以
  // stage="board" 的 content 事件发出。这里解析出步骤，在进度条上方渲染板书，
  // 让学生 <2s 就有东西可看，动画在后台继续跑。
  const boardEvent = useMemo(
    () =>
      [...events]
        .reverse()
        .find((event) => event.type === "content" && event.source === "video_lesson" && event.stage === "board"),
    [events],
  );
  const board = useMemo(() => {
    if (!boardEvent) return null;
    const question = String(
      (boardEvent.metadata as Record<string, unknown> | undefined)?.question ?? "",
    ).trim();
    const steps = extractAnswerSteps(String(boardEvent.content ?? ""));
    if (steps.length < 2) return null;
    return { question, steps };
  }, [boardEvent]);

  useEffect(() => {
    if (!isStreaming) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [isStreaming]);

  if (!isStreaming && !terminalError) return null;


  const started = eventTime(progressEvents[0] ?? events[0]);
  const elapsed = formatElapsed((now - started) / 1000);

  if (terminalError) {
    return (
      <div className="mb-3 w-full rounded-xl border border-[var(--destructive)]/35 bg-[var(--destructive)]/[0.06] px-3.5 py-3">
        <div className="flex items-center gap-2 text-[13px] font-semibold text-[var(--destructive)]">
          <AlertCircle size={15} />
          视频解题生成失败
        </div>
        <p className="mt-1.5 text-[12px] leading-relaxed text-[var(--foreground)]">
          {String(terminalError.content || "").slice(0, 500) ||
            "生成过程被中断，可以重试，或改用「画图解题」先看思路。"}
        </p>
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          {onRetry ? (
            <button
              type="button"
              onClick={onRetry}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--destructive)] px-3 py-1.5 text-[11.5px] font-medium text-white transition hover:opacity-90"
            >
              <RefreshCw size={12} />
              重试生成
            </button>
          ) : null}
          <span className="text-[10.5px] text-[var(--muted-foreground)]">
            也可以点「画图解题」，先看关键步骤。
          </span>
        </div>
      </div>
    );
  }

  return (
    <>
      {isStreaming && !terminalError && openingToken && <OpeningAudio key={openingToken} token={openingToken}/>}
      {board ? (
        <BoardLesson
          question={board.question}
          steps={board.steps}
          title={boardEvent?.metadata?.reuse === "verified_text" ? "已核验板书 · 视频解题准备中" : "板书讲解 · 视频解题准备中"}
        />
      ) : opening ? (
        <section aria-label="首幕讲稿预览" className="mb-3 rounded-xl border border-[var(--border)] p-4">
          <strong className="text-sm">先读第一幕</strong>
          <p className="mt-2 leading-relaxed">{opening}</p>
          <small>讲稿预览，完整画面和配音仍在准备中。</small>
        </section>
      ) : null}
      <div className="mb-3 w-full rounded-xl border border-[var(--border)] bg-[var(--muted)]/[0.35] px-3.5 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <Clapperboard size={14} className="text-[var(--primary)]" />
          <span className="text-[12.5px] font-semibold text-[var(--foreground)]">
            正在准备视频解题
          </span>
          <span className="text-[10.5px] text-[var(--muted-foreground)]">
            已用 {elapsed}
          </span>
          <span className="ml-auto inline-flex items-center gap-1 text-[10.5px] text-[var(--muted-foreground)]">
            <Loader2 size={11} className="animate-spin" />
            {phaseLabel(latest)}
          </span>
        </div>

      <p role="status" className="mt-2 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
        {String(latest?.content || "正在准备视频解题…")
          .replace(/^Write scene spec$/, "正在把解题步骤编排成分镜…")
          .replace(/^Fix scene spec \(attempt (\d+)\)$/, "正在检查画面与讲解是否一致（第 $1 轮）…")}
      </p>
      <p className="mt-1.5 text-[10.5px] text-[var(--muted-foreground)]">
        可以切到别的页面，回来还能看到进度；失败时会给出原因和重试。
      </p>
      </div>
    </>
  );
}
