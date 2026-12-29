"use client";
/**
 * PageProblemsPanel — v4 整卷队列：一份试卷的所有题目在对话里排队续解。
 *
 * 数据权威源：后端 GET /homework/session/{sid}（跨页读题合并去重、TTL 内
 * 持久）。"当前整卷"记在 localStorage（setActivePaper）——拍题页讲解交接时
 * 写入；导航、刷新、重进对话都不丢，翻页读题后队列自动长大（整卷级，
 * 不是单页级）。已讲指纹按整卷分键存 localStorage，跨刷新累计。
 *
 * v4 设计要点（对齐 prototype/linkey-demo-v4.html）：
 * - 同一会话内切题：点题目直接发送讲解请求（不新建对话、不重新拍照）
 * - 解下一题：自动跳到第一道未讲未跳过的题，整卷顺序推进
 * - 低置信不静默猜：confidence < 0.7 的题显式警示，可跳过
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, ChevronRight, ListOrdered, Loader2, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import {
  clearActivePaper,
  getActivePaper,
  getPaperSolved,
} from "@/lib/pending-prompt";
import { fetchHomeworkSession, type HomeworkPaperProblem } from "@/lib/homework-api";

const LOW_CONFIDENCE = 0.7;
/** 未加载完成时的稳定空数组：`rows ?? []` 每次渲染都是新引用，会让下游 memo 失效。 */
const NO_ROWS: PaperRow[] = [];

interface PaperRow {
  text: string;
  confidence?: number | null;
  read?: number;
}

