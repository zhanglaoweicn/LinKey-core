"use client";
/**
 * LinkTutor · 错题练习卷（2026-11-18）。
 * 从错题本按当前筛选带 ids 过来，按知识点分组排成可打印的纸面练习；
 * 答案页默认折叠，打印时自动附在卷末，家长对照批改。
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, Loader2, Printer } from "lucide-react";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { listMistakes, mistakeSnapshotUrl, planWorksheet, type MistakeEntry } from "@/lib/homework-api";
import { getActiveChildId } from "@/lib/tutor-profile-api";

export default function TutorWorksheetPage() {
  const params = useSearchParams();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [showAnswers, setShowAnswers] = useState(false);
  // 打印选项（借鉴 wrong-notebook 的 print-preview）：纸面重练默认会附答案页，
  // 但学生自己打印时应该能关掉，避免把答案一起打到练习纸上。
  const [printAnswers, setPrintAnswers] = useState(true);
  const [answerAnalysis, setAnswerAnalysis] = useState(true);
  const [showKnowledge, setShowKnowledge] = useState(false);
  const [extraSpace, setExtraSpace] = useState(false);
  // 打印前可逐题取消勾选（借鉴 wrong-notebook 的打印预览清单）；至少保留 1 题。
  const [excludedIds, setExcludedIds] = useState<Set<string>>(() => new Set());

  const idsParam = params.get("ids") || "";
  const planMode = params.get("plan") || "";
  const planCount = Number(params.get("count") || 12) || 12;
  const ids = useMemo(
    () => new Set(idsParam.split(",").filter(Boolean)),
    [idsParam],
  );

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        if (ids.size === 0) {
          if (planMode) {
            const plan = await planWorksheet({
              mode: planMode === "review" || planMode === "mixed" ? planMode : "weak",
              count: planCount,
            });
            if (!alive) return;
            if (!plan.ok || !(plan.mistakes ?? []).length) {
              setError("错题还不够，先去错题本收几道题吧。");
              return;
            }
            setMistakes(plan.mistakes ?? []);
            return;
          }
          setError("没有选择错题。请回错题本，按当前筛选再点「组练习卷」。");
          return;
        }
        const all = await listMistakes();
        if (!alive) return;
        const picked = all.filter((m) => ids.has(m.id));
        if (picked.length === 0) {
          setError("这些错题可能已删除，或不属于当前学习档案。回错题本重新选择。");
          return;
        }
        setMistakes(picked);
      } catch {
        if (alive) setError("练习卷加载失败，请稍后重试；一直失败就重启一下 LinKey。");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [ids, planMode, planCount]);

  const includedMistakes = useMemo(
    () => mistakes.filter((m) => !excludedIds.has(m.id)),
    [mistakes, excludedIds],
  );

  const grouped = useMemo(() => {
    const groups = new Map<string, MistakeEntry[]>();
    for (const m of includedMistakes) {
      const key = (m.knowledge_points ?? [])[0] || m.structure_title || "未归组";
      const list = groups.get(key) ?? [];
      list.push(m);
      groups.set(key, list);
    }
    return Array.from(groups.entries()).sort((a, b) => b[1].length - a[1].length);
  }, [includedMistakes]);

  // 打印顺序 = 分组后的顺序；答案页必须用同一顺序编号，否则“第 3 题”
  // 会对到另一道题的答案。
  const ordered = useMemo(() => grouped.flatMap(([, items]) => items), [grouped]);
  const numberById = useMemo(
    () => new Map(ordered.map((m, i) => [m.id, i + 1])),
    [ordered],
  );

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--lt-muted)]">
        <Loader2 size={16} className="animate-spin" /> 正在排版练习卷…
      </div>
    );
  }

  if (error) {
    return (
      <div className="lt-page lt-page-narrow items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <div className="text-[14px] font-semibold">练习卷没有生成</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">{error}</p>
          <Link href="/tutor/mistakes" className="lt-btn lt-btn-primary lt-btn-sm mt-1">
            回错题本
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="lt-page lt-page-narrow lt-scroll lt-print-page">
      <header className="lt-print-toolbar flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link href="/tutor/mistakes" className="lt-link -ml-1 inline-flex items-center gap-1">
            <ArrowLeft size={13} />
            错题本
          </Link>
          <h1 className="lt-h1 mt-1">{planMode ? "按薄弱点挑的练习卷" : "错题练习卷"}</h1>
          <p className="lt-sub">
            {includedMistakes.length === mistakes.length
              ? `${mistakes.length} 道题`
              : `${includedMistakes.length}/${mistakes.length} 道题`}{" "}
            · {planMode ? "先挑最薄弱的" : "按知识点分组"}；先在纸上独立做一遍，做完再翻到卷末对答案。
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => setShowAnswers((v) => !v)} className="lt-btn lt-btn-soft">
            {showAnswers ? "收起答案页" : "预览答案页"}
          </button>
          <button type="button" onClick={() => window.print()} className="lt-btn lt-btn-primary">
            <Printer size={14} strokeWidth={2} />
            打印练习卷
          </button>
        </div>
      </header>

      <div className="lt-print-toolbar flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12px] text-[var(--lt-ink-2)]">
        <label className="inline-flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={printAnswers}
            onChange={(event) => setPrintAnswers(event.target.checked)}
            className="accent-[var(--lt-coral)]"
          />
          打印答案页
        </label>
        <label className="inline-flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={answerAnalysis}
            onChange={(event) => setAnswerAnalysis(event.target.checked)}
            className="accent-[var(--lt-coral)]"
          />
          答案页附错因解析
        </label>
        <label className="inline-flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={showKnowledge}
            onChange={(event) => setShowKnowledge(event.target.checked)}
            className="accent-[var(--lt-coral)]"
          />
          题下显示知识点
        </label>
        <label className="inline-flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={extraSpace}
            onChange={(event) => setExtraSpace(event.target.checked)}
            className="accent-[var(--lt-coral)]"
          />
          解答题多留答题空间
        </label>
        <span className="ml-auto text-[11px] text-[var(--lt-muted)]">打印时自动隐藏本工具条</span>
      </div>

      {mistakes.length > 1 ? (
        <details className="lt-print-toolbar rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] open:pb-3">
          <summary className="cursor-pointer select-none px-3 py-2 text-[12px] font-medium text-[var(--lt-ink-2)]">
            打印题目清单（已选 {includedMistakes.length}/{mistakes.length}）
          </summary>
          <div className="grid max-h-44 gap-1 overflow-y-auto px-3 sm:grid-cols-2">
            {mistakes.map((m, index) => {
              const checked = !excludedIds.has(m.id);
              return (
                <label
                  key={m.id}
                  className="flex cursor-pointer items-start gap-2 rounded-lg px-1.5 py-1 text-[11.5px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]"
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() =>
                      setExcludedIds((prev) => {
                        const next = new Set(prev);
                        if (next.has(m.id)) {
                          next.delete(m.id);
                        } else {
                          if (includedMistakes.length <= 1) return prev;
                          next.add(m.id);
                        }
                        return next;
                      })
                    }
                    className="mt-0.5 accent-[var(--lt-coral)]"
                  />
                  <span className="min-w-0 flex-1">
                    <span className="mr-1 font-semibold">{numberById.get(m.id) ?? index + 1}.</span>
                    <span className="line-clamp-2 align-middle">
                      <RichInlineMarkdown content={m.question_latex || m.question_text || ""} />
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
          <div className="mt-1 flex gap-2 px-3">
            <button
              type="button"
              onClick={() => setExcludedIds(new Set())}
              className="text-[11px] text-[var(--lt-coral)] hover:underline"
            >
              全选
            </button>
          </div>
        </details>
      ) : null}

      <article className="lt-print-sheet rounded-2xl border border-[var(--lt-line)] bg-white p-8 text-black shadow-[var(--lt-shadow)]">
        <header className="border-b border-black/20 pb-3 text-center">
          <h2 className="text-[18px] font-bold">错题练习卷 · 方法重练</h2>
          <p className="mt-1 text-[12px] text-black/60">
            {includedMistakes.length} 道题 · 姓名：____________　日期：____________
          </p>
        </header>

        {grouped.map(([key, items]) => (
          <section key={key} className="mt-5">
            <h3 className="mb-2 bg-black/5 px-2 py-1 text-[13px] font-semibold">{key}</h3>
            {items.map((m) => {
              const options = m.options ?? {};
              return (
                <div key={m.id} className="mb-5 break-inside-avoid">
                  {(() => {
                    const body = (m.question_latex || m.question_text || "").replace(
                      /^\s*\d{1,2}[．.、]\s*/,
                      "",
                    );
                    return (
                      <div className="flex items-baseline gap-2 text-[13.5px] leading-relaxed">
                        <span className="flex-none font-semibold">{numberById.get(m.id)}.</span>
                        <div className="min-w-0 flex-1">
                          <RichInlineMarkdown content={body} />
                        </div>
                      </div>
                    );
                  })()}
                  {Object.keys(options).length ? (
                    <ol className="mt-1.5 grid grid-cols-1 gap-1 pl-6 text-[13px] sm:grid-cols-2">
                      {Object.entries(options).map(([letter, body]) => (
                        <li key={letter}>
                          <span className="font-semibold">{letter}.</span>{" "}
                          <RichInlineMarkdown content={body} />
                        </li>
                      ))}
                    </ol>
                  ) : null}
                  {Object.keys(options).length ? (
                    <p className="mt-1 text-[13px]">（　　）</p>
                  ) : (
                    <div
                      className={`mt-3 border-b border-dashed border-black/25 ${
                        extraSpace ? "h-40 print:h-48" : "h-24 print:h-32"
                      }`}
                    />
                  )}
                  {showKnowledge && (m.knowledge_points ?? []).length > 0 ? (
                    <div className="mt-1 flex flex-wrap gap-1 pl-6 text-[11px] text-black/55">
                      {(m.knowledge_points ?? []).slice(0, 3).map((kp) => (
                        <span key={kp} className="rounded border border-black/15 px-1.5 py-0.5">
                          {kp}
                        </span>
                      ))}
                    </div>
                  ) : null}
                  {/* 只在题干完全缺失时用原图兜底；正常卷子不打印学生手写原图，
                      否则上一轮的答案会直接出现在重练纸上。 */}
                  {m.snapshot_path && !(m.question_latex || m.question_text) ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={mistakeSnapshotUrl(m.id, getActiveChildId())}
                      alt="原题图"
                      className="mt-2 max-h-48 rounded border border-black/10"
                      onError={(e) => {
                        e.currentTarget.style.display = "none";
                      }}
                    />
                  ) : null}
                </div>
              );
            })}
          </section>
        ))}

        {(showAnswers || printAnswers) ? (
          <section
            className={`lt-answer-page mt-8 border-t-2 border-black/30 pt-4 ${
              showAnswers ? (printAnswers ? "" : "print:hidden") : "hidden print:block"
            }`}
          >
            <h3 className="mb-3 text-[15px] font-bold">答案页（家长对照批改）</h3>
            {ordered.map((m, i) => (
              <p key={m.id} className="mb-2 text-[12.5px] leading-relaxed">
                <span className="font-semibold">{i + 1}.</span>{" "}
                {m.correct_answer ? (
                  <>
                    答案：<RichInlineMarkdown content={m.correct_answer} />
                    {answerAnalysis && m.mistake_analysis ? (
                      <>
                        {" "}—{" "}
                        <RichInlineMarkdown content={m.mistake_analysis} />
                      </>
                    ) : null}
                  </>
                ) : (
                  <span className="text-black/50">还没有判定答案，先和孩子对一遍思路。</span>
                )}
              </p>
            ))}
          </section>
        ) : null}
      </article>

      <p className="lt-print-toolbar pb-4 text-center text-[10.5px] text-[var(--lt-muted)]">
        练习卷由本机错题生成 · 不上传
      </p>
    </div>
  );
}
