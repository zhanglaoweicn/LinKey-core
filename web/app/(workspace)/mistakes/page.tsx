"use client";
/**
 * /mistakes — 错题本（阶段 A）。
 *
 * 数据源：/api/homework/mistakes（全字段列表）+ /homework/mistakes/summary
 * （按结构卡/知识点聚合）。错题全学科可收：理科题走自动判错入库，文科题
 * 走学生自报（needs_review 待确认）——来源标记决定卡片上的确认徽标。
 *
 * 讲解交接：每条错题"去对话讲解"→ pending payload（题面）→ /chat，
 * 与拍题页同一交接管线。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Clapperboard, Ellipsis, FileText, Shapes } from "lucide-react";
import { useTranslation } from "react-i18next";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { EmptyState } from "@/shared/ui/EmptyState";
import { setPendingPromptPayload } from "@/lib/pending-prompt";
import { buildSolvePrompt, type SolveModeId } from "@/lib/solve-modes";
import {
  listMistakes,
  listMistakeSummary,
  mistakeSnapshotUrl,
  problemKpLabels,
  type MistakeEntry,
  type MistakeGroup,
  errorTagLabels,
} from "@/lib/homework-api";

function fmtDate(ts: number): string {
  if (!ts) return "";
  try {
    return new Date(ts * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  } catch {
    return "";
  }
}

/** 讲解入口：主操作对话解题，画图/视频/详情收进「更多」菜单（行内降噪）。 */
function SolveActions({
  text,
  subject,
  open,
  onToggleDetail,
}: {
  text: string;
  subject?: string;
  open: boolean;
  onToggleDetail: () => void;
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);
  const go = (capability: string) => {
    setMenuOpen(false);
    // 2026-12-11：这里原来对所有讲法都发「请一步一步讲这道题」——点"动画解题"
    // 或"生成视频"只是换了能力标记，指令还是解题，模型于是按解题回答。
    // 统一走 lib/solve-modes 的文案，一个入口一种讲法。
    setPendingPromptPayload({
      text: buildSolvePrompt(capability as SolveModeId, { text }),
      capability: capability === "guided" ? "deep_solve" : capability,
      tools: [],
      subject,
    });
    router.push("/chat");
  };
  return (
    <span className="relative flex shrink-0 items-center gap-1.5">
      <button
        type="button"
        onClick={() => go("deep_solve")}
        className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-[12px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95"
      >
        {t("Chat solve")}
      </button>
      <button
        type="button"
        aria-label={t("More actions")}
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        onClick={() => setMenuOpen((v) => !v)}
        className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
      >
        <Ellipsis size={15} />
      </button>
      {menuOpen ? (
        <div
          role="menu"
          className="absolute right-0 top-9 z-20 w-[132px] rounded-lg border border-[var(--border)] bg-[var(--popover)] p-1 shadow-lg"
        >
          <button
            type="button"
            role="menuitem"
            onClick={() => go("visualize")}
            className="flex w-full items-center gap-1.5 rounded-md px-2 py-1.5 text-left text-[12px] text-[var(--foreground)] hover:bg-[var(--muted)]"
          >
            <Shapes size={12} strokeWidth={2} />
            {t("Diagram solve")}
          </button>
          <button
            type="button"
            role="menuitem"
            onClick={() => go("video_lesson")}
            className="flex w-full items-center gap-1.5 rounded-md px-2 py-1.5 text-left text-[12px] text-[var(--foreground)] hover:bg-[var(--muted)]"
          >
            <Clapperboard size={12} strokeWidth={2} />
            {t("Video solve")}
          </button>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setMenuOpen(false);
              onToggleDetail();
            }}
            className="flex w-full items-center gap-1.5 rounded-md px-2 py-1.5 text-left text-[12px] text-[var(--foreground)] hover:bg-[var(--muted)]"
          >
            {open ? t("Collapse") : t("Detail")}
          </button>
        </div>
      ) : null}
    </span>
  );
}

