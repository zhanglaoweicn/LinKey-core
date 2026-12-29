"use client";
/**
 * SolutionRecallDialog —— “这道题上次讲过”。
 *
 * 只做精确命中（规范化题干 hash）：相似题不合并，避免把差一个数字的题
 * 的上次答案搬过来。命中后展示上次讲解，并给“重新讲一遍”的出口。
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { History, Loader2, RotateCcw, X } from "lucide-react";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import RichMarkdownRenderer from "@/components/common/RichMarkdownRenderer";
import PhysicsAnimationDialog from "@/components/homework/PhysicsAnimationDialog";
import AnswerVerifyDialog from "@/components/homework/AnswerVerifyDialog";
import TeachingPlanDialog from "@/components/homework/TeachingPlanDialog";
import { apiFetch, apiUrl } from "@/shared/api/client";
import {
  assignSolutionAttribution,
  lookupSolutionCard,
  type SolutionCardRecord,
} from "@/lib/homework-api";

function formatWhen(ts?: number): string {
  if (!ts) return "";
  try {
    return new Date(ts * 1000).toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

export default function SolutionRecallDialog({
  open,
  questionText,
  childId,
  onClose,
  onRetry,
}: {
  open: boolean;
  questionText: string;
  childId?: string;
  onClose: () => void;
  /** “重新讲一遍”：调用方决定走原来的解题入口 */
  onRetry?: () => void;
}) {
  if (!open) return null;
  // key 让“换一道题再打开”时状态自动重置；fetch 放在子组件里，避免在
  // effect 里同步 setState（React 会把它当成级联渲染）。
  return (
    <RecallDialogBody
      key={questionText}
      questionText={questionText}
      childId={childId}
      onClose={onClose}
      onRetry={onRetry}
    />
  );
}

