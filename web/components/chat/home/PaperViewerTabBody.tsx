"use client";
/**
 * PaperViewerTabBody — v4 右侧活动窗口的「原卷试题」tab。
 *
 * 用户设计要求：右侧活动窗口展示导入/拍摄的图片，并提供一个菜单项呈现
 * 该卷解析出的全部题目，标注已解题。数据源 = GET /homework/session/{sid}
 * （跨页合并去重 + 整页原帧），已讲指纹按卷存 localStorage——与对话里的
 * 整卷队列面板同一数据层。
 *
 * 点题目 → onSolve 在当前对话发送讲解（不新建对话、不重新拍照）。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Check,
  ExternalLink,
  Image as ImageIcon,
  Loader2,
  Maximize2,
  Send,
  X,
  XCircle,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { getPaperSolved } from "@/lib/pending-prompt";
import { buildSolvePrompt, SOLVE_MODES, type SolveModeId } from "@/lib/solve-modes";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import SolutionRecallDialog from "@/components/homework/SolutionRecallDialog";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import {
  fetchHomeworkSession,
  lookupSolutionCard,
  type HomeworkPaperProblem,
} from "@/lib/homework-api";

const LOW_CONFIDENCE = 0.7;

const PAPER_MODES = SOLVE_MODES;

export default function PaperViewerTabBody({
  paperId,
  onSolve,
}: {
  paperId: string;
  /** 第二参为解题方式（对话/思路/动画/画图/视频），第三参为干净题面 */
  onSolve?: (text: string, capability?: string, questionText?: string) => void;
}) {
  const { t } = useTranslation();
  const [problems, setProblems] = useState<HomeworkPaperProblem[] | null>(null);
  const [pages, setPages] = useState<Array<{ n: number; image: string | null }>>([]);
  const [failed, setFailed] = useState(false);
  const [solved, setSolved] = useState<string[]>(() => getPaperSolved(paperId));
  // "已讲解"标记的落库点在 ChatWorkspace 轮次结束下降沿——监听其广播事件，
  // 到达时重读 localStorage 刷新徽章（同页 localStorage 写入不触发 storage 事件）。
  useEffect(() => {
    const refresh = () => setSolved(getPaperSolved(paperId));
    window.addEventListener("linkey-paper-solved", refresh);
    return () => window.removeEventListener("linkey-paper-solved", refresh);
  }, [paperId]);
  const [skipped, setSkipped] = useState<Set<number>>(new Set());
  // 原卷页帧放大：带平移/缩放/题框点击的小画布（2026-11-18）
  const [zoomPage, setZoomPage] = useState<{ n: number; image: string } | null>(null);
  const [zoomScale, setZoomScale] = useState(1);
  const [zoomPan, setZoomPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{ sx: number; sy: number; px: number; py: number } | null>(null);
  const openZoom = useCallback((n: number, image: string) => {
    setZoomPage({ n, image });
    setZoomScale(1);
    setZoomPan({ x: 0, y: 0 });
  }, []);
  // 解题方式：题头五段切换，作用于每行的发送按钮；顺序和文案全应用统一。
  const [mode, setMode] = useState<SolveModeId>("deep_solve");
  const featureFlags = useFeatureFlags();
  const paperModes = useMemo(
    () =>
      PAPER_MODES.filter(
        (item) => item.id !== "video_lesson" || featureFlags.problemVideoLessonUi,
      ),
    [featureFlags.problemVideoLessonUi],
  );

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetchHomeworkSession(paperId);
        if (cancelled) return;
        if (!res.ok) {
          setFailed(true);
          setProblems([]);
          return;
        }
        setProblems(res.problems ?? []);
        // 原卷页帧：详情响应带 pages[].image（整页原帧 data_url）
        const detail = await fetch(`/api/homework/session/${encodeURIComponent(paperId)}?child_id=${encodeURIComponent(getActiveChildId())}`)
          .then((r) => r.json())
          .catch(() => null);
        if (!cancelled && detail?.pages) {
          setPages(
            (detail.pages as Array<{ n?: number; image?: string | null }>).map((p, i) => ({
              n: p.n ?? i + 1,
              image: p.image ?? null,
            })),
          );
        }
      } catch {
        if (!cancelled) {
          setFailed(true);
          setProblems([]);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [paperId]);

  const solvedSet = useMemo(() => new Set(solved), [solved]);
  const [recall, setRecall] = useState<{
    question: string;
    send: () => void;
  } | null>(null);

  const solve = useCallback(
    async (index: number) => {
      const problem = problems?.[index];
      if (!problem || !onSolve) return;
      const prompt = buildSolvePrompt(mode, { text: problem.text });
      const send = () => {
        // "已讲解"标记改由 ChatWorkspace 轮次结束下降沿统一写入（发起时写会让
        // turn 失败也显示已讲，真机 2026-11-15 三次实锤）。本地只做乐观 UI，
        // 持久标记待 linkey-paper-solved 事件到达后随全量刷新生效。
        setSolved((prev) => (prev.includes(problem.text) ? prev : [...prev, problem.text]));
        onSolve(prompt, mode, problem.text);
      };
      // 整卷/纸面入口同样先查解题记录：同一道题重拍或重新导入时不要重解。
      try {
        const hit = await lookupSolutionCard({
          question_text: problem.text,
          child_id: getActiveChildId(),
        });
        if (hit.ok && hit.card) {
          setRecall({ question: problem.text, send });
          return;
        }
      } catch {
        // 查询失败直接进入正常讲解
      }
      send();
    },
    [onSolve, problems, mode],
  );

  if (problems === null) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[12px] text-[var(--muted-foreground)]">
        <Loader2 size={14} className="animate-spin" />
        {t("Loading…")}
      </div>
    );
  }
  if (failed || problems.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-1.5 p-4 text-center text-[12px] text-[var(--muted-foreground)]">
        <ImageIcon size={18} strokeWidth={1.6} />
        {failed ? t("Paper archive unavailable or expired.") : t("No problems in this paper yet.")}
      </div>
    );
  }

  const solvedCount = problems.filter((p) => solvedSet.has(p.text)).length;

  return (
    <>
    <div className="flex h-full flex-col">
      {/* 原卷页帧（v4：右侧窗口顶部显示导入/拍摄的图片） */}
      {pages.length > 0 ? (
        <div className="flex gap-2 overflow-x-auto border-b border-[var(--border)] p-2.5">
          {pages.map((p) =>
            p.image ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                key={p.n}
                src={p.image}
                alt={t("Captured page")}
                onClick={() => openZoom(p.n, p.image!)}
                className="h-28 w-20 shrink-0 cursor-zoom-in rounded-md border border-[var(--border)] object-cover transition-[border-color] hover:border-[var(--primary)]"
              />
            ) : null,
          )}
        </div>
      ) : null}
      {/* 解题方式切换（全应用统一；视频开关关闭时隐藏“视频”） */}
      <div
        className="grid gap-0.5 border-b border-[var(--border)] px-2 py-1.5"
        style={{ gridTemplateColumns: `repeat(${Math.max(1, paperModes.length)}, minmax(0, 1fr))` }}
      >
        {paperModes.map((m) => (
          <button
            key={m.id}
            type="button"
            title={m.description}
            onClick={() => setMode(m.id)}
            className={`rounded-lg px-1 py-1 text-[10px] transition-colors ${
              mode === m.id
                ? "bg-[var(--primary)]/12 font-medium text-[var(--primary)]"
                : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]/55"
            }`}
          >
            {m.label}
          </button>
        ))}
      </div>
      {/* 计数条 */}
      <div className="flex items-center gap-2 px-3 py-2 text-[11.5px] text-[var(--muted-foreground)]">
        <span className="font-medium text-[var(--foreground)]">{t("Problems from this paper")}</span>
        <span className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[10.5px]">
          {t("Explained {{solved}}/{{total}}", { solved: solvedCount, total: problems.length })}
        </span>
      </div>
      {/* 题目列表 */}
      <div className="min-h-0 flex-1 overflow-y-auto px-2.5 pb-2.5">
        {problems.map((problem, i) => {
          const isSolved = solvedSet.has(problem.text);
          const isSkipped = skipped.has(i);
          const lowConf =
            typeof problem.confidence === "number" && problem.confidence < LOW_CONFIDENCE;
          // 老师批改卷：判错的题红色高亮 + 错题标签（红叉=现成的错题清单）
          const teacherWrong = problem.teacher_verdict === "incorrect";
          return (
            <div
              key={i}
              className={`mb-1 rounded-lg px-2.5 py-2 border ${
                isSkipped
                  ? "opacity-45 border-transparent"
                  : teacherWrong
                    ? "border-red-500/50 bg-red-500/[0.07]"
                    : isSolved
                      ? "border-transparent bg-[var(--muted)]/40"
                      : "border-transparent hover:bg-[var(--muted)]/55"
              }`}
            >
              <div className="flex items-start gap-2">
                <span
                  className={`mt-0.5 inline-grid size-5 shrink-0 place-items-center rounded-full text-[9.5px] font-bold ${
                    isSolved
                      ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : teacherWrong
                        ? "bg-red-500 text-white"
                        : "bg-[var(--muted)] text-[var(--muted-foreground)]"
                  }`}
                >
                  {isSolved ? <Check size={11} strokeWidth={2.4} /> : i + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <div
                    className={`line-clamp-3 text-[12px] leading-snug ${
                      isSolved ? "text-[var(--muted-foreground)]" : "text-[var(--foreground)]"
                    }`}
                  >
                    <RichInlineMarkdown content={problem.text} />
                  </div>
                  {teacherWrong ? (
                    <p className="mt-1 inline-flex items-center gap-1 rounded-full bg-red-500/15 px-1.5 py-0.5 text-[10.5px] font-medium text-red-500">
                      <XCircle size={10} strokeWidth={2} />
                      {t("Teacher marked wrong — in mistake notebook")}
                      {problem.teacher_comment ? `：${problem.teacher_comment}` : ""}
                    </p>
                  ) : null}
                  {lowConf && !isSkipped ? (
                    <p className="mt-1 inline-flex items-center gap-1 text-[10.5px] text-[#d9a441]">
                      <AlertTriangle size={10} strokeWidth={2} />
                      {t("Low confidence, the text may be incomplete")}
                    </p>
                  ) : null}
                  {isSolved ? (
                    <p className="mt-1 text-[10.5px] text-[var(--muted-foreground)]">
                      {t("Explained")}
                    </p>
                  ) : null}
                </div>
                {!isSolved && !isSkipped ? (
                  <button
                    type="button"
                    onClick={() => solve(i)}
                    title={t("Solve this one")}
                    className="inline-flex size-7 shrink-0 items-center justify-center rounded-lg bg-[var(--primary)] text-[var(--primary-foreground)] transition-transform active:scale-95"
                  >
                    <Send size={12} strokeWidth={2} />
                  </button>
                ) : isSkipped ? null : (
                  <span className="shrink-0 self-center rounded-md border border-[var(--border)] px-1.5 py-0.5 text-[10px] text-[var(--muted-foreground)]">
                    {t("Explained")}
                  </span>
                )}
              </div>
              {lowConf && !isSkipped ? (
                <button
                  type="button"
                  onClick={() => setSkipped((prev) => new Set(prev).add(i))}
                  className="ml-7 mt-1 rounded-md border border-[var(--border)] px-1.5 py-0.5 text-[10px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]"
                >
                  {t("Skip this one")}
                </button>
              ) : null}
            </div>
          );
        })}
      </div>
    </div>
    {zoomPage ? (
      <div
        role="presentation"
        onClick={() => setZoomPage(null)}
        className="fixed inset-0 z-[90] flex flex-col bg-[rgba(14,11,9,0.9)] backdrop-blur-sm"
      >
        <div
          className="flex flex-wrap items-center gap-2 px-4 py-2.5"
          onClick={(e) => e.stopPropagation()}
        >
          <span className="text-[12.5px] font-semibold text-white/90">
            {t("Original · page {{n}}", { n: zoomPage.n })}
          </span>
          {pages.length > 1 ? (
            <span className="flex gap-1">
              {pages.map((pg) => (
                <button
                  key={pg.n}
                  type="button"
                  onClick={() => {
                    if (pg.image) openZoom(pg.n, pg.image);
                  }}
                  className={`h-6 rounded-full px-2.5 text-[11px] ${
                    pg.n === zoomPage.n ? "bg-white text-[#241f1a]" : "bg-white/10 text-white/70 hover:bg-white/20"
                  }`}
                >
                  第 {pg.n} 页
                </button>
              ))}
            </span>
          ) : null}
          <span className="flex-1" />
          <button
            type="button"
            aria-label="缩小"
            onClick={() => setZoomScale((v) => Math.max(0.5, v / 1.18))}
            className="grid h-7 w-7 place-items-center rounded-md bg-white/10 text-white hover:bg-white/20"
          >
            <ZoomOut size={14} />
          </button>
          <span className="min-w-[38px] text-center text-[11px] text-white/60">{Math.round(zoomScale * 100)}%</span>
          <button
            type="button"
            aria-label="放大"
            onClick={() => setZoomScale((v) => Math.min(4, v * 1.18))}
            className="grid h-7 w-7 place-items-center rounded-md bg-white/10 text-white hover:bg-white/20"
          >
            <ZoomIn size={14} />
          </button>
          <button
            type="button"
            aria-label="适应窗口"
            onClick={() => {
              setZoomScale(1);
              setZoomPan({ x: 0, y: 0 });
            }}
            className="inline-flex h-7 items-center gap-1 rounded-md bg-white/10 px-2 text-[11px] text-white hover:bg-white/20"
          >
            <Maximize2 size={12} />
            适应
          </button>
          <Link
            href={`/tutor/canvas?sid=${encodeURIComponent(paperId)}`}
            onClick={(e) => e.stopPropagation()}
            className="inline-flex h-7 items-center gap-1 rounded-md bg-[linear-gradient(135deg,#f07d4f,#d94a2b)] px-2.5 text-[11px] font-medium text-white hover:brightness-105"
          >
            <ExternalLink size={12} />
            在画布中打开
          </Link>
          <button
            type="button"
            aria-label={t("Close")}
            onClick={() => setZoomPage(null)}
            className="grid h-7 w-7 place-items-center rounded-md bg-white/10 text-white hover:bg-white/20"
          >
            <X size={14} />
          </button>
        </div>

        <div
          className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden"
          onClick={(e) => e.stopPropagation()}
          onWheel={(e) => {
            e.preventDefault();
            setZoomScale((v) => Math.min(4, Math.max(0.5, e.deltaY < 0 ? v * 1.12 : v / 1.12)));
          }}
          onPointerDown={(e) => {
            dragRef.current = { sx: e.clientX, sy: e.clientY, px: zoomPan.x, py: zoomPan.y };
            (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
          }}
          onPointerMove={(e) => {
            const d = dragRef.current;
            if (!d) return;
            setZoomPan({ x: d.px + (e.clientX - d.sx), y: d.py + (e.clientY - d.sy) });
          }}
          onPointerUp={() => {
            dragRef.current = null;
          }}
          onPointerLeave={() => {
            dragRef.current = null;
          }}
        >
          <div
            className="relative inline-block max-h-full max-w-full origin-center"
            style={{ transform: `translate(${zoomPan.x}px, ${zoomPan.y}px) scale(${zoomScale})` }}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={zoomPage.image}
              alt={t("Captured page")}
              draggable={false}
              className="block max-h-full max-w-full select-none rounded-lg object-contain shadow-2xl"
            />
            {problems.map((p, i) => {
              if ((p.read ?? 1) !== zoomPage.n || !p.bbox) return null;
              let [x, y, w, h] = p.bbox;
              if (Math.max(Math.abs(x), Math.abs(y), Math.abs(w), Math.abs(h)) <= 1.5) {
                x *= 1000; y *= 1000; w *= 1000; h *= 1000;
              }
              return (
                <button
                  key={i}
                  type="button"
                  onPointerDown={(e) => e.stopPropagation()}
                  onClick={(e) => {
                    e.stopPropagation();
                    setZoomPage(null);
                    solve(i);
                  }}
                  title="点这道题讲解"
                  className="group absolute rounded border-2 border-[#e15b38]/75 bg-[#e15b38]/10 transition-colors hover:border-[#e15b38] hover:bg-[#e15b38]/20"
                  style={{
                    left: `${Math.max(0, x / 10)}%`,
                    top: `${Math.max(0, y / 10)}%`,
                    width: `${Math.min(100, w / 10)}%`,
                    height: `${Math.min(100, h / 10)}%`,
                  }}
                >
                  <span className="absolute -left-1.5 -top-2.5 grid h-5 min-w-5 place-items-center rounded-full bg-[#e15b38] px-1 text-[10px] font-semibold text-white shadow">
                    {i + 1}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
        <div className="pb-3 text-center text-[11px] text-white/45">
          拖动平移 · 滚轮缩放 · 点题框直接讲这道题
        </div>
      </div>
    ) : null}
    <SolutionRecallDialog
      open={Boolean(recall)}
      questionText={recall?.question || ""}
      childId={getActiveChildId()}
      onClose={() => setRecall(null)}
      onRetry={() => {
        const pending = recall;
        setRecall(null);
        pending?.send();
      }}
    />
    </>
  );
}