export default function MistakesPage() {
  const { t } = useTranslation();
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [groups, setGroups] = useState<MistakeGroup[]>([]);
  const [subjects, setSubjects] = useState<string[]>([]);
  const [activeGroup, setActiveGroup] = useState<string>("");
  const [expandedId, setExpandedId] = useState<string>("");
  const [selectMode, setSelectMode] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [list, summary] = await Promise.all([
        listMistakes(),
        listMistakeSummary(),
      ]);
      setMistakes(list);
      setGroups(summary.groups);
      setSubjects(summary.subjects);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const byId = useMemo(() => new Map(mistakes.map(m => [m.id, m])), [mistakes]);
  const visible = useMemo(() => {
    if (!activeGroup) return mistakes;
    const ids = new Set(groups.find(g => g.key === activeGroup)?.mistake_ids ?? []);
    return mistakes.filter(m => ids.has(m.id));
  }, [activeGroup, groups, mistakes]);

  return (
    <div className="mx-auto flex h-full w-full max-w-[880px] flex-col gap-5 overflow-y-auto p-4 pb-16">
      <header className="flex flex-col gap-1">
        <h1 className="text-[20px] font-semibold">{t("Mistake notebook")}</h1>
        <p className="text-[13px] text-[var(--muted-foreground)]">
          {t("Wrong answers, gathered by knowledge point")}
        </p>
      </header>

      {loading ? (
        <div className="flex flex-col gap-2.5" aria-busy="true">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-[76px] animate-pulse rounded-xl bg-[var(--muted)]" />
          ))}
        </div>
      ) : null}

      {!loading && mistakes.length === 0 ? (
        <EmptyState
          title={t("No mistakes yet")}
          description={t("Solve problems and they will appear here.")}
        />
      ) : null}

      {/* 知识点聚合（薄弱优先：错题数降序） */}
      {groups.length > 0 ? (
        <section className="flex flex-col gap-2">
          <h2 className="text-[14px] font-medium">{t("By knowledge point")}</h2>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <button
              type="button"
              onClick={() => setActiveGroup("")}
              className={`flex items-center justify-between rounded-xl border p-3 text-left transition-colors ${
                !activeGroup
                  ? "border-[var(--primary)] bg-[var(--primary)]/[0.08]"
                  : "border-[var(--border)] hover:bg-[var(--muted)]/40"
              }`}
            >
              <span className="text-[13.5px] font-medium">{t("All mistakes")}</span>
              <span className="text-[13px] text-[var(--muted-foreground)]">{mistakes.length}</span>
            </button>
            {groups.map((g) => (
              <button
                key={g.key}
                type="button"
                onClick={() => setActiveGroup(g.key === activeGroup ? "" : g.key)}
                className={`flex items-center justify-between rounded-xl border p-3 text-left transition-colors ${
                  activeGroup === g.key
                    ? "border-[var(--primary)] bg-[var(--primary)]/[0.08]"
                    : "border-[var(--border)] hover:bg-[var(--muted)]/40"
                }`}
              >
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="truncate text-[13.5px] font-medium">{g.key}</span>
                  <span className="text-[11.5px] text-[var(--muted-foreground)]">
                    {g.subjects.map(s => t(`subject.${s}`)).join(" · ")}
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-1.5">
                  {g.needs_review > 0 ? (
                    <span className="rounded-full bg-amber-500/15 px-1.5 py-0.5 text-[10.5px] font-medium text-amber-600">
                      {t("{{count}} to confirm", { count: g.needs_review })}
                    </span>
                  ) : null}
                  <span className="text-[13px] font-semibold text-[var(--foreground)]">{g.count}</span>
                </span>
              </button>
            ))}
          </div>
        </section>
      ) : null}

      {/* 错题列表 */}
      {visible.length > 0 ? (
        <section className="flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[14px] font-medium">{t("All mistakes")}</h2>
            {/* 对标竞品功能3：错题自动组卷——勾选错题生成可打印练习卷 */}
            <span className="flex items-center gap-1.5">
              {selectMode ? (
                <>
                  <button
                    type="button"
                    onClick={() => {
                      setSelectMode(false);
                      setSelected(new Set());
                    }}
                    className="rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-[12px] text-[var(--muted-foreground)]"
                  >
                    {t("Cancel")}
                  </button>
                  <button
                    type="button"
                    disabled={selected.size === 0}
                    onClick={() =>
                      router.push(`/mistakes/worksheet?ids=${encodeURIComponent(Array.from(selected).join(","))}`)
                    }
                    className="flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-[12px] font-medium text-[var(--primary-foreground)] disabled:opacity-50"
                  >
                    <FileText size={13} />
                    {t("Generate worksheet ({{count}})", { count: selected.size })}
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  onClick={() => setSelectMode(true)}
                  className="flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                >
                  <FileText size={13} />
                  {t("Build worksheet")}
                </button>
              )}
            </span>
          </div>
          {selectMode ? (
            <p className="text-[12px] text-[var(--muted-foreground)]">
              {t("Tick the mistakes to include, then generate a printable practice sheet.")}
            </p>
          ) : null}
          {visible.map((m) => {
            const kps = (m.knowledge_points ?? []).slice(0, 3);
            const open = expandedId === m.id;
            const options = m.options ?? {};
            const checked = selected.has(m.id);
            return (
              <article
                key={m.id}
                className={`flex flex-col gap-2 rounded-xl border p-4 transition-colors ${
                  selectMode && checked
                    ? "border-[var(--primary)] bg-[var(--primary)]/[0.06]"
                    : "border-[var(--border)]"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-[12.5px] text-[var(--muted-foreground)]">
                    {selectMode ? (
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => {
                          setSelected((prev) => {
                            const next = new Set(prev);
                            if (next.has(m.id)) next.delete(m.id);
                            else next.add(m.id);
                            return next;
                          });
                        }}
                        className="size-4 accent-[var(--primary)]"
                        aria-label={t("Select this mistake")}
                      />
                    ) : null}
                    {t(`subject.${m.subject}`)}
                    {m.structure_title ? (
                      <span className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11px] text-[var(--primary)]">
                        {m.structure_title}
                      </span>
                    ) : null}
                    <span>{fmtDate(m.updated_at || m.created_at)}</span>
                  </span>
                  <span className="flex items-center gap-2">
                    {m.teacher_verdict === "incorrect" ? (
                      <span className="rounded-full bg-red-500/15 px-1.5 py-0.5 text-[10.5px] font-medium text-red-500">
                        {t("Teacher marked wrong")}
                      </span>
                    ) : null}
                    {m.needs_review ? (
                      <span className="rounded-full bg-amber-500/15 px-1.5 py-0.5 text-[10.5px] font-medium text-amber-600">
                        {t("To confirm")}
                      </span>
                    ) : null}
                    <SolveActions
                      text={m.question_text}
                      subject={m.subject}
                      open={open}
                      onToggleDetail={() => setExpandedId(open ? "" : m.id)}
                    />
                  </span>
                </div>
                <div className="text-[13.5px] leading-relaxed">
                  <RichInlineMarkdown content={m.question_latex || m.question_text} />
                </div>
                {Object.keys(options).length ? (
                  <ul className="space-y-0.5 text-[13px] text-[var(--muted-foreground)]">
                    {Object.entries(options).map(([letter, body]) => (
                      <li key={letter}>
                        <span className="font-semibold text-[var(--foreground)]">{letter}.</span>{" "}
                        <RichInlineMarkdown content={body} />
                      </li>
                    ))}
                  </ul>
                ) : null}
                {m.teacher_comment ? (
                  <p className="text-[12px] text-red-500/90">✎ {m.teacher_comment}</p>
                ) : null}
                {kps.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {kps.map((k) => (
                      <span
                        key={k}
                        className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11px] text-[var(--primary)]"
                      >
                        {k}
                      </span>
                    ))}
                  </div>
                ) : null}
                {open ? (
                  <div className="flex flex-col gap-2 border-t border-[var(--border)] pt-2 text-[13px]">
                    {m.snapshot_path ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={mistakeSnapshotUrl(m.id)}
                        alt={t("Mistake snapshot")}
                        className="max-h-56 w-fit rounded-lg border border-[var(--border)]"
                      />
                    ) : null}
                    {m.mistake_analysis ? (
                      <p className="rounded-lg bg-[var(--muted)]/50 p-2 text-[12.5px]">
                        <span className="text-[var(--muted-foreground)]">{t("Why you got it wrong")}：</span>
                        {m.mistake_analysis}
                      </p>
                    ) : null}
                    {(m.option_diagnoses ?? []).length > 0 ? (
                      <div>
                        <span className="text-[var(--muted-foreground)]">{t("Per-option diagnosis")}：</span>
                        <ul className="mt-1 space-y-0.5 text-[12.5px]">
                          {m.option_diagnoses!.map((d, i) => (
                            <li key={i}>
                              {d.option ? <span className="font-semibold">{d.option}：</span> : null}
                              {d.note}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                    {m.wrong_answer ? (
                      <p>
                        <span className="text-[var(--muted-foreground)]">{t("Your answer")}：</span>
                        {m.wrong_answer}
                      </p>
                    ) : null}
                    {m.correct_answer ? (
                      <p>
                        <span className="text-[var(--muted-foreground)]">{t("Correct answer")}：</span>
                        {m.correct_answer}
                      </p>
                    ) : null}
                    {(m.error_tags ?? []).length > 0 ? (
                      <p>
                        <span className="text-[var(--muted-foreground)]">{t("Error type")}：</span>
                        {errorTagLabels(m.error_tags, t)}
                      </p>
                    ) : null}
                  </div>
                ) : null}
              </article>
            );
          })}
        </section>
      ) : null}
    </div>
  );
}

// problemKpLabels re-exported for future list filtering; keeps tree-shaking honest.
void problemKpLabels;