export default function PageProblemsPanel({
  onSolve,
}: {
  /** 在当前会话直接发送讲解请求（handleSend），不只 prefill */
  onSolve: (text: string) => void;
}) {
  const { t } = useTranslation();
  const [paperId, setPaperId] = useState<string>(() => getActivePaper());
  const [rows, setRows] = useState<PaperRow[] | null>(null);
  const [solved, setSolved] = useState<string[]>(() => getPaperSolved(getActivePaper()));
  const [skipped, setSkipped] = useState<Set<number>>(new Set());
  const [dismissed, setDismissed] = useState(false);
  /** 读取失败按卷记：换卷后旧的失败标记自动失效，不必在 effect 里先清一次。 */
  const [failedFor, setFailedFor] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const failed = !!paperId && failedFor === paperId;

  // 整卷题目从服务端加载：翻页读题后（会话 reads 增多）重进对话即取到全卷
  useEffect(() => {
    if (!paperId) return;
    let cancelled = false;
    (async () => {
      try {
        const res = await fetchHomeworkSession(paperId);
        if (cancelled) return;
        if (!res.ok || !res.problems?.length) {
          // 会话过期/为空：属于"这份卷子没了"，清掉指向，避免面板每次进对话都空转
          clearActivePaper();
          setDismissed(true);
          setRows([]);
          return;
        }
        const mapped: PaperRow[] = res.problems
          .filter((p: HomeworkPaperProblem) => p.text)
          .map((p) => ({ text: p.text, confidence: p.confidence ?? undefined, read: p.read }));
        setRows(mapped);
        setSolved(getPaperSolved(paperId));
      } catch {
        // 网络/本地服务抖一下：不清指向（清了下次还得重新拍照读题），改成可重试
        if (!cancelled) {
          setFailedFor(paperId);
          setRows([]);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [paperId, reloadKey]);

  const solvedSet = useMemo(() => new Set(solved), [solved]);
  const problems = rows ?? NO_ROWS;
  const solvedCount = problems.filter((p) => solvedSet.has(p.text)).length;
  const nextIndex = useMemo(() => {
    for (let i = 0; i < problems.length; i++) {
      if (skipped.has(i)) continue;
      if (!solvedSet.has(problems[i].text)) return i;
    }
    return -1;
  }, [problems, skipped, solvedSet]);

  const solveIndex = useCallback(
    (index: number) => {
      const problem = problems[index];
      if (!problem || !paperId) return;
      // "已讲解"标记改由 ChatWorkspace 轮次结束下降沿统一写入（发起时写会让
      // turn 失败也显示已讲）。本地乐观 UI 同 PaperViewerTabBody。
      setSolved((prev) => (prev.includes(problem.text) ? prev : [...prev, problem.text]));
      // 带卷内序号：讲解回复与原卷题号可对上，题图仍是首条消息里的整页图
      onSolve(`${t("Explain this problem step by step:")}\n${problem.text}`);
    },
    [onSolve, problems, paperId, t],
  );

  const solveNext = useCallback(() => {
    if (nextIndex >= 0) {
      solveIndex(nextIndex);
    }
  }, [nextIndex, solveIndex]);

  if (dismissed || !paperId) return null;
  if (rows !== null && rows.length === 0) {
    // 真空卷在上游已清掉指向并收面板；走到这里只剩"读取失败"，给一次重试。
    if (!failed) return null;
    return (
      <div className="mx-auto w-full max-w-[768px] px-6 pb-2">
        <div className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--popover)] px-3 py-2 text-[11.5px] text-[var(--muted-foreground)]">
          <AlertTriangle size={13} strokeWidth={1.9} className="shrink-0 text-[var(--lt-coral)]" />
          <span className="min-w-0 flex-1">{t("Could not load the problems in this paper.")}</span>
          <button
            type="button"
            onClick={() => {
              setFailedFor(null);
              setReloadKey((k) => k + 1);
            }}
            className="rounded-md px-2 py-0.5 font-medium text-[var(--primary)] hover:bg-[var(--muted)]"
          >
            {t("Retry")}
          </button>
          <button
            type="button"
            onClick={() => {
              clearActivePaper();
              setDismissed(true);
            }}
            className="rounded p-1 transition-colors hover:text-[var(--foreground)]"
            aria-label={t("Close")}
          >
            <X size={13} strokeWidth={2} />
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-[768px] px-6 pb-2">
      <div className="rounded-xl border border-[var(--border)] bg-[var(--popover)]">
        {/* 队列头：整卷计数 + 解下一题 */}
        <div className="flex items-center gap-2 border-b border-[var(--border)] px-3 py-2">
          <ListOrdered size={13} strokeWidth={1.9} className="shrink-0 text-[var(--primary)]" />
          <p className="text-[12px] font-medium text-[var(--foreground)]">
            {t("Problems from this paper")}
          </p>
          {rows ? (
            <span className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[10.5px] text-[var(--muted-foreground)]">
              {t("Explained {{solved}}/{{total}}", { solved: solvedCount, total: problems.length })}
            </span>
          ) : (
            <Loader2 size={12} className="animate-spin text-[var(--muted-foreground)]" />
          )}
          <span className="flex-1" />
          <button
            type="button"
            onClick={solveNext}
            disabled={nextIndex < 0 || !rows}
            className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 text-[11px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-40"
          >
            {t("Next problem")}
            <ChevronRight size={12} strokeWidth={2.2} />
          </button>
          <button
            type="button"
            onClick={() => {
              clearActivePaper();
              setDismissed(true);
            }}
            className="rounded p-1 text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
            aria-label={t("Close")}
          >
            <X size={13} strokeWidth={2} />
          </button>
        </div>
        {/* 题目行：点行即讲；低置信行显式警示 */}
        <div className="flex max-h-[260px] flex-col gap-0.5 overflow-y-auto p-2">
          {problems.map((problem, i) => {
            const isSolved = solvedSet.has(problem.text);
            const isSkipped = skipped.has(i);
            const lowConf =
              typeof problem.confidence === "number" && problem.confidence < LOW_CONFIDENCE;
            return (
              <div
                key={i}
                className={`group rounded-lg px-2.5 py-1.5 transition-colors ${
                  isSkipped
                    ? "opacity-45"
                    : isSolved
                      ? "bg-[var(--muted)]/40"
                      : "hover:bg-[var(--muted)]/55"
                }`}
              >
                <div className="flex items-start gap-2">
                  <button
                    type="button"
                    disabled={isSkipped || isSolved}
                    onClick={() => solveIndex(i)}
                    className="flex min-w-0 flex-1 text-left disabled:cursor-default"
                    title={
                      isSkipped ? t("Skipped") : isSolved ? t("Explained") : t("Solve this one")
                    }
                  >
                    <span
                      className={`mr-2 mt-0.5 inline-grid size-5 shrink-0 place-items-center rounded-full text-[9.5px] font-bold ${
                        isSolved
                          ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                          : "bg-[var(--muted)] text-[var(--muted-foreground)]"
                      }`}
                    >
                      {i + 1}
                    </span>
                    <span
                      className={`line-clamp-2 block text-[12.5px] leading-snug ${
                        isSolved ? "text-[var(--muted-foreground)]" : "text-[var(--foreground)]"
                      }`}
                    >
                      <RichInlineMarkdown content={problem.text} />
                    </span>
                  </button>
                  {isSolved ? (
                    <span className="shrink-0 rounded-md border border-[var(--border)] px-1.5 py-0.5 text-[10px] text-[var(--muted-foreground)]">
                      {t("Explained")}
                    </span>
                  ) : isSkipped ? (
                    <span className="shrink-0 rounded-md border border-[var(--border)] px-1.5 py-0.5 text-[10px] text-[var(--muted-foreground)]">
                      {t("Skipped")}
                    </span>
                  ) : null}
                </div>
                {lowConf && !isSkipped ? (
                  <div className="mt-1.5 flex items-center gap-2 pl-7">
                    <span className="inline-flex items-center gap-1 text-[10.5px] text-[#d9a441]">
                      <AlertTriangle size={11} strokeWidth={2} />
                      {t("Low confidence, the text may be incomplete")}
                    </span>
                    <button
                      type="button"
                      onClick={() => setSkipped((prev) => new Set(prev).add(i))}
                      className="rounded-md border border-[var(--border)] px-1.5 py-0.5 text-[10px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]"
                    >
                      {t("Skip this one")}
                    </button>
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
