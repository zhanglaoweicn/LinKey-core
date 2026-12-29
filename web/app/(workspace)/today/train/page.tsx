"use client";
/**
 * /today/train — 今日训练(错题复习闯关)。
 *
 * 数据源:GET /api/homework/mistakes?due_only=true(到期错题,复习调度的
 * 权威队列)。逐题作答 → POST /api/homework/grade(review_of 命中
 * record_review_result,推进 SpacedRepetitionScheduler:答对连 3 次毕业
 * 出队,答错缩短间隔回队列)。correct_answer 不下发(防抄),只反馈
 * 对/不对与讲解。
 */

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useTranslation } from "react-i18next";
import { ArrowRight, Check, Loader2, X } from "lucide-react";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import KgDiagnosisCard from "@/components/knowledge/KgDiagnosisCard";
import {
  gradeMistakeReview,
  listTrainingQueue,
  mistakeSnapshotUrl,
  type MistakeEntry,
  type MistakeReviewVerdict,
} from "@/lib/homework-api";

export default function TodayTrainPage() {
  const { t } = useTranslation();
  const [loading, setLoading] = useState(true);
  const [queue, setQueue] = useState<MistakeEntry[]>([]);
  const [idx, setIdx] = useState(0);
  const [answer, setAnswer] = useState("");
  const [grading, setGrading] = useState(false);
  const [error, setError] = useState("");
  const [verdict, setVerdict] = useState<MistakeReviewVerdict | null>(null);
  const [stats, setStats] = useState({ total: 0, correct: 0, graduated: 0 });

  useEffect(() => {
    let alive = true;
    listTrainingQueue().then((due) => {
      if (!alive) return;
      setQueue(due);
      setStats({ total: due.length, correct: 0, graduated: 0 });
      setLoading(false);
    });
    return () => {
      alive = false;
    };
  }, []);

  const current = queue[idx];

  const submit = useCallback(async () => {
    if (!current || !answer.trim() || grading) return;
    setGrading(true);
    setError("");
    try {
      const verdict = await gradeMistakeReview({
        question_text: current.question_text,
        question_latex: current.question_latex,
        child_answer: answer.trim(),
        review_of: current.id,
        subject: current.subject,
      });
      if (!verdict.ok) {
        setError(verdict.error || "批改失败,请重试");
        return;
      }
      setVerdict(verdict);
      setStats((s) => ({
        ...s,
        correct: s.correct + (verdict.correct === true ? 1 : 0),
        graduated: s.graduated + (verdict.mastered ? 1 : 0),
      }));
    } catch {
      setError("网络异常,请重试");
    } finally {
      setGrading(false);
    }
  }, [answer, current, grading]);

  if (loading) {
    return (
      <div className="mx-auto flex w-full max-w-[680px] flex-col gap-4 p-6">
        <div className="flex items-center justify-center gap-2 rounded-xl border border-[var(--border)] p-10 text-[13px] text-[var(--muted-foreground)]">
          <Loader2 size={16} className="animate-spin" />
          正在准备今日训练…
        </div>
      </div>
    );
  }

  if (!queue.length) {
    return (
      <div className="mx-auto flex w-full max-w-[680px] flex-col gap-4 p-6">
        <div className="flex flex-col items-center gap-4 rounded-xl border border-[var(--border)] p-10 text-center">
          <Check size={28} className="text-[var(--primary)]" />
          <p className="text-[15px] font-medium">今天没有到期的复习,全部赶上了。</p>
          <Link
            href="/today"
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 text-[13px] font-medium text-[var(--primary-foreground)]"
          >
            返回今日
          </Link>
        </div>
      </div>
    );
  }

  if (verdict && idx >= queue.length) {
    return (
      <div className="mx-auto flex w-full max-w-[680px] flex-col gap-4 p-6">
        <div className="flex flex-col items-center gap-3 rounded-xl border border-[var(--border)] p-10 text-center">
          <Check size={28} className="text-[var(--primary)]" />
          <p className="text-[15px] font-medium">今日训练完成。</p>
          <p className="text-[13px] text-[var(--muted-foreground)]">
            共 {stats.total} 题 · 答对 {stats.correct} 题
            {stats.graduated > 0 ? ` · ${stats.graduated} 题连续答对,已出队` : ""}
          </p>
          <Link
            href="/today"
            className="mt-1 inline-flex h-9 items-center rounded-lg bg-[var(--primary)] px-4 text-[13px] font-medium text-[var(--primary-foreground)]"
          >
            返回今日
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto flex w-full max-w-[680px] flex-col gap-4 p-6">
      <header className="flex items-center justify-between">
        <h1 className="text-[18px] font-semibold">今日训练</h1>
        <span className="text-[12px] text-[var(--muted-foreground)]">
          第 {Math.min(idx + 1, queue.length)} / {queue.length} 题
        </span>
      </header>

      <div className="rounded-xl border border-[var(--border)] bg-[var(--popover)] p-5">
        {current ? (
          <>
            <div className="flex items-center gap-2">
              {current.subject ? (
                <span className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11px] text-[var(--primary)]">
                  {current.subject}
                </span>
              ) : null}
              {current.structure_title ? (
                <span className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[11px] text-[var(--muted-foreground)]">
                  {current.structure_title}
                </span>
              ) : null}
            </div>
            <div className="mt-3 text-[14px] leading-relaxed text-[var(--foreground)]">
              <RichInlineMarkdown content={current.question_latex || current.question_text} />
            </div>
            {Object.keys(current.options ?? {}).length ? (
              <ol className="mt-2 space-y-1 text-[13.5px] text-[var(--muted-foreground)]">
                {Object.entries(current.options ?? {}).map(([letter, body]) => (
                  <li key={letter}>
                    <span className="font-semibold text-[var(--foreground)]">{letter}.</span>{" "}
                    <RichInlineMarkdown content={body} />
                  </li>
                ))}
              </ol>
            ) : null}
            {current.snapshot_path ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={mistakeSnapshotUrl(current.id)}
                alt={t("Mistake snapshot")}
                className="mt-3 max-h-48 w-fit rounded-lg border border-[var(--border)]"
              />
            ) : null}

            {verdict ? (
              <div className="mt-4 flex flex-col gap-3">
                <div
                  className={`flex items-center gap-2 rounded-lg px-3 py-2.5 text-[13.5px] font-medium ${
                    verdict.correct === true
                      ? "bg-emerald-500/12 text-emerald-600"
                      : "bg-amber-500/12 text-amber-600"
                  }`}
                >
                  {verdict.correct === true ? (
                    <>
                      <Check size={16} /> 答对了。
                    </>
                  ) : (
                    <>
                      <X size={16} /> 这次不对——把讲解里的思路过一遍,再往下走。
                    </>
                  )}
                </div>
                {verdict.explanation ? (
                  <div className="rounded-lg bg-[var(--muted)] px-3 py-2.5 text-[13px] leading-relaxed text-[var(--muted-foreground)]">
                    <RichInlineMarkdown content={verdict.explanation} />
                  </div>
                ) : null}
                {verdict.correct !== true && verdict.diagnosis ? (
                  <KgDiagnosisCard diagnosis={verdict.diagnosis} compact />
                ) : null}
                {verdict.mastered ? (
                  <div className="text-[12.5px] text-emerald-600">
                    连续答对 3 次,这道题已经出队。
                  </div>
                ) : verdict.next_review_at ? (
                  <div className="text-[12px] text-[var(--muted-foreground)]">
                    下次复习安排在{" "}
                    {new Date(verdict.next_review_at * 1000).toLocaleDateString()}
                  </div>
                ) : null}
                <button
                  type="button"
                  onClick={() => {
                    setVerdict(null);
                    setAnswer("");
                    setIdx((i) => i + 1);
                  }}
                  className="inline-flex h-10 items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 text-[13.5px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-[0.98]"
                >
                  {idx + 1 >= queue.length ? "完成训练" : "下一题"}
                  <ArrowRight size={14} />
                </button>
              </div>
            ) : (
              <div className="mt-4 flex flex-col gap-3">
                <textarea
                  value={answer}
                  onChange={(e) => setAnswer(e.target.value)}
                  placeholder="把你的解答写在这里(包括关键步骤)"
                  rows={5}
                  className="w-full resize-y rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2.5 text-[13.5px] leading-relaxed outline-none focus:border-[var(--primary)]"
                />
                {error ? (
                  <div className="text-[12.5px] text-red-500">{error}</div>
                ) : null}
                <button
                  type="button"
                  onClick={() => void submit()}
                  disabled={grading || !answer.trim()}
                  className="inline-flex h-10 items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 text-[13.5px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-[0.98] disabled:opacity-50"
                >
                  {grading ? <Loader2 size={14} className="animate-spin" /> : null}
                  {grading ? "批改中…" : "提交批改"}
                </button>
              </div>
            )}
          </>
        ) : (
          <div className="text-[13px] text-[var(--muted-foreground)]">加载中…</div>
        )}
      </div>
    </div>
  );
}