function RecallDialogBody({
  questionText,
  childId,
  onClose,
  onRetry,
}: {
  questionText: string;
  childId?: string;
  onClose: () => void;
  onRetry?: () => void;
}) {
  const [loading, setLoading] = useState(Boolean(questionText.trim()));
  const [card, setCard] = useState<SolutionCardRecord | null>(null);
  const [error, setError] = useState("");
  const [kpTitle, setKpTitle] = useState("");
  const [physicsOpen, setPhysicsOpen] = useState(false);
  const [verifyOpen, setVerifyOpen] = useState(false);
  const [planOpen, setPlanOpen] = useState(false);
  const [attrOpen, setAttrOpen] = useState(false);
  const [attrQuery, setAttrQuery] = useState("");
  const [attrCards, setAttrCards] = useState<
    Array<{ id: string; title?: string; subject?: string; grade?: string }>
  >([]);
  const [attrLoading, setAttrLoading] = useState(false);
  const [attrSaving, setAttrSaving] = useState("");
  const [attrError, setAttrError] = useState("");

  const kpId = useMemo(() => {
    const list = card?.kp_ids;
    if (!Array.isArray(list)) return "";
    return String(list.find((item) => typeof item === "string" && item.trim()) || "").trim();
  }, [card]);

  useEffect(() => {
    if (!kpId) return;
    let alive = true;
    apiFetch(apiUrl(`/api/knowledge-cards/${encodeURIComponent(kpId)}`))
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { found?: boolean; card?: { title?: string } } | null) => {
        if (alive && data?.found && data.card?.title) setKpTitle(data.card.title);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [kpId]);

  useEffect(() => {
    if (!attrOpen || attrCards.length) return;
    let alive = true;
    setAttrLoading(true);
    setAttrError("");
    apiFetch(apiUrl("/api/knowledge-cards"))
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { cards?: Array<{ id?: string; title?: string; subject?: string; grade?: string }> } | null) => {
        if (!alive) return;
        setAttrCards(
          (data?.cards ?? [])
            .filter((c) => typeof c.id === "string" && c.id)
            .map((c) => ({ id: c.id as string, title: c.title, subject: c.subject, grade: c.grade })),
        );
      })
      .catch(() => {
        if (alive) setAttrError("加载知识点列表失败，请重试。");
      })
      .finally(() => {
        if (alive) setAttrLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [attrOpen, attrCards.length]);

  const attrMatches = useMemo(() => {
    const q = attrQuery.trim().toLowerCase();
    const rows = q
      ? attrCards.filter((c) =>
          `${c.id} ${c.title || ""} ${c.subject || ""} ${c.grade || ""}`.toLowerCase().includes(q),
        )
      : attrCards;
    return rows.slice(0, 10);
  }, [attrCards, attrQuery]);

  const handleAssign = async (option: { id: string; title?: string }) => {
    if (!card || attrSaving) return;
    setAttrSaving(option.id);
    setAttrError("");
    try {
      const res = await assignSolutionAttribution({
        canonical_hash: card.canonical_hash,
        question_text: card.question_text,
        kp_ids: [option.id],
        note: "manual attribution from solution recall",
      });
      if (!res.ok) {
        setAttrError(res.error || "人工归因失败");
        return;
      }
      setCard((prev) =>
        prev ? { ...prev, kp_ids: [option.id], kp_source: "manual" } : prev,
      );
      setKpTitle(option.title || "");
      setAttrOpen(false);
      setAttrQuery("");
    } catch {
      setAttrError("人工归因失败，请重试。");
    } finally {
      setAttrSaving("");
    }
  };

  useEffect(() => {
    if (!questionText.trim()) return;
    let alive = true;
    lookupSolutionCard({ question_text: questionText, child_id: childId })
      .then((res) => {
        if (!alive) return;
        if (!res.ok) {
          setError(res.error || "查询上次讲解失败");
          return;
        }
        setCard(res.card ?? null);
      })
      .catch(() => {
        if (alive) setError("连接本地服务失败，请重试。");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [questionText, childId]);

  const when = useMemo(() => formatWhen(card?.updated_at || card?.created_at), [card]);

  return (
    <div
      className="lt-app lt-dialog-backdrop fixed inset-0 z-[100] flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="lt-card flex max-h-[88vh] w-full max-w-[680px] flex-col overflow-hidden p-0"
        role="dialog"
        aria-modal="true"
        aria-label="上次讲解"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start gap-3 border-b border-[var(--lt-line)] px-4 py-3">
          <History size={16} className="mt-0.5 flex-none text-[var(--lt-coral)]" />
          <div className="min-w-0 flex-1">
            <div className="text-[13.5px] font-semibold">
              {card?.match === "template"
                ? "同结构题型解答"
                : card?.match === "cloud_exact"
                  ? "云端已验证同题"
                  : "上次讲解"}
            </div>
            <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--lt-muted)]">
              {card?.match === "template"
                ? "云端有已验证的同结构例题；本题在本地重新求解并代回验算，未复用旧题答案。"
                : "同一道题讲过后留下的讲解；想换一种讲法可以重新讲一遍。"}
            </p>
            {card?.match === "fuzzy" ? (
              <p className="mt-1 text-[11px] leading-relaxed text-amber-700 dark:text-amber-300">
                题干和上次有轻微差异（相似度{" "}
                {Math.round((card.similarity ?? 0) * 100)}%），请先确认是同一道题。
              </p>
            ) : null}
            {card?.match === "cloud_exact" || card?.match === "template" ? (
              <div className="mt-1 space-y-0.5 text-[11px] leading-relaxed text-[var(--lt-teal)]">
                <p>
                  {card.match === "template"
                    ? "来自云端已验证同结构模板 · 本地重新求解并验算"
                    : "来自云端已验证同题"}
                  {card.verification_method ? ` · ${card.verification_method}` : ""}
                </p>
                {card.match === "template" && card.template_reference?.question_text ? (
                  <p className="text-[var(--lt-muted)]">
                    结构参考例题：{card.template_reference.question_text}
                  </p>
                ) : null}
                {card.verification_evidence ? (
                  <p className="text-[var(--lt-muted)]">核验：{card.verification_evidence}</p>
                ) : null}
              </div>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭"
            className="grid h-8 w-8 flex-none place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]"
          >
            <X size={16} />
          </button>
        </div>

        <div className="lt-scroll min-h-0 flex-1 overflow-y-auto px-4 py-3">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-10 text-[12.5px] text-[var(--lt-muted)]">
              <Loader2 size={15} className="animate-spin" /> 正在找这道题的上次讲解…
            </div>
          ) : error ? (
            <p className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
              {error}
            </p>
          ) : card ? (
            <div>
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--lt-muted)]">
                {when ? <span>{when}</span> : null}
                {card.hit_count > 0 ? <span>· 已看过 {card.hit_count} 次</span> : null}
                {card.subject ? <span>· {card.subject}</span> : null}
              </div>
              {kpId ? (
                <p className="mt-2 flex flex-wrap items-center gap-1.5 text-[11.5px] text-[var(--lt-muted)]">
                  <span>关联知识点：</span>
                  <Link
                    href={`/tutor/kp/${encodeURIComponent(kpId)}`}
                    className="font-medium text-[var(--lt-coral)] hover:underline"
                  >
                    {kpTitle || kpId}
                  </Link>
                  <span>· 看知识点详情与微课</span>
                  {card.kp_source === "manual" ? (
                    <span className="rounded bg-[var(--lt-surface-2)] px-1.5 py-0.5 text-[10.5px]">
                      人工归因
                    </span>
                  ) : null}
                </p>
              ) : (
                <div className="mt-2 rounded-lg border border-dashed border-[var(--lt-line)] px-3 py-2 text-[11.5px] text-[var(--lt-muted)]">
                  <div className="flex flex-wrap items-center gap-2">
                    <span>尚未关联知识点 · 已记为待归因</span>
                    <button
                      type="button"
                      onClick={() => {
                        setAttrOpen((v) => !v);
                        setAttrError("");
                      }}
                      className="lt-btn lt-btn-soft lt-btn-sm"
                    >
                      {attrOpen ? "收起" : "人工归因"}
                    </button>
                  </div>
                  {attrOpen ? (
                    <div className="mt-2 space-y-2">
                      <input data-voice="off"
                        value={attrQuery}
                        onChange={(event) => setAttrQuery(event.target.value)}
                        placeholder="搜索知识点名称或 ID"
                        aria-label="搜索知识点"
                        className="w-full rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2.5 py-1.5 text-[12px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
                      />
                      <TutorInputAssist
                        className="mt-1"
                        compact
                        showPhoto={false}
                        showImport={false}
                        onText={(text) => setAttrQuery(text)}
                      />
                      {attrError ? (
                        <p className="text-[11px] text-[var(--lt-coral)]">{attrError}</p>
                      ) : null}
                      {attrLoading ? (
                        <p className="text-[11px]">正在加载知识点…</p>
                      ) : attrMatches.length ? (
                        <div className="max-h-44 space-y-1 overflow-y-auto">
                          {attrMatches.map((option) => (
                            <button
                              key={option.id}
                              type="button"
                              disabled={Boolean(attrSaving)}
                              onClick={() => void handleAssign(option)}
                              className="flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-[11.5px] hover:bg-[var(--lt-surface-2)] disabled:opacity-60"
                            >
                              <span className="min-w-0 truncate text-[var(--lt-ink)]">
                                {option.title || option.id}
                              </span>
                              <span className="flex-none text-[10.5px] text-[var(--lt-muted)]">
                                {attrSaving === option.id ? "保存中…" : option.id}
                              </span>
                            </button>
                          ))}
                        </div>
                      ) : (
                        <p className="text-[11px]">没有匹配的知识点，换个关键词试试。</p>
                      )}
                    </div>
                  ) : null}
                </div>
              )}
              <p className="mt-2 rounded-lg bg-[var(--lt-surface-2)] px-3 py-2 text-[12px] leading-relaxed text-[var(--lt-muted)]">
                {card.question_text}
              </p>
              {card.answer ? (
                <p className="mt-2 rounded-lg border border-[var(--lt-coral)]/25 bg-[rgba(225,91,56,0.05)] px-3 py-2 text-[12.5px] text-[var(--lt-ink)]">
                  <span className="mr-1 font-medium text-[var(--lt-coral)]">答案</span>
                  <RichInlineMarkdown content={card.answer} />
                </p>
              ) : null}
              <div className="mt-3 text-[12.5px] leading-relaxed">
                <RichMarkdownRenderer
                  content={card.solution_text}
                  enableMath
                  enableCode
                  variant="compact"
                />
              </div>
            </div>
          ) : (
            <div className="py-8 text-center text-[12.5px] leading-relaxed text-[var(--lt-muted)]">
              没有找到这道题的上次讲解。
              <br />
              可以直接重新讲一遍。
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--lt-line)] px-4 py-3">
          {card?.solution_text ? (
            <button
              type="button"
              onClick={() => setPlanOpen(true)}
              className="lt-btn lt-btn-soft lt-btn-sm"
            >
              考点拆解与推荐
            </button>
          ) : null}
          {card?.solution_text ? (
            <button
              type="button"
              onClick={() => setVerifyOpen(true)}
              className="lt-btn lt-btn-soft lt-btn-sm"
            >
              交叉验证
            </button>
          ) : null}
          {card?.subject === "physics" && card.solution_text ? (
            <button
              type="button"
              onClick={() => setPhysicsOpen(true)}
              className="lt-btn lt-btn-soft lt-btn-sm"
            >
              生成物理过程动画
            </button>
          ) : null}
          <button type="button" onClick={onClose} className="lt-btn lt-btn-soft lt-btn-sm">
            关闭
          </button>
          {onRetry ? (
            <button
              type="button"
              onClick={() => {
                onClose();
                onRetry();
              }}
              className="lt-btn lt-btn-primary lt-btn-sm"
            >
              <RotateCcw size={12} />
              重新讲一遍
            </button>
          ) : null}
        </div>
      </div>
      <PhysicsAnimationDialog
        open={physicsOpen}
        initialQuestion={card?.question_text || questionText}
        initialSolution={card?.solution_text || ""}
        subject={card?.subject || "physics"}
        title={card?.question_text?.slice(0, 30) || "物理过程动画解析"}
        onClose={() => setPhysicsOpen(false)}
      />
      <AnswerVerifyDialog
        open={verifyOpen}
        questionText={card?.question_text || questionText}
        solutionText={card?.solution_text || ""}
        subject={card?.subject || "physics"}
        gradeBand={card?.grade_band}
        onClose={() => setVerifyOpen(false)}
      />
      <TeachingPlanDialog
        open={planOpen}
        questionText={card?.question_text || questionText}
        solutionText={card?.solution_text || ""}
        subject={card?.subject}
        gradeBand={card?.grade_band}
        onClose={() => setPlanOpen(false)}
      />
    </div>
  );
}
