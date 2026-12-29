"use client";
/**
 * LinkTutor · 题目列表（2026-11-18，linktutor 分支）。
 *
 * 与「原卷画布」同源的第二种讲题视图：同一次读题、同一份会话数据，
 * 一题一行按页排开，带知识点 / 讲解状态 / 学生作答 / 老师判错。
 * 逐题过关时比画布更直接；顶部随时切回原卷看图文位置。
 */

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  BookX,
  Layers,
  Loader2,
} from "lucide-react";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import ProblemCrop from "@/components/common/ProblemCrop";
import SolveModePicker from "@/components/solve/SolveModePicker";
import { cropProblemImage } from "@/lib/problem-crop";
import {
  fetchHomeworkSession,
  listMistakes,
  problemPromptText,
  saveMistake,
  type HomeworkPaperProblem,
  type HomeworkSessionPage,
  type MistakeEntry,
} from "@/lib/homework-api";
import { startSolveInChat, INSTANT_SOLVE_MODES, type SolveModeId } from "@/lib/solve-modes";
import { cleanPaperTitle } from "@/lib/paper-title";
import { bandCn, kpText, subjectCn } from "@/lib/tutor-format";
type Filter = "all" | "open" | "solved" | "mistake";

function PaperListView() {
  const router = useRouter();
  const params = useSearchParams();
  const sid = params.get("sid") || "";
  const reviewMode = params.get("review") === "1";

  const [loading, setLoading] = useState(true);
  const [name, setName] = useState("");
  const [problems, setProblems] = useState<HomeworkPaperProblem[]>([]);
  const [pages, setPages] = useState<HomeworkSessionPage[]>([]);
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [saved, setSaved] = useState<string[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [currentKey, setCurrentKey] = useState("");
  const [toast, setToast] = useState("");
  const [loadError, setLoadError] = useState("");
  // 正在准备讲题的行 key：await cropProblemImage 期间禁用全部讲法按钮，防连点。
  const [explainingKey, setExplainingKey] = useState("");
  // 收错题防双击竞态：saveMistake 在途时直接忽略再次点击。
  const savingRef = useRef(false);

  useEffect(() => {
    let alive = true;
    setLoadError("");
    setLoading(true);
    (async () => {
      try {
        if (!sid) {
          if (alive) setLoadError("没有指定要打开的卷子。");
          return;
        }
        const detail = await fetchHomeworkSession(sid);
        if (!alive) return;
        if (!detail.ok) {
          // “0 题”和“卷子不存在”是两件事：前者可以重拍，后者要去试卷库。
          const raw = detail.error || "";
          setLoadError(
            /not found|expired/i.test(raw)
              ? "这份卷子已过期，或不属于当前学习档案。"
              : raw || "这份卷子已过期，或不属于当前学习档案。",
          );
          return;
        }
        setName(detail.name || "");
        setProblems(detail.problems ?? []);
        setPages(detail.pages ?? []);
        const list = await listMistakes().catch(() => [] as MistakeEntry[]);
        if (alive) setMistakes(list);
      } catch {
        if (alive) setLoadError("题目列表没加载出来。请重新打开试卷，如果仍然看不到题目，再重启 LinKey。");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [sid]);

  const normText = useCallback((t?: string) => (t || "").replace(/\s+/g, "").replace(/\$/g, ""), []);

  const mistakeMap = useMemo(() => {
    const map = new Map<string, MistakeEntry>();
    for (const m of mistakes) {
      const k = normText(m.question_text).slice(0, 40);
      if (k) map.set(k, m);
    }
    return map;
  }, [mistakes, normText]);

  const mistakeFor = useCallback(
    (p: HomeworkPaperProblem) => mistakeMap.get(normText(p.text).slice(0, 40)),
    [mistakeMap, normText],
  );

  /** 错题状态是独立一轴：已讲也可能仍在错题本里，不能互相覆盖。 */
  const mistakeStateFor = useCallback(
    (p: HomeworkPaperProblem, key: string) => {
      const m = mistakeFor(p);
      // 刚收进错题本的题本地先算错题：错题列表是进页时取的，不刷新会显示"未讲"
      if (!m && !p.mistake_id && saved.includes(key)) {
        return { label: "错题", color: "#b0501e" };
      }
      if (m?.status === "resolved") return { label: "已过关", color: "#2f7a52" };
      if (m) return { label: "错题", color: "#b0501e" };
      return null;
    },
    [mistakeFor, saved],
  );

  const statusOf = useCallback(
    (p: HomeworkPaperProblem, key: string) => {
      const mistaken = mistakeStateFor(p, key);
      if (mistaken) return { key: "mistake", label: mistaken.label, color: mistaken.color };
      if (p.solved) return { key: "solved", label: "已讲", color: "#3b7a57" };
      return { key: "open", label: "未讲", color: "#6d645a" };
    },
    [mistakeStateFor],
  );

  // 考试重看错题：只看老师批改判错的题（这些题读题收尾时已自动进错题本）。
  const reviewProblems = useMemo(
    () => (reviewMode ? problems.filter((p) => p.teacher_verdict === "incorrect") : problems),
    [problems, reviewMode],
  );

  // 行键：页-题，和画布一致；有 id 时优先 id，防止重排错位
  const rows = useMemo(
    () =>
      reviewProblems.map((p, i) => ({
        p,
        page: p.read ?? 1,
        key: p.id || `${p.read ?? 1}-${i}`,
        index: i,
      })),
    [reviewProblems],
  );

  const counts = useMemo(() => {
    let open = 0;
    let solved = 0;
    let mistake = 0;
    for (const r of rows) {
      if (r.p.solved) solved += 1;
      else open += 1;
      if (mistakeStateFor(r.p, r.key)) mistake += 1;
    }
    // 讲解轴（open+solved=all）与错题轴独立；错题数可以包含已讲题。
    return { all: rows.length, open, solved, mistake };
  }, [rows, mistakeStateFor]);

  const visible = rows.filter((r) => {
    if (filter === "all") return true;
    if (filter === "solved") return Boolean(r.p.solved);
    if (filter === "open") return !r.p.solved;
    return Boolean(mistakeStateFor(r.p, r.key));
  });

  const activeRowKey = rows.some((r) => r.key === currentKey)
    ? currentKey
    : rows[0]?.key || "";
  const activeRowIndex = Math.max(0, rows.findIndex((r) => r.key === activeRowKey));

  const focusProblem = useCallback((key: string) => {
    if (!key) return;
    setCurrentKey(key);
    setFilter("all");
    setExpanded((prev) => new Set(prev).add(key));
    window.setTimeout(() => {
      document.getElementById(`paper-problem-${key}`)?.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    }, 30);
  }, []);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 2000);
  }, []);

  const explain = useCallback(
    async (p: HomeworkPaperProblem, mode: SolveModeId, pageNo: number, rowKey: string) => {
      if (explainingKey) return;
      setExplainingKey(rowKey);
      try {
        // OCR 文本可能被切短（真机 q8 丢了下半题和四个结论）。讲题必须把
        // 原卷题图的裁片一起交接，模型才能看到完整题干，而不是按截断的
        // 文字去猜一道“经典原题”。
        const pageImage = pages.find((pg) => pg.n === pageNo)?.image;
        const cropped =
          !pageImage
            ? ""
            : await cropProblemImage(pageImage, p.bbox, 1400, p.figure_bbox);
        // startSolveInChat 同步跳转，跳走后无需复位；失败才把按钮放开。
        startSolveInChat(
          {
            mode,
            text: problemPromptText({ text: p.text, options: p.options }),
            imageDataUrl: cropped || undefined,
            checkImage: Boolean(pageImage && !cropped && (p.figure_bbox || /如图|见图|下图/.test(p.text || ""))),
            paperSessionId: sid,
            reviewMode,
            answerText: p.answer_text || undefined,
            teacherComment: p.teacher_comment || undefined,
          },
          (href) => router.push(href),
        );
      } catch {
        setExplainingKey("");
      }
    },
    [explainingKey, pages, reviewMode, router, sid],
  );

  const collect = useCallback(
    async (p: HomeworkPaperProblem, key: string, page: number) => {
      if (p.mistake_id || saved.includes(key)) {
        showToast("这道题已经在错题本里了");
        return;
      }
      // 双击竞态：上一次 saveMistake 还在途时直接忽略这次点击。
      if (savingRef.current) return;
      savingRef.current = true;
      try {
        const res = await saveMistake({
          question_text: p.text,
          question_latex: p.latex,
          subject: pages.find((pg) => pg.n === page)?.subject,
          grade_band: pages.find((pg) => pg.n === page)?.band,
          options: p.options,
          source_bbox: p.bbox ?? null,
          source_page_id: `${sid}:read_${page}`,
        });
        if (res.ok) {
          setSaved((prev) => [...prev, key]);
          showToast("已收进错题本（待家长确认）");
        } else {
          showToast(res.error || "保存失败，请重试");
        }
      } catch {
        showToast("保存失败，请检查本机服务后重试");
      } finally {
        savingRef.current = false;
      }
    },
    [pages, sid, saved, showToast],
  );

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
        <Loader2 size={16} className="animate-spin" /> 正在整理题目…
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <span className="lt-empty-icon"><BookX size={22} /></span>
          <div className="text-[14px] font-semibold">这份卷子打不开</div>
          <p className="text-[12px] leading-relaxed text-[var(--lt-muted)]">{loadError}</p>
          <div className="mt-1 flex gap-2">
            <Link href="/tutor/papers" className="lt-btn lt-btn-primary lt-btn-sm">回试卷库</Link>
            <Link href="/tutor/capture" className="lt-btn lt-btn-soft lt-btn-sm">去拍题</Link>
          </div>
        </div>
      </div>
    );
  }

  if (reviewMode && rows.length === 0 && problems.length > 0) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <span className="lt-empty-icon"><BookX size={22} /></span>
          <div className="text-[14px] font-semibold">这张卷子没有老师判错的题</div>
          <p className="text-[12px] leading-relaxed text-[var(--lt-muted)]">
            如果老师用红叉/扣分标注了，可以检查照片是否拍清；也可以回全部题目手动收题。
          </p>
          <div className="mt-1 flex gap-2">
            <Link href={`/tutor/paper?sid=${encodeURIComponent(sid)}`} className="lt-btn lt-btn-primary lt-btn-sm">
              看全部题目
            </Link>
            <Link href="/tutor/capture" className="lt-btn lt-btn-soft lt-btn-sm">重拍这张卷子</Link>
          </div>
        </div>
      </div>
    );
  }

  if (rows.length === 0) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <span className="lt-empty-icon"><BookX size={22} /></span>
          <div className="text-[14px] font-semibold">这份卷子还没有识别出题目</div>
          <p className="text-[12px] leading-relaxed text-[var(--lt-muted)]">换一页更清晰的照片重读，或在画布里核对原卷。</p>
          <div className="mt-1 flex gap-2">
            <Link href="/tutor/capture" className="lt-btn lt-btn-primary lt-btn-sm">去拍题</Link>
            {sid ? (
              <Link href={`/tutor/canvas?sid=${encodeURIComponent(sid)}`} className="lt-btn lt-btn-soft lt-btn-sm">看原卷</Link>
            ) : null}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="lt-page lt-page-narrow lt-scroll">
      <header>
        <Link href="/tutor/papers" className="lt-link -ml-1 inline-flex items-center gap-1">
          <ArrowLeft size={13} />
          试卷库
        </Link>
        <div className="mt-1 flex flex-wrap items-end gap-3">
          <div className="min-w-0 flex-1">
            <h1 className="lt-h1 max-w-full break-words text-balance">{cleanPaperTitle(name) || "题目列表"}</h1>
            <p className="lt-sub">
              {pages.length > 1 ? `${pages.length} 页 · ` : ""}
              {reviewMode
                ? `老师判错 ${reviewProblems.length} 道 · 逐题看错因、正确思路和知识点`
                : `${problems.length} 道题 · 逐题看解析，或收进错题本`}
            </p>
          </div>
          {sid ? (
            <Link href={`/tutor/canvas?sid=${encodeURIComponent(sid)}`} className="lt-btn lt-btn-soft">
              <Layers size={13} strokeWidth={1.9} />
              看原卷
            </Link>
          ) : null}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2.5 rounded-2xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-4 py-3 shadow-[var(--lt-shadow)]">
          <span className="text-[11.5px] font-semibold text-[var(--lt-ink-2)]">讲解进度</span>
          <div className="lt-progress min-w-[120px] flex-1" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((counts.solved / Math.max(1, counts.all)) * 100)} aria-label="讲解进度">
            <i style={{ width: `${Math.round((counts.solved / Math.max(1, counts.all)) * 100)}%` }} />
          </div>
          <span className="text-[11px] text-[var(--lt-muted)]">已讲 {counts.solved} / {counts.all}</span>
          {rows.length > 1 ? (
            <div className="flex w-full flex-wrap items-center gap-2 border-t border-[var(--lt-line)] pt-2.5">
              <span className="text-[11.5px] font-semibold text-[var(--lt-ink-2)]">跳到题目</span>
              <select
                value={activeRowKey}
                onChange={(event) => focusProblem(event.target.value)}
                aria-label="选择题目"
                className="h-8 min-w-[180px] flex-1 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-2.5 text-[12px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]/50"
              >
                {rows.map((r, index) => (
                  <option key={r.key} value={r.key}>
                    {`第 ${index + 1} 题 · ${String(r.p.text || "").replace(/\s+/g, " ").slice(0, 28)}`}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={activeRowIndex <= 0}
                onClick={() => focusProblem(rows[activeRowIndex - 1]?.key || "")}
                className="lt-btn lt-btn-soft lt-btn-sm disabled:opacity-40"
              >
                上一题
              </button>
              <button
                type="button"
                disabled={activeRowIndex >= rows.length - 1}
                onClick={() => focusProblem(rows[activeRowIndex + 1]?.key || "")}
                className="lt-btn lt-btn-primary lt-btn-sm disabled:opacity-40"
              >
                下一题
              </button>
            </div>
          ) : null}
        </div>
      </header>

      {reviewMode ? (
        <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-[rgba(225,91,56,0.25)] bg-[rgba(225,91,56,0.06)] px-4 py-3 text-[12px] text-[var(--lt-ink-2)]">
          <span className="font-semibold text-[var(--lt-coral)]">重看错题</span>
          <span className="text-[var(--lt-muted)]">
            老师判错的题已自动收进错题本；讲完可去「今日训练」按间隔复习。
          </span>
          <Link
            href={`/tutor/paper?sid=${encodeURIComponent(sid)}`}
            className="lt-link ml-auto text-[11px]"
          >
            看全部题目
          </Link>
        </div>
      ) : null}

      <div className="lt-seg self-start">
        {([
          ["all", `全部 ${counts.all}`],
          ["open", `未讲 ${counts.open}`],
          ["solved", `已讲 ${counts.solved}`],
          ["mistake", `错题 ${counts.mistake}`],
        ] as Array<[Filter, string]>).map(([key, label]) => (
          <button
            key={key}
            type="button"
            aria-pressed={filter === key}
            onClick={() => setFilter(key)}
            className="lt-seg-btn"
          >
            {label}
          </button>
        ))}
      </div>

      <div className="flex flex-col gap-2.5">
        {visible.map(({ p, page, key }) => {
          const st = statusOf(p, key);
          const mistaken = mistakeStateFor(p, key);
          const kp = kpText(p.kp_tags);
          const pageMeta = pages.find((pg) => pg.n === page);
          const metaLabel = [subjectCn(pageMeta?.subject), bandCn(pageMeta?.band)]
            .filter(Boolean)
            .join(" · ");
          const m = mistakeFor(p);
          const isSaved = Boolean(p.mistake_id) || saved.includes(key);
          const open = expanded.has(key);
          const hasOptions = Object.keys(p.options ?? {}).length > 0;
          // 题干里已经带 A./B. 选项时不再重复渲染选项网格（与画布题卡一致）。
          const hasInlineOptions =
            /[AＡ][.．、]/.test(p.text || "") && /[BＢ][.．、]/.test(p.text || "");
          return (
            <div key={key} id={`paper-problem-${key}`} className="lt-problem-card" data-state={st.key}>
              <button
                type="button"
                onClick={() => {
                  setCurrentKey(key);
                  setExpanded((prev) => {
                    const next = new Set(prev);
                    if (next.has(key)) next.delete(key);
                    else next.add(key);
                    return next;
                  });
                }}
                className="flex w-full items-start gap-3 text-left"
                aria-expanded={open}
              >
                <span className="flex shrink-0 flex-col items-center gap-1.5">
                  <span className="lt-serial">{rows.findIndex((r) => r.key === key) + 1}</span>
                  <span
                    className="h-1.5 w-1.5 rounded-full"
                    style={{ background: st.color }}
                    title={st.label}
                    role="img"
                    aria-label={st.label}
                  />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-1.5">
                    {pages.length > 1 ? (
                      <span className="text-[10.5px] text-[var(--lt-muted)]">第 {page} 页</span>
                    ) : null}
                    {metaLabel ? <span className="lt-chip" data-tone="neutral">{metaLabel}</span> : null}
                    {p.solved ? <span className="lt-chip" data-tone="green">已讲</span> : null}
                    {mistaken ? (
                      <span className="lt-chip" data-tone={mistaken.label === "已过关" ? "green" : "coral"}>
                        {mistaken.label}
                      </span>
                    ) : null}
                    {!p.solved && !mistaken ? <span className="lt-chip" data-tone="neutral">未讲</span> : null}
                    {kp ? (
                      <span className="lt-chip max-w-[190px] truncate" data-tone="indigo" title={kp}>{kp}</span>
                    ) : null}
                    {p.teacher_verdict === "incorrect" ? (
                      <span className="lt-chip" data-tone="rose">老师判错</span>
                    ) : null}
                  </span>
                  <span className={`lt-problem-q mt-1.5 block ${open ? "" : "line-clamp-2"}`}>
                    <RichInlineMarkdown content={p.text} />
                  </span>
                  {open && hasOptions && !hasInlineOptions ? (
                    <span className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-[12px] text-[var(--lt-muted)]">
                      {Object.entries(p.options ?? {}).map(([k, v]) => (
                        <span key={k} className="min-w-0"><RichInlineMarkdown content={`${k}. ${v}`} /></span>
                      ))}
                    </span>
                  ) : null}
                  {open && (p.answer_text || p.teacher_comment) ? (
                    <span className="mt-2 block rounded-xl bg-[var(--lt-surface-2)] px-3 py-2 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
                      {p.answer_text ? (
                        <span className="block">你的作答：<RichInlineMarkdown content={p.answer_text} /></span>
                      ) : null}
                      {p.teacher_comment ? (
                        <span className="block text-[#b23a2c]">老师批注：<RichInlineMarkdown content={p.teacher_comment} /></span>
                      ) : null}
                    </span>
                  ) : null}
                  {open && m?.error_tags?.length ? (
                    <span className="mt-1.5 flex flex-wrap gap-1">
                      {m.error_tags.map((tag) => <span key={tag} className="lt-chip" data-tone="amber">{tag}</span>)}
                    </span>
                  ) : null}
                </span>
              </button>

              {open ? (
                <ProblemCrop
                  image={pages.find((pg) => pg.n === page)?.image}
                  bbox={p.bbox}
                  figureBBox={p.figure_bbox}
                  text={p.text}
                />
              ) : null}

              <div className="lt-problem-actions">
                <SolveModePicker
                  variant="row"
                  modes={INSTANT_SOLVE_MODES}
                  disabled={Boolean(explainingKey)}
                  onSelect={(mode) => void explain(p, mode, page, key)}
                />
                {explainingKey === key ? (
                  <span className="text-[11px] text-[var(--lt-muted)]">正在准备题图…</span>
                ) : null}
                <button type="button" disabled={isSaved} onClick={() => void collect(p, key, page)} className="lt-btn lt-btn-soft lt-btn-sm ml-auto disabled:opacity-100">
                  <BookX size={12} strokeWidth={2} />
                  {isSaved ? "已在错题本" : "收进错题本"}
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {toast ? (
        <div className="pointer-events-none fixed bottom-6 left-1/2 z-40 -translate-x-1/2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[12.5px] shadow-xl">
          {toast}
        </div>
      ) : null}
    </div>
  );
}

export default function TutorPaperPage() {
  return (
    <Suspense fallback={<div className="flex h-full items-center justify-center"><Loader2 size={16} className="animate-spin" /></div>}>
      <PaperListView />
    </Suspense>
  );
}
