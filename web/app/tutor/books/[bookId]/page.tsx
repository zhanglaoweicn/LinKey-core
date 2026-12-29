"use client";
/**
 * LinkTutor · 复习书阅读页
 *
 * 原生渲染 Book Engine 的 typed blocks（文本/提示/小测/闪卡/深入讲解等），
 * 支持翻页、进度记录、收藏、朗读与 Markdown 导出。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  Bookmark,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  Loader2,
  Star,
  X,
} from "lucide-react";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import TutorSpeakButton from "@/components/tutor/TutorSpeakButton";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { transcribeAnswer } from "@/lib/homework-api";
import {
  answerBookQuiz,
  bookmarkBookPage,
  bookExportUrl,
  getBook,
  visitBookPage,
  type BookBlock,
  type BookDetail,
} from "@/lib/tutor-study-api";

interface QuizQuestion {
  question_id?: string;
  id?: string;
  question?: string;
  question_type?: string;
  options?: Record<string, string>;
  correct_answer?: string;
  explanation?: string;
}

function blockText(block: BookBlock): string {
  const p = block.payload || {};
  if (block.type === "text" || block.type === "user_note") return String(p.body || p.content || "");
  if (block.type === "callout") return `${p.label || "提示"}：${p.body || ""}`;
  if (block.type === "quiz") {
    const questions = Array.isArray(p.questions) ? (p.questions as QuizQuestion[]) : [];
    return questions
      .map((q, i) => `第 ${i + 1} 题：${q.question || ""}\n答案：${q.correct_answer || ""}\n${q.explanation || ""}`)
      .join("\n");
  }
  if (block.type === "flash_cards") {
    const cards = Array.isArray(p.cards) ? (p.cards as Array<{ front?: string; back?: string }>) : [];
    return cards.map((c) => `${c.front || ""}：${c.back || ""}`).join("\n");
  }
  return String(p.description || p.body || p.content || p.summary || "");
}

function QuizBlock({
  bookId,
  pageId,
  block,
}: {
  bookId: string;
  pageId: string;
  block: BookBlock;
}) {
  const questions = useMemo(() => {
    const raw = block.payload?.questions;
    return Array.isArray(raw) ? (raw as QuizQuestion[]) : [];
  }, [block.payload]);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [results, setResults] = useState<
    Record<string, { correct: boolean; correct_answer: string; explanation: string }>
  >({});
  const [quizError, setQuizError] = useState("");
  const [busyId, setBusyId] = useState("");

  const submit = async (index: number, question: QuizQuestion) => {
    const qid = String(question.question_id || question.id || index);
    const answer = (answers[qid] || "").trim();
    if (!answer || busyId) return;
    setQuizError("");
    setBusyId(qid);
    try {
      const res = await answerBookQuiz(bookId, {
        page_id: pageId,
        block_id: block.id,
        question_id: qid,
        answer,
      });
      setResults((prev) => ({
        ...prev,
        [qid]: { correct: res.correct, correct_answer: res.correct_answer, explanation: res.explanation },
      }));
    } catch {
      setQuizError("没能检查答案，已保留你的作答，请重试。");
    } finally {
      setBusyId("");
    }
  };

  return (
    <div className="space-y-3 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
      <div className="text-[11px] text-[var(--lt-muted)]">随堂小测</div>
      {quizError && <p role="alert">{quizError}</p>}
      {questions.map((question, index) => {
        const qid = String(question.question_id || question.id || index);
        if (!String(question.correct_answer ?? "").trim()) {
          return <div key={qid} className="text-sm">
            <RichInlineMarkdown content={String(question.question || "")} />
            <p className="mt-2">这道题没有参考答案，不计分。试着说出理由，再和家长或老师核对。</p>
          </div>;
        }
        const options = question.options || {};
        const result = results[qid];
        const answer = answers[qid] || "";
        return (
          <div key={qid} className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-3">
            <div className="text-[13px] leading-relaxed">
              <span className="mr-1 font-semibold">{index + 1}.</span>
              <RichInlineMarkdown content={String(question.question || "")} />
            </div>
            {Object.keys(options).length > 0 ? (
              <div className="mt-2 grid gap-1.5">
                {Object.entries(options).map(([key, value]) => (
                  <button
                    key={key}
                    type="button"
                    disabled={Boolean(result)}
                    onClick={() => setAnswers((prev) => ({ ...prev, [qid]: key }))}
                    className={`lt-option text-left ${answer === key ? "ring-1 ring-[var(--lt-indigo)]" : ""}`}
                  >
                    <span className="lt-option-key">{key}</span>
                    <span className="min-w-0 flex-1 text-[12.5px]"><RichInlineMarkdown content={String(value)} /></span>
                  </button>
                ))}
              </div>
            ) : (
              <>
                <textarea data-voice="off"
                  value={answer}
                  onChange={(e) => setAnswers((prev) => ({ ...prev, [qid]: e.target.value }))}
                  disabled={Boolean(result)}
                  placeholder="写下答案（可说 / 拍照 / 导入）"
                  className="mt-2 min-h-[64px] w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
                />
                <TutorInputAssist
                  className="mt-1.5"
                  disabled={Boolean(result)}
                  photoTitle="拍答案"
                  photoHint="拍下你的手写答案，识别后填入；可修改后再检查。"
                  recognize={(img) =>
                    transcribeAnswer({ imageDataUrl: img, questionText: String(question.question || "") }).then((res) => {
                      if (!res.ok) throw new Error(res.error || "答案识别失败");
                      return res.answerText || "";
                    })
                  }
                  onText={(text) => setAnswers((prev) => ({ ...prev, [qid]: `${prev[qid] || ""}${prev[qid] ? "\n" : ""}${text}` }))}
                />
              </>
            )}
            {!result ? (
              <button
                type="button"
                className="lt-btn lt-btn-primary lt-btn-sm mt-2"
                onClick={() => void submit(index, question)}
                disabled={busyId === qid || !answer.trim()}
              >
                {busyId === qid ? <Loader2 size={12} className="animate-spin" /> : <Check size={12} />} 检查答案
              </button>
            ) : (
              <div className={`mt-2 rounded-xl border p-2.5 text-[12px] ${result.correct ? "border-[var(--lt-teal)]/40 bg-[rgba(39,160,140,0.06)]" : "border-[var(--lt-coral)]/40 bg-[rgba(225,91,56,0.06)]"}`}>
                <div className="flex items-center gap-1.5 font-semibold">
                  {result.correct ? <Check size={13} /> : <X size={13} />}
                  {result.correct ? "答对了" : "答错了"}
                </div>
                {!result.correct || result.correct_answer ? (
                  <div className="mt-1"><span className="text-[var(--lt-muted)]">答案：</span><RichInlineMarkdown content={result.correct_answer || "—"} /></div>
                ) : null}
                {result.explanation ? (
                  <div className="mt-1"><span className="text-[var(--lt-muted)]">解析：</span><RichInlineMarkdown content={result.explanation} /></div>
                ) : null}
              </div>
            )}
          </div>
        );
      })}
      {questions.length === 0 ? <p className="text-[12px] text-[var(--lt-muted)]">这一节没有小测题。试着合上答案，讲一讲最容易出错的那一步。</p> : null}
    </div>
  );
}

function FlashCardsBlock({ block }: { block: BookBlock }) {
  const cards = useMemo(() => {
    const raw = block.payload?.cards;
    return Array.isArray(raw) ? (raw as Array<{ front?: string; back?: string }>) : [];
  }, [block.payload]);
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {cards.map((card, index) => (
        <details key={index} className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
          <summary className="cursor-pointer text-[12.5px] font-medium">
            <RichInlineMarkdown content={String(card.front || `卡片 ${index + 1}`)} />
          </summary>
          <div className="mt-2 text-[12.5px] text-[var(--lt-muted)]">
            <RichInlineMarkdown content={String(card.back || "")} />
          </div>
        </details>
      ))}
    </div>
  );
}

function RenderBlock({ bookId, pageId, block }: { bookId: string; pageId: string; block: BookBlock }) {
  const p = block.payload || {};
  if (block.type === "quiz") return <QuizBlock bookId={bookId} pageId={pageId} block={block} />;
  if (block.type === "flash_cards") return <FlashCardsBlock block={block} />;
  if (block.type === "callout") {
    return (
      <div className="rounded-xl border border-[var(--lt-amber)]/40 bg-[rgba(240,160,122,0.10)] p-3">
        <div className="text-[11px] font-semibold text-[var(--lt-amber)]">{String(p.label || "提示")}</div>
        <div className="mt-1 whitespace-pre-wrap text-[13px] leading-relaxed">
          <RichInlineMarkdown content={String(p.body || "")} />
        </div>
      </div>
    );
  }
  if (block.type === "deep_dive") {
    const suggestions = Array.isArray(p.suggestions) ? (p.suggestions as Array<Record<string, string> | string>) : [];
    return (
      <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
        <div className="text-[11px] font-semibold text-[var(--lt-muted)]">{block.title || "深入探索"}</div>
        <ul className="mt-1 list-disc space-y-1 pl-5 text-[12.5px]">
          {suggestions.map((item, i) => (
            <li key={i}>
              {typeof item === "string" ? item : `${item.topic || ""}${item.rationale ? ` — ${item.rationale}` : ""}`}
            </li>
          ))}
        </ul>
      </div>
    );
  }
  const text = blockText(block);
  return (
    <div className="whitespace-pre-wrap text-[13.5px] leading-relaxed">
      {block.title ? <div className="mb-1 text-[14px] font-semibold">{block.title}</div> : null}
      <RichInlineMarkdown content={text} />
    </div>
  );
}

function TutorBookReaderPageInner() {
  const params = useParams<{ bookId: string }>();
  const bookId = String(params?.bookId || "");
  const [detail, setDetail] = useState<BookDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [pageIndex, setPageIndex] = useState(0);
  const visitedRef = useRef<Set<string>>(new Set());

  const load = useCallback(async () => {
    if (!bookId) return;
    setError("");
    const res = await getBook(bookId);
    setDetail(res);
    const pages = res.pages || [];
    const currentId = res.progress?.current_page_id || "";
    const idx = Math.max(0, pages.findIndex((p) => p.id === currentId));
    setPageIndex(idx);
    return res;
  }, [bookId]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    void load()
      .catch((err) => {
        if (alive) {
          const message = err instanceof Error ? err.message : "";
          setError(/not found|invalid book|404/i.test(message)
            ? "这本复习书不存在或已被移除，请回列表重新选择。"
            : /[\u4e00-\u9fff]/.test(message) ? message : "暂时无法读取复习书，请稍后重试。");
        }
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [load]);

  const pages = detail?.pages || [];
  const page = pages[pageIndex] || null;
  const bookmarked = new Set(detail?.progress?.bookmarked_page_ids || []);
  const visited = new Set([
    ...(detail?.progress?.visited_page_ids || []),
    ...Array.from(visitedRef.current),
  ]);

  useEffect(() => {
    if (!page || visitedRef.current.has(page.id)) return;
    visitedRef.current.add(page.id);
    void visitBookPage(bookId, page.id)
      .then(() => load())
      .catch(() => undefined);
  }, [bookId, load, page]);

  const toggleBookmark = async () => {
    if (!page) return;
    try {
      await bookmarkBookPage(bookId, page.id);
      await load();
    } catch {
      /* ignore */
    }
  };

  const pageSpeakText = useMemo(() => {
    if (!page) return "";
    return [page.title, ...page.blocks.map(blockText)].filter(Boolean).join("\n").slice(0, 4000);
  }, [page]);

  if (loading) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll">
        <div className="flex items-center justify-center gap-2 py-16 text-[12.5px] text-[var(--lt-muted)]">
          <Loader2 size={15} className="animate-spin" /> 正在打开复习书…
        </div>
      </div>
    );
  }

  if (error || !detail || !page) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll">
        <div className="lt-card p-6">
          <div className="lt-empty">
            <span className="lt-empty-icon"><Bookmark size={22} /></span>
            <div className="text-[14px] font-semibold">{error || "没有找到这本复习书"}</div>
            <Link href="/tutor/books" className="lt-btn lt-btn-soft lt-btn-sm mt-2">返回复习书列表</Link>
          </div>
        </div>
      </div>
    );
  }

  const book = detail.book;
  const progress = detail.progress;
  const totalAttempts = progress?.quiz_attempts?.length || 0;
  const correctAttempts = (progress?.quiz_attempts || []).filter((a) => a.is_correct === true).length;

  return (
    <div className="lt-page lt-scroll">
      <header className="lt-page-head">
        <div className="flex items-start gap-3">
          <Link href="/tutor/books" className="lt-btn lt-btn-soft lt-btn-sm mt-1" aria-label="返回复习书列表">
            <ArrowLeft size={14} />
          </Link>
          <div className="min-w-0">
            <p className="lt-eyebrow">复习书 · {book.chapter_count} 章 · {book.page_count} 页</p>
            <h1 className="lt-h1 mt-1 !text-[22px]">{book.title}</h1>
            {book.description ? <p className="lt-sub mt-1">{book.description}</p> : null}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <TutorSpeakButton text={pageSpeakText} label="朗读本页" />
          <button type="button" className="lt-btn lt-btn-soft" onClick={() => void toggleBookmark()}>
            <Star size={14} className={page && bookmarked.has(page.id) ? "fill-[var(--lt-amber)] text-[var(--lt-amber)]" : ""} />
            {page && bookmarked.has(page.id) ? "已收藏本页" : "收藏本页"}
          </button>
          <a href={bookExportUrl(bookId)} className="lt-btn lt-btn-soft" download>
            <Download size={14} /> 导出 Markdown
          </a>
        </div>
      </header>

      {totalAttempts > 0 ? (
        <div className="flex flex-wrap items-center gap-2 text-[11.5px] text-[var(--lt-muted)]">
          <span className="lt-chip">小测作答 {totalAttempts} 次</span>
          <span className="lt-chip">答对 {correctAttempts} 次</span>
          <span className="lt-chip">已读 {visited.size} / {pages.length} 页</span>
        </div>
      ) : null}

      <div className="grid gap-3 lg:grid-cols-[240px_1fr]">
        <aside className="lt-card h-fit p-3">
          <div className="text-[11px] text-[var(--lt-muted)]">目录</div>
          <div className="mt-2 space-y-1">
            {pages.map((item, index) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setPageIndex(index)}
                className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[12px] ${
                  index === pageIndex
                    ? "bg-[rgba(139,155,240,0.14)] font-medium text-[var(--lt-ink)]"
                    : "text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]"
                }`}
              >
                <span className="w-4 shrink-0 text-[10px]">{index + 1}</span>
                <span className="min-w-0 flex-1 truncate">{item.title || `第 ${index + 1} 页`}</span>
                {bookmarked.has(item.id) ? <Star size={10} className="shrink-0 fill-[var(--lt-amber)] text-[var(--lt-amber)]" /> : null}
                {visited.has(item.id) ? <Check size={10} className="shrink-0 text-[var(--lt-teal)]" /> : null}
              </button>
            ))}
          </div>
        </aside>

        <main className="lt-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="lt-eyebrow">第 {pageIndex + 1} / {pages.length} 页</p>
              <h2 className="lt-h1 mt-0.5 !text-[19px]">{page.title || "未命名章节"}</h2>
              {page.learning_objectives?.length ? (
                <ul className="mt-1 list-disc pl-5 text-[11.5px] text-[var(--lt-muted)]">
                  {page.learning_objectives.map((obj, i) => <li key={i}>{obj}</li>)}
                </ul>
              ) : null}
            </div>
          </div>

          <div className="mt-4 space-y-4">
            {(page.blocks || []).map((block) => (
              <RenderBlock key={block.id} bookId={bookId} pageId={page.id} block={block} />
            ))}
          </div>

          <div className="mt-5 flex items-center justify-between gap-2 border-t border-[var(--lt-line)] pt-3">
            <button
              type="button"
              className="lt-btn lt-btn-soft"
              disabled={pageIndex <= 0}
              onClick={() => setPageIndex((i) => Math.max(0, i - 1))}
            >
              <ChevronLeft size={14} /> 上一页
            </button>
            <span className="text-[11px] text-[var(--lt-muted)]">{pageIndex + 1} / {pages.length}</span>
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={pageIndex >= pages.length - 1}
              onClick={() => setPageIndex((i) => Math.min(pages.length - 1, i + 1))}
            >
              下一页 <ChevronRight size={14} />
            </button>
          </div>
        </main>
      </div>
    </div>
  );
}

export default function TutorBookReaderPage() {
  const flags = useFeatureFlags();
  if (!flags.tutorBooks) {
    return (
      <FeatureDisabled
        title="复习书入口已隐藏"
        description="本阶段复习书栏目暂时下线，已生成的复习书仍保留在本机数据中。如需恢复，可在本机配置 linkey_features.json 开启 tutor_books。"
      />
    );
  }
  return <TutorBookReaderPageInner />;
}
