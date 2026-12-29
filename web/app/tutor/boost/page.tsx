"use client";
/**
 * LinkTutor · 薄弱点提升（2026-11-26）。
 *
 * 从「最近最常错」点进来，把一个知识点变成可执行的三步：
 * 1. 诊断：先看这一类最近的错题；
 * 2. 练习：讲题 / 你来讲 / 3 道变式；
 * 3. 复测：进入该知识点的专项训练，连对 2 次回来看结果。
 *
 * 数据仍然来自本地错题本；不新增题库，也不改变原有调度。
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  ArrowLeft,
  ArrowRight,
  BookX,
  CheckCircle2,
  Loader2,
  Sparkles,
  Target,
} from "lucide-react";
import {
  errorTagLabels,
  fetchKgDiagnosis,
  listMistakes,
  listMistakeSummary,
  type KgDiagnosisResult,
  type MistakeEntry,
} from "@/lib/homework-api";
import { applySolveMode, startSolveInChat, REVIEW_SOLVE_MODES, type SolveModeId } from "@/lib/solve-modes";
import { setPendingPromptPayload, setActivePaper } from "@/lib/pending-prompt";
import { teachBackPrompt } from "@/lib/teach-back";
import { fmtDate } from "@/lib/tutor-format";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import SolveModePicker from "@/components/solve/SolveModePicker";
import KgDiagnosisCard from "@/components/knowledge/KgDiagnosisCard";

interface SummaryGroup {
  key: string;
  count: number;
  mistake_ids: string[];
}

function plainInlineVariables(text: string): string {
  return String(text || "").replace(/\$([A-Za-z0-9]{1,4})\$/g, "$1");
}

export default function TutorBoostPage() {
  const router = useRouter();
  const params = useSearchParams();
  const { t } = useTranslation();
  // 知识点直接来自 URL（(workspace) 布局已包 Suspense），不再先落到 state：
  // 从 state 转一手要多渲染一帧，也没必要。
  const knowledgePoint = params.get("kp") || "";
  const [items, setItems] = useState<MistakeEntry[]>([]);
  const [group, setGroup] = useState<SummaryGroup | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [kgDiagnosis, setKgDiagnosis] = useState<KgDiagnosisResult | null>(null);
  const [kgDiagLoading, setKgDiagLoading] = useState(false);
  // 讲题防连点：在途/已触发时禁用讲法按钮。
  const [explainingId, setExplainingId] = useState("");
  // "现在到期"按取数那一刻判定：判断留在数据落地的回调里，渲染期就不必调
  // Date.now（渲染期读时钟会让每次渲染结果都不同，React Compiler 无法缓存）。
  const [dueIds, setDueIds] = useState<string[]>([]);

  useEffect(() => {
    if (!knowledgePoint) return;
    let alive = true;
    setKgDiagLoading(true);
    void Promise.all([listMistakes(), listMistakeSummary()])
      .then(([list, summary]) => {
        if (!alive) return;
        const found = summary.groups.find((g) => g.key === knowledgePoint) ?? null;
        const ids = new Set(found?.mistake_ids ?? []);
        const active = list
          .filter((m) => m.status === "active")
          .filter((m) => found ? ids.has(m.id) : (m.knowledge_points ?? []).includes(knowledgePoint) || m.structure_title === knowledgePoint)
          .sort(
            (a, b) =>
              (a.mastery_probability ?? 0) - (b.mastery_probability ?? 0) ||
              (b.updated_at || b.created_at) - (a.updated_at || a.created_at),
          );
        setGroup(found);
        setItems(active);
        const tags = Array.from(new Set(active.flatMap((m) => m.error_tags ?? [])));
        void fetchKgDiagnosis({
          kp: knowledgePoint,
          subject: active[0]?.subject || "",
          question_text: active[0]?.question_text || "",
          error_tags: tags,
          mistake_ids: active.map((m) => m.id),
        }).then((diag) => {
          if (alive) setKgDiagnosis(diag);
        }).finally(() => {
          if (alive) setKgDiagLoading(false);
        });
        const nowSec = Date.now() / 1000;
        setDueIds(
          active
            .filter(
              (m) => !m.repetition?.next_review_at || m.repetition.next_review_at <= nowSec,
            )
            .map((m) => m.id),
        );
      })
      .catch(() => {
        if (alive) setError("薄弱点数据读取失败，请稍后重试。");
      })
      .finally(() => {
        if (alive) {
          setLoading(false);
          setKgDiagLoading(false);
        }
      });
    return () => {
      alive = false;
    };
  }, [knowledgePoint]);

  const due = useMemo(() => {
    const set = new Set(dueIds);
    return items.filter((m) => set.has(m.id));
  }, [items, dueIds]);

  const diagnosis = items.slice(0, 3);
  const resolvedCount = Math.max(0, (group?.count ?? items.length) - items.length);

  const explain = (m: MistakeEntry, mode: SolveModeId) => {
    // 防连点：startSolveInChat 同步跳转，但在途/重复点击时不重复触发。
    if (explainingId) return;
    setExplainingId(m.id);
    const said = m.source === "tutor_dialogue" ? "我当时卡在" : "我当时的作答";
    const context = [
      m.wrong_answer ? `${said}：${m.wrong_answer}` : "",
      m.error_tags?.length ? `我自己觉得的错因：${errorTagLabels(m.error_tags, t, "、")}` : "",
    ]
      .filter(Boolean)
      .join("\n");
    startSolveInChat(
      {
        mode,
        text: context ? `${m.question_text}\n${context}` : m.question_text,
        subject: m.subject,
      },
      (href) => router.push(href),
    );
  };

  const teachBack = (m: MistakeEntry) => {
    // 对齐画布的 explainTeachBack（2026-12-09）：「你来讲」属提示模式产物——
    // 不先 setAnswerMode("guided")，上一轮残留的过程/快答模式会让回复行为
    // 错位；来源卷可溯源时 setActivePaper 让讲解归档回原卷（讲完变“已讲”）。
    const paperSid = /^([^:]+):read_/.exec(m.source_page_id || "")?.[1];
    if (paperSid) setActivePaper(paperSid);
    applySolveMode("guided", m.question_text);
    setPendingPromptPayload({
      text: teachBackPrompt(m.question_text),
      capability: "deep_solve",
      paperSessionId: paperSid || undefined,
      hintTopic: m.question_text,
      subject: m.subject,
    });
    router.push("/tutor/chat");
  };

  // 没带 kp 时不会发起任何请求，`loading` 会一直是初值——这个分支必须排在前面。
  if (!knowledgePoint) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-empty">
          <span className="lt-empty-icon"><Target size={22} /></span>
          <div className="text-[14px] font-semibold">还没有选择薄弱点</div>
          <p className="text-[12px] text-[var(--lt-muted)]">从今日学习或错题本里点一个知识点开始。</p>
          <Link href="/tutor" className="lt-btn lt-btn-primary lt-btn-sm mt-1">返回今日</Link>
        </div>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
        <Loader2 size={16} className="animate-spin" /> 正在整理这个薄弱点…
      </div>
    );
  }

  if (error) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-empty">
          <span className="lt-empty-icon"><BookX size={22} /></span>
          <div className="text-[14px] font-semibold">薄弱点暂时打不开</div>
          <p className="text-[12px] text-[var(--lt-muted)]">{error}</p>
          <Link href="/tutor" className="lt-btn lt-btn-soft lt-btn-sm mt-1">返回今日</Link>
        </div>
      </div>
    );
  }

  const trainingHref = due.length
    ? `/tutor/training?kp=${encodeURIComponent(knowledgePoint)}`
    : items.length ? `/tutor/mistakes?practice=${encodeURIComponent(items[0].id)}` : "/tutor/practice";
  const trainingLabel = due.length ? "开始专项训练" : items.length ? "练同类题" : "去练习中心";

  return (
    <div className="lt-page lt-page-narrow lt-scroll">
      <header className="lt-page-head">
        <div>
          <Link href="/tutor" className="lt-link inline-flex items-center gap-1 text-[11.5px]">
            <ArrowLeft size={12} /> 返回今日
          </Link>
          <p className="lt-eyebrow mt-2">薄弱点提升</p>
          <h1 className="lt-h1 mt-1">{knowledgePoint}</h1>
          <p className="lt-sub">先找到容易出错的那一步。独立答对两次，再把方法讲清楚，就完成订正了。</p>
        </div>
        <Link
          href={trainingHref}
          className="lt-btn lt-btn-primary"
        >
          <Target size={14} /> {trainingLabel}
          <ArrowRight size={13} />
        </Link>
      </header>

      <section className="grid grid-cols-3 gap-2.5">
        {([
          ["还要练", items.length],
          ["今天要复习", due.length],
          ["已过关", resolvedCount],
        ] as Array<[string, number]>).map(([label, value]) => (
          <div key={label} className="lt-stat !gap-1 !px-3.5 !py-3">
            <div className="lt-stat-num !text-[24px]">{value}</div>
            <div className="lt-stat-label">{label}</div>
          </div>
        ))}
      </section>

      <KgDiagnosisCard diagnosis={kgDiagnosis} loading={kgDiagLoading} />

      <section className="lt-card p-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-[rgba(225,91,56,0.10)] text-[var(--lt-coral)]">
            <Sparkles size={16} />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-[13.5px] font-semibold">第一步：先诊断</h2>
            <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--lt-muted)]">
              看最近的 {Math.min(3, items.length)} 道错题，先判断问题在概念、方法、审题还是计算。
            </p>
          </div>
        </div>

        {diagnosis.length === 0 ? (
          <div className="mt-3 rounded-xl bg-[var(--lt-surface-2)] px-3 py-3 text-[12px] text-[var(--lt-muted)]">
            这个知识点暂时没有待复习的错题。可以去练习中心选一道题试试。
          </div>
        ) : (
          <div className="mt-3 space-y-2.5">
            {diagnosis.map((m, index) => (
              <article key={m.id} className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="lt-serial !h-6 !min-w-6 !rounded-lg !text-[11px]">{index + 1}</span>
                  <span className="lt-chip" data-tone="neutral">{t(`subject.${m.subject || "other"}`)}</span>
                  {m.error_tags?.length ? (
                    <span className="lt-chip" data-tone="amber">
                      {errorTagLabels(m.error_tags.slice(0, 2), t, " · ")}
                    </span>
                  ) : null}
                  <span className="ml-auto text-[10px] text-[var(--lt-muted)]">
                    {fmtDate(m.updated_at || m.created_at)}
                  </span>
                </div>
                <div className="mt-2 line-clamp-3 text-[12.5px] leading-relaxed text-[var(--lt-ink)]">
                  <RichInlineMarkdown content={plainInlineVariables(m.question_text)} />
                </div>
                {m.wrong_answer ? (
                  <div className="mt-1 text-[11px] text-[var(--lt-muted)]">
                    当时的作答：<RichInlineMarkdown content={plainInlineVariables(m.wrong_answer)} />
                  </div>
                ) : null}
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  <SolveModePicker
                    variant="row"
                    modes={REVIEW_SOLVE_MODES}
                    disabled={Boolean(explainingId)}
                    onSelect={(mode) => explain(m, mode)}
                  />
                  <button type="button" onClick={() => teachBack(m)} className="lt-btn lt-btn-soft lt-btn-sm">
                    你来讲
                  </button>
                  <Link
                    href={`/tutor/mistakes?practice=${encodeURIComponent(m.id)}`}
                    className="lt-btn lt-btn-soft lt-btn-sm"
                  >
                    练相似题
                  </Link>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="lt-card p-4">
        <h2 className="flex items-center gap-1.5 text-[13.5px] font-semibold">
          <CheckCircle2 size={15} className="text-[var(--lt-green)]" />
          第二步：专项训练 + 复测
        </h2>
        <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
          {due.length ? `今天有 ${due.length} 道「${knowledgePoint}」需要复习。做完后，试着说出关键步骤。`
            : items.length ? "今天没有到期的题。想继续练，可以选同类题试试。" : "今天没有到期的题。"}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <Link
            href={trainingHref}
            className="lt-btn lt-btn-primary lt-btn-sm"
          >
            {trainingLabel} <ArrowRight size={12} />
          </Link>
          <Link href="/tutor/mistakes" className="lt-btn lt-btn-soft lt-btn-sm">
            回错题本
          </Link>
        </div>
      </section>
    </div>
  );
}
