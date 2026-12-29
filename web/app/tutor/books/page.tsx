"use client";
/**
 * LinkTutor · 复习书（用错题自动编成的互动讲义）
 *
 * 后端复用 DeepTutor Book Engine 的书籍数据模型/存储/导出，但书籍按当前档案
 * child_id 隔离；页面为 LinkTutor 学生壳自有 UI。
 */

import { confirmLearning } from "@/lib/confirm-learning";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BookOpen, Loader2, Plus, RefreshCw, Trash2 } from "lucide-react";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import {
  createBookFromMistakes,
  deleteBook,
  listBooks,
  type BookSummary,
} from "@/lib/tutor-study-api";

const SUBJECTS = [
  { value: "", label: "全部学科" },
  { value: "math", label: "数学" },
  { value: "physics", label: "物理" },
  { value: "chemistry", label: "化学" },
  { value: "biology", label: "生物" },
  { value: "geography", label: "地理" },
  { value: "chinese", label: "语文" },
  { value: "english", label: "英语" },
];

function TutorBooksPageInner() {
  const router = useRouter();
  const { activeProfile } = useTutorProfile();
  const [books, setBooks] = useState<BookSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("");
  const [limit, setLimit] = useState(30);
  const [includeVariants, setIncludeVariants] = useState(true);

  const load = useCallback(async () => {
    setError("");
    try {
      const res = await listBooks();
      setBooks(res.books || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "复习书加载失败");
    }
  }, []);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    void load().finally(() => {
      if (alive) setLoading(false);
    });
    return () => {
      alive = false;
    };
  }, [load, activeProfile.id]);

  const createBook = async () => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const created = await createBookFromMistakes({
        title: title.trim(),
        subject,
        limit,
        include_variants: includeVariants,
      });
      setTitle("");
      await load();
      if (created?.book?.id) router.push(`/tutor/books/${created.book.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成复习书失败");
    } finally {
      setBusy(false);
    }
  };

  const removeBook = async (book: BookSummary) => {
    if (!await confirmLearning(`确定删除复习书「${book.title}」吗？`)) return;
    try {
      await deleteBook(book.id);
      setBooks((prev) => prev.filter((item) => item.id !== book.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败");
    }
  };

  return (
    <div className="lt-page lt-scroll">
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">复习书 · {activeProfile.name}</p>
          <h1 className="lt-h1 mt-1">用错题做一本复习书</h1>
          <p className="lt-sub">选学科后点「生成复习书」，每章复习一个知识点。读完错因，再做随堂小测。</p>
        </div>
        <div className="flex items-center gap-2">
          <button type="button" className="lt-btn lt-btn-soft" onClick={() => void load()}>
            <RefreshCw size={14} /> 刷新
          </button>
          <Link href="/tutor/mistakes" className="lt-btn lt-btn-soft">去错题本</Link>
        </div>
      </header>

      {error ? (
        <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
          {error}
        </div>
      ) : null}

      <section className="lt-card p-4">
        <div className="lt-section-head">
          <h2 className="lt-section-title"><Plus size={14} className="text-[var(--lt-indigo)]" /> 用错题生成复习书</h2>
        </div>
        <div className="grid items-start gap-3 md:grid-cols-2 lg:grid-cols-4">
          <div>
            <input data-voice="off"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="书名（留空自动命名）"
              className="w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
            />
            <TutorInputAssist
              className="mt-1.5"
              compact
              disabled={busy}
              onText={(text) => setTitle((prev) => `${prev}${prev ? " " : ""}${text.replace(/\s+/g, " ").trim()}`.slice(0, 80))}
            />
          </div>
          <select
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
          >
            {SUBJECTS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          <label className="lk-count">最多收录（题）<input
            type="number"
            min={1}
            max={100}
            value={limit}
            onChange={(e) => setLimit(Math.max(1, Math.min(100, Number(e.target.value) || 30)))}
            className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
            title="最多收录错题数"
          /></label>
          <label className="flex items-center gap-2 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 text-[12px]">
            <input type="checkbox" checked={includeVariants} onChange={(e) => setIncludeVariants(e.target.checked)} />
            收录已生成的变式
          </label>
        </div>
        <div className="mt-3">
          <button type="button" className="lt-btn lt-btn-primary" onClick={() => void createBook()} disabled={busy}>
            {busy ? <Loader2 size={14} className="animate-spin" /> : <BookOpen size={14} />}
            {busy ? "正在编书…" : "生成复习书"}
          </button>
        </div>
      </section>

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-10 text-[12.5px] text-[var(--lt-muted)]">
          <Loader2 size={15} className="animate-spin" /> 正在加载复习书…
        </div>
      ) : books.length === 0 ? (
        <div className="lt-card p-6">
          <div className="lt-empty">
            <span className="lt-empty-icon"><BookOpen size={22} /></span>
            <div className="text-[14px] font-semibold">还没有复习书</div>
            <p className="max-w-[44ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
              先用上面的表单把错题编成一本复习书；每一章是一类知识点，包含错题、错因和随堂小测。
            </p>
          </div>
        </div>
      ) : (
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {books.map((book) => (
            <article key={book.id} className="lt-card flex flex-col p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h3 className="truncate text-[14px] font-semibold">{book.title}</h3>
                  <p className="mt-1 line-clamp-2 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
                    {book.description || "错题复习书"}
                  </p>
                </div>
                <button
                  type="button"
                  className="lt-btn lt-btn-soft lt-btn-sm"
                  title="删除"
                  onClick={() => void removeBook(book)}
                >
                  <Trash2 size={12} />
                </button>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5 text-[10.5px] text-[var(--lt-muted)]">
                <span className="lt-chip">{book.chapter_count} 章</span>
                <span className="lt-chip">{book.page_count} 页</span>
                <span className="lt-chip">已读 {book.visited_pages} 页</span>
                {book.bookmarked_pages > 0 ? <span className="lt-chip">收藏 {book.bookmarked_pages}</span> : null}
              </div>
              <div className="mt-3 flex items-center justify-between gap-2">
                <span className="text-[10.5px] text-[var(--lt-muted)]">
                  {new Date(book.updated_at * 1000).toLocaleDateString()}
                </span>
                <Link href={`/tutor/books/${book.id}`} className="lt-btn lt-btn-primary lt-btn-sm">
                  打开阅读
                </Link>
              </div>
            </article>
          ))}
        </section>
      )}
    </div>
  );
}

export default function TutorBooksPage() {
  const flags = useFeatureFlags();
  if (!flags.tutorBooks) {
    return (
      <FeatureDisabled
        title="复习书入口已隐藏"
        description="本阶段复习书栏目暂时下线，已生成的复习书仍保留在本机数据中；错题本、今日训练与练习中心不受影响。如需恢复，可在本机配置 linkey_features.json 开启 tutor_books。"
      />
    );
  }
  return <TutorBooksPageInner />;
}
