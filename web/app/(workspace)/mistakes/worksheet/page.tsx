"use client";
/**
 * /mistakes/worksheet — 错题练习卷（对标竞品功能3：错题自动组卷 → 打印）。
 *
 * 从错题本勾选错题 → 本页渲染可打印的练习卷：题目按知识点分组重排、
 * 选择题带选项、解答题留作答空间；末尾附答案页（家长对照批改）。
 * 浏览器打印（Ctrl+P / window.print）即可出纸面卷——错题重练不必盯屏幕。
 */

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, Loader2, Printer } from "lucide-react";
import { useTranslation } from "react-i18next";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import {
  listMistakes,
  mistakeSnapshotUrl,
  type MistakeEntry,
} from "@/lib/homework-api";

export default function MistakeWorksheetPage() {
  const { t } = useTranslation();
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [showAnswers, setShowAnswers] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const ids = new URLSearchParams(window.location.search).get("ids") || "";
        const wanted = new Set(ids.split(",").filter(Boolean));
        const all = await listMistakes();
        if (!cancelled) setMistakes(all.filter((m) => wanted.has(m.id)));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // 按知识点结构分组，同组的题排在相邻位置——纸面练习也按弱项聚簇
  const grouped = useMemo(() => {
    const groups = new Map<string, MistakeEntry[]>();
    for (const m of mistakes) {
      const key = m.structure_title || (m.knowledge_points ?? [])[0] || t("Ungrouped");
      const list = groups.get(key) ?? [];
      list.push(m);
      groups.set(key, list);
    }
    return Array.from(groups.entries()).sort((a, b) => b[1].length - a[1].length);
  }, [mistakes, t]);

  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 p-10 text-[13px] text-[var(--muted-foreground)]">
        <Loader2 size={16} className="animate-spin" />
        {t("Loading…")}
      </div>
    );
  }

  if (mistakes.length === 0) {
    return (
      <div className="p-10 text-center text-[13px] text-[var(--muted-foreground)]">
        {t("No mistakes selected. Go back and tick some first.")}
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-[760px] p-4 print:max-w-none print:p-0">
      {/* 屏内工具条（打印时隐藏） */}
      <div className="mb-4 flex items-center justify-between print:hidden">
        <button
          type="button"
          onClick={() => router.back()}
          className="flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-2 text-[13px] text-[var(--muted-foreground)]"
        >
          <ArrowLeft size={14} />
          {t("Back")}
        </button>
        <span className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAnswers((v) => !v)}
            className="rounded-lg border border-[var(--border)] px-3 py-2 text-[13px] text-[var(--muted-foreground)]"
          >
            {showAnswers ? t("Hide answers") : t("Show answer page")}
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-2 text-[13px] font-medium text-[var(--primary-foreground)]"
          >
            <Printer size={14} />
            {t("Print worksheet")}
          </button>
        </span>
      </div>

      {/* 练习卷本体（打印区域） */}
      <article className="rounded-xl border border-[var(--border)] bg-white p-8 text-black print:rounded-none print:border-none print:p-0">
        <header className="border-b border-black/20 pb-3 text-center">
          <h1 className="text-[18px] font-bold">{t("Practice worksheet — mistake re-drill")}</h1>
          <p className="mt-1 text-[12px] text-black/60">
            {t("{{count}} problems · Name: ____________  Date: ____________", { count: mistakes.length })}
          </p>
        </header>
        {grouped.map(([key, items]) => (
          <section key={key} className="mt-5">
            <h2 className="mb-2 bg-black/5 px-2 py-1 text-[13px] font-semibold">{key}</h2>
            {items.map((m, i) => {
              const options = m.options ?? {};
              return (
                <div key={m.id} className="mb-5 break-inside-avoid">
                <div className="text-[13.5px] leading-relaxed">
                  <RichInlineMarkdown content={m.question_latex || m.question_text} />
                </div>
                  {Object.keys(options).length ? (
                    <ol className="mt-1.5 grid grid-cols-1 gap-1 pl-6 text-[13px] sm:grid-cols-2">
                      {Object.entries(options).map(([letter, body]) => (
                        <li key={letter}>
                          <span className="font-semibold">{letter}.</span> {body}
                        </li>
                      ))}
                    </ol>
                  ) : null}
                  {/* 选择题答题括号；解答题留书写空间 */}
                  {Object.keys(options).length ? (
                    <p className="mt-1 text-[13px]">（　　）</p>
                  ) : (
                    <div className="mt-3 h-24 border-b border-dashed border-black/25 print:h-32" />
                  )}
                  {m.snapshot_path ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={mistakeSnapshotUrl(m.id)}
                      alt={t("Mistake snapshot")}
                      className="mt-2 max-h-40 rounded border border-black/10"
                    />
                  ) : null}
                </div>
              );
            })}
          </section>
        ))}

        {/* 答案页：默认屏内可见、打印时独立成段（家长对照批改用） */}
        <section className={`mt-8 border-t-2 border-black/30 pt-4 ${showAnswers ? "" : "hidden print:block"}`}>
          <h2 className="mb-3 text-[15px] font-bold">{t("Answer page (for parents)")}</h2>
          {mistakes.map((m, i) => (
            <p key={m.id} className="mb-2 text-[12.5px] leading-relaxed">
              <span className="font-semibold">{i + 1}.</span>{" "}
              {m.correct_answer ? (
                <>
                  {t("Answer")}：{m.correct_answer}
                  {m.mistake_analysis ? `　—　${m.mistake_analysis}` : ""}
                </>
              ) : (
                <span className="text-black/50">{t("Not graded yet — check with your teacher.")}</span>
              )}
            </p>
          ))}
        </section>
      </article>
    </div>
  );
}
