"use client";
/**
 * /papers — 试题集（v4 原卷档案架，左侧工作台入口）。
 *
 * 后端 V10.1：一次拍照/上传会话 = 一份作业/一张试卷（data/homework_sessions，
 * 30 天档案期）。列表端点 GET /api/homework/sessions 返回归档摘要；展开取
 * GET /api/homework/session/{sid} 的整卷题目，每题带三形态讲解交接
 * （对话 / 画图 / 视频），与拍题页同一 handoff 管线。
 *
 * 2026-11-13 对标竞品三大功能补齐：
 * - 还原空白卷（一键清除手写字迹：读题手写区+批注位合成蒙版 inpaint）
 * - 整卷自动批改（已写答案逐题三重验证判分，判错自动入错题本；老师勾自动标已讲）
 * - 框选错题（原卷上叠加自动识别的题框，点选批量收进错题本，快照落图）
 * - 选择题结构化选项展示 + 整卷一键练（静默入题库 → 题库练习器）
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Eraser,
  Loader2,
  ListChecks,
  Printer,
  ScanLine,
  Sparkles,
  MapPin,
  XCircle,
  Pencil,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  blankPaper,
  editSessionProblem,
  fetchHomeworkSession,
  gradePage,
  markProblemVerdict,
  saveMistake,
  seededitClean,
  type HomeworkPaperProblem,
  type HomeworkSessionPage,
} from "@/lib/homework-api";
import { apiFetch, apiUrl } from "@/lib/api";
import { setPendingPromptPayload, setActivePaper } from "@/lib/pending-prompt";
import { buildSolvePrompt, type SolveModeId } from "@/lib/solve-modes";
import { notify } from "@/lib/notifications";
import { upsertNotebookEntry } from "@/lib/notebook-api";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { EmptyState } from "@/shared/ui/EmptyState";
import { cleanPaperTitle } from "@/lib/paper-title";

interface PaperSummary {
  id: string;
  name?: string;
  reads?: number;
  problem_count?: number;
  subjects?: string[];
  bands?: string[];
  created_at?: number;
  finished?: boolean;
}

interface GradeItem {
  id?: string;
  correct?: boolean | null;
  needs_review?: boolean;
  explanation?: string;
  mistake_id?: string;
  skipped?: string;
}

function fmtDate(ts?: number): string {
  if (!ts) return "";
  try {
    return new Date(ts * 1000).toLocaleDateString(undefined, {
      month: "numeric",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

/** bbox（0-1000 栅格 [x,y,w,h]）→ 原图上叠加框的百分比样式。
 *  兼容 0-1 归一化小数（读题响应原样格式）——全值 ≤1.5 时先 ×1000
 *  （与后端 _rects 同判据），否则整框会塌成左上角一个点。 */
function bboxStyle(bbox?: number[] | null): React.CSSProperties | null {
  if (!bbox || bbox.length !== 4) return null;
  let [x, y, w, h] = bbox;
  if (Math.max(Math.abs(x), Math.abs(y), Math.abs(w), Math.abs(h)) <= 1.5) {
    x *= 1000; y *= 1000; w *= 1000; h *= 1000;
  }
  return {
    left: `${Math.max(0, x / 10)}%`,
    top: `${Math.max(0, y / 10)}%`,
    width: `${Math.min(100, w / 10)}%`,
    height: `${Math.min(100, h / 10)}%`,
  };
}

export default function PapersPage() {
  const { t } = useTranslation();
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [papers, setPapers] = useState<PaperSummary[]>([]);
  // 学科筛选（2026-11-15）：数据源 list_sessions 的 subjects（每卷可多科），
  // chips 从现有卷动态收集；"all" = 不筛。
  const [subjectFilter, setSubjectFilter] = useState<string>("all");
  const [bandFilter, setBandFilter] = useState<string>("all");
  const [expanded, setExpanded] = useState("");
  const [detail, setDetail] = useState<HomeworkPaperProblem[] | null>(null);
  const [detailPages, setDetailPages] = useState<HomeworkSessionPage[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [importingPaper, setImportingPaper] = useState("");
  const [activePage, setActivePage] = useState(0);
  const [blankLoading, setBlankLoading] = useState(false);
  const [blankImage, setBlankImage] = useState<{ n: number; image: string } | null>(null);
  const [grading, setGrading] = useState(false);
  const [gradeResults, setGradeResults] = useState<Record<string, GradeItem>>({});
  const [boxMode, setBoxMode] = useState(false);
  const [boxSelected, setBoxSelected] = useState<Set<number>>(new Set());
  // 手动标对错（老师判等兜底：框选模式点选 → 判错入库 / 标对出队）
  const [verdictSaving, setVerdictSaving] = useState<"incorrect" | "correct" | "">("");
  // 云端清理手写（Seedream 图生图编辑，对褪色红批/重叠手写的补位路线）
  const [seededitLoading, setSeededitLoading] = useState(false);
  const [savedProblems, setSavedProblems] = useState<Set<string>>(new Set());
  // 手动修正读题结果（题干/选项/手写作答识别错了就改）
  const [editingProblem, setEditingProblem] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<{ text: string; options: Record<string, string> } | null>(null);
  const [editSaving, setEditSaving] = useState(false);
  // 原卷/空白卷对照视图 + 知识点讲解弹卡（题面 kp 点击直达）
  const [blankView, setBlankView] = useState(false);
  // traps 原样存后端形态（{trap, fix} 对象数组），渲染时统一展开
  const [kpHint, setKpHint] = useState<{ key: string; title: string; oneLiner: string; traps: Array<string | { trap: string; fix?: string }>; coverage: string[] } | null>(null);
  const [kpLoading, setKpLoading] = useState("");
  // 原卷知识点标注层（2026-11-14）：把每题的 kp 标签按 bbox 贴到原卷图上，
  // 点芯片同样弹 structure-hint 讲解卡——学生看原卷照片就知道每块区域考什么
  const [kpAnnotate, setKpAnnotate] = useState(false);
  const [kpHintSource, setKpHintSource] = useState<"card" | "overlay">("card");

  /** 知识点讲解卡：点击题面 kp 标签 → structure_hint（讲解/陷阱/覆盖自检） */
  const openKpHint = useCallback(
    async (hintKey: string, questionText: string, label: string, source: "card" | "overlay" = "card") => {
      const key = hintKey || label;
      if (kpHint?.key === key && kpHintSource === source) {
        setKpHint(null);
        return;
      }
      setKpHintSource(source);
      setKpLoading(key);
      try {
        const res = (await (
          await apiFetch(apiUrl("/api/homework/structure-hint"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            // kp 标签随匹配文本一起下发:长题干与触发词字面错位时,
            // 标签是最直接的判型信号(2026-11-14)
            body: JSON.stringify({ question_text: questionText, subject: "math", kp_label: label }),
          })
        ).json()) as {
          ok?: boolean;
          hint?: { structure_id?: string; title?: string; one_liner?: string; traps?: string[]; coverage_check?: string[] } | null;
        };
        const hint = res.hint;
        setKpHint({
          key,
          title: hint?.title || label,
          oneLiner: hint?.one_liner || "",
          traps: hint?.traps ?? [],
          coverage: hint?.coverage_check ?? [],
        });
      } catch (err) {
        // 错误必须可见:静默吞掉会让"点了没反应"成为无解之谜
        setKpHint({
          key,
          title: label,
          oneLiner: err instanceof Error ? err.message : String(err),
          traps: [],
          coverage: [],
        });
      } finally {
        setKpLoading("");
      }
    },
    [kpHint, kpHintSource],
  );

  const startEdit = useCallback((problem: HomeworkPaperProblem) => {
    setEditingProblem(problem.text);
    setEditDraft({
      text: problem.text,
      options: { ...(problem.options ?? {}) },
    });
  }, []);

  const saveEdit = useCallback(
    async (paperId: string, problem: HomeworkPaperProblem) => {
      if (!editDraft) return;
      setEditSaving(true);
      try {
        const res = await editSessionProblem({
          session_id: paperId,
          problem_text: problem.text,
          question_text: editDraft.text,
          options: editDraft.options,
        });
        if (res.ok) {
          setDetail((prev) =>
            (prev ?? []).map((p) =>
              p.text === problem.text
                ? { ...p, text: editDraft.text, options: editDraft.options }
                : p,
            ),
          );
          setEditingProblem(null);
          notify(t("Problem updated."), { tone: "success" });
        } else {
          notify(res.error || t("Save failed."), { tone: "error" });
        }
      } finally {
        setEditSaving(false);
      }
    },
    [editDraft, t],
  );

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = (await (await fetch("/api/homework/sessions")).json()) as { archives?: PaperSummary[] };
        if (!cancelled) setPapers(res.archives ?? []);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  /** 判错/标对后刷新档案列表与当前展开卷（错题标签/状态变化需要回读）。
   *  注意保留展开状态与页选择——不重置（区别于 toggle 的全新展开）。 */
  const refreshPapers = useCallback(async () => {
    try {
      const res = (await (await fetch("/api/homework/sessions")).json()) as { archives?: PaperSummary[] };
      setPapers(res.archives ?? []);
      if (expanded) {
        const detail = await fetchHomeworkSession(expanded);
        setDetail(detail.ok ? detail.problems ?? [] : []);
        setDetailPages(detail.pages ?? []);
      }
    } catch {
      // 刷新失败不阻塞交互（下次展开自会重读）
    }
  }, [expanded]);

  const toggle = useCallback(
    async (id: string) => {
      if (expanded === id) {
        setExpanded("");
        setDetail(null);
        setDetailPages([]);
        return;
      }
      setExpanded(id);
      setDetail(null);
      setDetailPages([]);
      setDetailLoading(true);
      setBlankImage(null);
      setBoxMode(false);
      setBoxSelected(new Set());
      setGradeResults({});
      setActivePage(0);
      try {
        const res = await fetchHomeworkSession(id);
        setDetail(res.ok ? res.problems ?? [] : []);
        setDetailPages(res.pages ?? []);
      } finally {
        setDetailLoading(false);
      }
    },
    [expanded],
  );

  /** 试题集 → 对话讲解：与拍题页同一 handoff（capability 可选三形态）。 */
  const explain = useCallback(
    (paperId: string, problem: HomeworkPaperProblem, capability: string) => {
      setActivePaper(paperId);
      // "已讲解"标记改由 ChatWorkspace 轮次结束下降沿统一写入（发起时写会让
      // turn 失败也显示已讲，真机 2026-11-15 三次实锤）。
      // 讲法文案单一来源（2026-12-11）：原来不分讲法一律发"请一步一步讲"，
      // 点"生成视频"也会走成解题。
      setPendingPromptPayload({
        text: buildSolvePrompt(capability as SolveModeId, { text: problem.text }),
        capability: capability === "guided" ? "deep_solve" : capability,
        tools: [],
      });
      router.push("/chat");
    },
    [router, t],
  );

  /** 还原空白卷：清除手写字迹 + 批注，输出可打印的空白页。 */
  const makeBlank = useCallback(
    async (paperId: string, pageN: number) => {
      setBlankLoading(true);
      try {
        // 先走生成式清理（2026-12-04）：密集手写只有它能保住印刷题干；
        // 本地 inpaint 是按框抹，框内混着的印刷小题会一起糊掉，只作兜底。
        const cloud = await seededitClean({ session_id: paperId, page_n: pageN });
        if (cloud.ok && cloud.image) {
          setBlankImage({ n: pageN, image: cloud.image });
          setBlankView(true);
          notify(t("AI cleaned this page — check question numbers before printing."), { tone: "success" });
          return;
        }
        const res = await blankPaper(paperId, pageN);
        if (res.ok && res.image) {
          setBlankImage({ n: res.pageN ?? pageN, image: res.image });
          notify(t("Handwriting erased. Print it as a fresh copy."), { tone: "success" });
        } else {
          // 本地拒绝是设计如此（笔迹太密，按框抹会连题干一起糊掉）：优先把
          // AI 那侧的失败原因讲清楚，而不是甩一句"本地清理不可用"。
          notify(
            (res.needsCloud ? cloud.error : res.error || cloud.error) ||
              t("Blank paper generation failed."),
            { tone: "error" },
          );
        }
      } finally {
        setBlankLoading(false);
      }
    },
    [t],
  );

  /** 整卷自动批改：已写答案逐题判分，判错自动入错题本。 */
  const autoGrade = useCallback(
    async (paperId: string, pageN: number) => {
      setGrading(true);
      try {
        const res = await gradePage(paperId, pageN);
        if (!res.ok) {
          notify(res.error || t("Grading failed."), { tone: "error" });
          return;
        }
        const map: Record<string, GradeItem> = {};
        let wrong = 0;
        let correct = 0;
        for (const item of res.results ?? []) {
          if (item.id) map[item.id] = item;
          if (item.correct === false) wrong += 1;
          if (item.correct === true) correct += 1;
        }
        setGradeResults((prev) => ({ ...prev, ...map }));
        if (res.teacherMarkedSolved) {
          setDetail((prev) =>
            (prev ?? []).map((problem) =>
              problem.teacher_verdict === "correct" ? { ...problem, solved: true } : problem,
            ),
          );
        }
        notify(
          t("Graded this page: {{correct}} correct, {{wrong}} wrong (mistakes saved).", {
            correct,
            wrong,
          }),
          { tone: "success" },
        );
      } finally {
        setGrading(false);
      }
    },
    [t],
  );

  /** 单题收进错题本：带 bbox 溯源（快照落图）与结构化选项。 */
  const saveToMistakes = useCallback(
    async (paperId: string, pageN: number, problem: HomeworkPaperProblem) => {
      const res = await saveMistake({
        question_text: problem.text,
        question_latex: problem.latex,
        subject: "other",
        options: problem.options ?? {},
        source_bbox: problem.bbox ?? null,
        source_page_id: `${paperId}:${pageN}`,
      });
      if (res.ok) {
        setSavedProblems((prev) => new Set(prev).add(`${paperId}:${problem.id ?? problem.text.slice(0, 12)}`));
        notify(t("Saved to mistake notebook."), { tone: "success" });
      } else {
        notify(res.error || t("Save failed."), { tone: "error" });
      }
    },
    [t],
  );

  /** 框选模式批量动作（2026-11-14 升级为"老师判等"手动兜底）：
   *  incorrect = 判错入库（等价老师判错：直接采信、快照落图、错因手动标注）；
   *  correct   = 标对（此前自动批改误判的题退出错题队列）。 */
  const saveBoxSelection = useCallback(
    async (paperId: string, pageN: number, problems: HomeworkPaperProblem[], verdict: "correct" | "incorrect") => {
      const chosen = problems.filter((_, i) => boxSelected.has(i));
      if (chosen.length === 0) return;
      setVerdictSaving(verdict);
      let failed = 0;
      try {
        for (const problem of chosen) {
          const res = await markProblemVerdict({
            session_id: paperId,
            problem_text: problem.text,
            verdict,
          });
          if (!res.ok) failed += 1;
        }
        if (verdict === "incorrect") {
          notify(
            failed
              ? t("{{done}} marked wrong ({{failed}} failed).", { done: chosen.length - failed, failed })
              : t("{{count}} problems marked wrong and saved to your mistake notebook.", { count: chosen.length }),
            { tone: failed ? "error" : "success" },
          );
        } else {
          notify(
            failed
              ? t("{{done}} marked correct ({{failed}} failed).", { done: chosen.length - failed, failed })
              : t("{{count}} problems marked correct — removed from review queue.", { count: chosen.length }),
            { tone: failed ? "error" : "success" },
          );
        }
        setBoxMode(false);
        setBoxSelected(new Set());
        // 刷新档案（判错入库后错题标签/状态变化）
        void refreshPapers();
      } finally {
        setVerdictSaving("");
      }
    },
    [boxSelected, t],
  );

  /** 云端清理手写/红批（Seedream）：空白卷主通道。密集手写、褪色红批、
   *  与印刷重叠的手写都交给它；结果随页入档（blank_cloud），随时回看。 */
  const cloudClean = useCallback(
    async (paperId: string, pageN: number) => {
      setSeededitLoading(true);
      try {
        const res = await seededitClean({ session_id: paperId, page_n: pageN });
        if (res.ok && res.image) {
          setBlankImage({ n: pageN, image: res.image });
          setBlankView(true);
          notify(t("Cloud cleanup done — AI redrawn, double-check before printing."), { tone: "success" });
        } else {
          notify(res.error || t("Cloud cleanup failed."), { tone: "error" });
        }
      } finally {
        setSeededitLoading(false);
      }
    },
    [t],
  );

  /**
   * ⑤ 题库桥接：整卷批量收入 /space/questions 题库（幂等 upsert）。
   * options/question_type 随题入档——题库客观判分从此可用；thenPractice
   * 为 true 时静默导入后直接跳练习器（对标竞品"生成练习卷"的屏内路径）。
   */
  const importPaperToBank = useCallback(
    async (paper: PaperSummary, problems: HomeworkPaperProblem[], thenPractice = false) => {
      const items = problems.filter((p) => p.text?.trim());
      if (items.length === 0) {
        notify(t("No problems in this paper yet."), { tone: "error" });
        return;
      }
      setImportingPaper(paper.id);
      let saved = 0;
      try {
        for (let i = 0; i < items.length; i++) {
          const problem = items[i];
          const options = problem.options ?? {};
          await upsertNotebookEntry({
            origin_type: "external_import",
            origin_ref: paper.id,
            question_id: problem.id ? `hw:${paper.id}:${problem.id}` : `hw:${paper.id}:${i}`,
            question: problem.text,
            question_type: Object.keys(options).length ? "choice" : undefined,
            options: Object.keys(options).length ? options : undefined,
            source: "import",
            material_id: paper.id,
            material_title: paper.name || t("Untitled paper"),
          });
          saved += 1;
        }
        if (thenPractice) {
          notify(t("{{count}} problems ready for practice.", { count: saved }), { tone: "success" });
        } else {
          notify(t("{{count}} problems saved to your question bank.", { count: saved }), {
            tone: "success",
          });
        }
        router.push("/space/questions");
      } catch (err) {
        notify(err instanceof Error ? err.message : String(err), { tone: "error" });
      } finally {
        setImportingPaper("");
      }
    },
    [router, t],
  );

  const pageProblems = useMemo(() => {
    // 框选/批改按"页"取题：read = 页序号
    return (detail ?? []).filter((problem) => !activePage || problem.read === activePage);
  }, [detail, activePage]);

  // 学科筛选：chips 从现有卷动态收集（subjects 每卷可多科），"all" = 不筛
  const subjectOptions = useMemo(
    () => [...new Set(papers.flatMap((p) => p.subjects || []).filter(Boolean))],
    [papers],
  );
  const bandOptions = useMemo(
    () => [...new Set(papers.flatMap((p) => p.bands || []).filter(Boolean))],
    [papers],
  );
  const visiblePapers = useMemo(
    () =>
      papers.filter(
        (p) =>
          (subjectFilter === "all" || (p.subjects || []).includes(subjectFilter)) &&
          (bandFilter === "all" || (p.bands || []).includes(bandFilter)),
      ),
    [papers, subjectFilter, bandFilter],
  );

  // 同一份试卷多次拍/导入会产生多条会话记录——按「清洗后标题 + 学科」合并成
  // 一行，展开时用最新一次会话（题目最全）。不能在后端合并：会话是数据实体。
  const groupedPapers = useMemo(() => {
    const map = new Map<string, { paper: PaperSummary; count: number }>();
    for (const p of visiblePapers) {
      const key = `${cleanPaperTitle(p.name)}|${(p.subjects || []).slice().sort().join(",")}`;
      const cur = map.get(key);
      if (!cur) {
        map.set(key, { paper: p, count: 1 });
      } else {
        cur.count += 1;
        if ((p.created_at ?? 0) > (cur.paper.created_at ?? 0)) cur.paper = p;
      }
    }
    return [...map.values()];
  }, [visiblePapers]);

  return (
    <div className="mx-auto flex h-full w-full max-w-[880px] flex-col gap-5 overflow-y-auto p-4 pb-16">
      <header className="flex flex-col gap-1">
        <h1 className="text-[20px] font-semibold">{t("Paper archive")}</h1>
        <p className="text-[13px] text-[var(--muted-foreground)]">
          {t("Every captured or imported paper, with all its problems ready to revisit.")}
        </p>
      </header>

      {loading ? (
        <div className="flex flex-col gap-2.5" aria-busy="true">
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className="h-[68px] animate-pulse rounded-xl bg-[var(--muted)]" />
          ))}
        </div>
      ) : papers.length === 0 ? (
        <div className="rounded-xl border border-[var(--border)] p-8 text-center text-[13px] text-[var(--muted-foreground)]">
          {t("No papers yet. Capture or import one to get started.")}
        </div>
      ) : (
        <>
          {subjectOptions.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => {
                  setSubjectFilter("all");
                  setExpanded("");
                }}
                className={`rounded-full px-3 py-1 text-[12px] transition-colors ${
                  subjectFilter === "all"
                    ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "border border-[var(--border)] text-[var(--muted-foreground)] hover:border-[var(--primary)]"
                }`}
              >
                {t("All")}
              </button>
              {subjectOptions.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => {
                    setSubjectFilter(s);
                    setExpanded("");
                  }}
                  className={`rounded-full px-3 py-1 text-[12px] transition-colors ${
                    subjectFilter === s
                      ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "border border-[var(--border)] text-[var(--muted-foreground)] hover:border-[var(--primary)]"
                  }`}
                >
                  {t(`subject.${s}`)}
                </button>
              ))}
              {bandOptions.length > 0 ? (
                <span className="mx-1 h-5 w-px bg-[var(--border)]" aria-hidden />
              ) : null}
              {bandOptions.map((b) => (
                <button
                  key={b}
                  type="button"
                  onClick={() => {
                    setBandFilter(bandFilter === b ? "all" : b);
                    setExpanded("");
                  }}
                  className={`rounded-full px-3 py-1 text-[12px] transition-colors ${
                    bandFilter === b
                      ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "border border-[var(--border)] text-[var(--muted-foreground)] hover:border-[var(--primary)]"
                  }`}
                >
                  {t(`band.${b}`)}
                </button>
              ))}
            </div>
          ) : null}
          {groupedPapers.length === 0 ? (
            <EmptyState
              title={t("No papers for this subject yet.")}
              description={t("Capture a page or import a PDF to build your paper archive.")}
            />
          ) : (
          groupedPapers.map(({ paper, count }) => {
          const open = expanded === paper.id;
          return (
            <section
              key={paper.id}
              className="rounded-xl border border-[var(--border)] bg-[var(--popover)]"
            >
              {/* 外层不能用 button——头部内嵌的「回到对话」按钮会触发 HTML 的
                  按钮嵌套截断,把展开内容重排到 body 之外(overflow:hidden 裁掉,
                  页面无法滚动)。div + role=button 保持可点击语义。 */}
              <div
                role="button"
                tabIndex={0}
                onClick={() => void toggle(paper.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    void toggle(paper.id);
                  }
                }}
                className="flex w-full cursor-pointer select-none items-center gap-2.5 px-4 py-3 text-left"
              >
                {open ? (
                  <ChevronDown size={15} strokeWidth={2} className="shrink-0 text-[var(--primary)]" />
                ) : (
                  <ChevronRight size={15} strokeWidth={2} className="shrink-0 text-[var(--muted-foreground)]" />
                )}
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5">
                    <span className="min-w-0 truncate text-[13.5px] font-medium text-[var(--foreground)]">
                      {cleanPaperTitle(paper.name) || t("Untitled paper")}
                    </span>
                    {count > 1 ? (
                      <span className="shrink-0 rounded-full bg-[var(--muted)] px-1.5 py-0.5 text-[10.5px] text-[var(--muted-foreground)]">
                        {t("{{n}} captures", { n: count })}
                      </span>
                    ) : null}
                  </span>
                  <span className="mt-0.5 block text-[11.5px] text-[var(--muted-foreground)]">
                    {t("{{count}} problems · {{reads}} pages", {
                      count: paper.problem_count ?? 0,
                      reads: paper.reads ?? 0,
                    })}
                    {paper.subjects?.length
                      ? ` · ${paper.subjects.filter(Boolean).map((s) => t(`subject.${s}`)).join(" · ")}`
                      : ""}
                    {paper.created_at ? ` · ${fmtDate(paper.created_at)}` : ""}
                  </span>
                </span>
                {paper.finished ? (
                  <span className="shrink-0 rounded-full bg-[var(--muted)] px-2 py-0.5 text-[10.5px] text-[var(--muted-foreground)]">
                    {t("Finished")}
                  </span>
                ) : null}
                {open ? (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setActivePaper(paper.id);
                      router.push("/chat");
                    }}
                    className="shrink-0 rounded-lg bg-[var(--primary)] px-2.5 py-1.5 text-[11px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95"
                  >
                    {t("Continue in chat")}
                  </button>
                ) : null}
              </div>
              {open ? (
                <div className="border-t border-[var(--border)] p-3">
                  <div className="mb-2 flex flex-wrap items-center justify-end gap-1.5">
                    <button
                      type="button"
                      disabled={importingPaper === paper.id}
                      onClick={() => void importPaperToBank(paper, detail ?? [], true)}
                      className="flex items-center gap-1.5 rounded-lg border border-[var(--primary)] px-2.5 py-1.5 text-[11px] text-[var(--primary)] transition-colors hover:bg-[var(--primary)]/10 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      <ListChecks size={12} />
                      {importingPaper === paper.id ? t("Importing…") : t("Practice this paper")}
                    </button>
                    <button
                      type="button"
                      disabled={importingPaper === paper.id}
                      onClick={() => void importPaperToBank(paper, detail ?? [])}
                      className="flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-[11px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {importingPaper === paper.id ? (
                        <>
                          <Loader2 size={12} className="animate-spin" />
                          {t("Importing…")}
                        </>
                      ) : (
                        t("Save to question bank")
                      )}
                    </button>
                  </div>
                  {detailLoading ? (
                    <div className="flex items-center justify-center gap-2 py-6 text-[12.5px] text-[var(--muted-foreground)]">
                      <Loader2 size={14} className="animate-spin" />
                      {t("Loading…")}
                    </div>
                  ) : (detail?.length ?? 0) === 0 ? (
                    <p className="py-4 text-center text-[12.5px] text-[var(--muted-foreground)]">
                      {t("No problems in this paper yet.")}
                    </p>
                  ) : (
                    <>
                      {/* 页选择器（多页卷）：页级操作作用于当前选中页 */}
                      {detailPages.length > 1 ? (
                        <div className="mb-2 flex flex-wrap gap-1">
                          {detailPages.map((page) => (
                            <button
                              key={page.n}
                              type="button"
                              onClick={() => {
                                setActivePage(page.n);
                                setBoxMode(false);
                                setBoxSelected(new Set());
                              }}
                              className={`rounded-md px-2 py-1 text-[11px] transition-colors ${
                                activePage === page.n
                                  ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                                  : "border border-[var(--border)] text-[var(--muted-foreground)]"
                              }`}
                            >
                              {t("Page {{n}}", { n: page.n })}
                            </button>
                          ))}
                        </div>
                      ) : null}

                      {/* 页级工具条：空白卷 / 自动批改 / 框选错题 */}
                      <div className="mb-2 flex flex-wrap items-center gap-1.5 rounded-lg bg-[var(--muted)]/40 p-2">
                        {(() => {
                          const curN = activePage || detailPages[0]?.n || 1;
                          const hasBlank = !!detailPages.find((pg) => pg.n === curN)?.blank;
                          if (!hasBlank) return null;
                          return (
                            <button
                              type="button"
                              onClick={() => setBlankView(!blankView)}
                              className={`flex items-center gap-1 rounded-md border px-2 py-1.5 text-[11px] transition-colors ${
                                blankView
                                  ? "border-[var(--primary)] bg-[var(--primary)]/10 text-[var(--primary)]"
                                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
                              }`}
                            >
                              <Printer size={12} />
                              {blankView ? t("Show original") : t("Show blank paper")}
                            </button>
                          );
                        })()}
                        <button
                          type="button"
                          disabled={blankLoading}
                          onClick={() => void makeBlank(paper.id, activePage || detailPages[0]?.n || 1)}
                          className="flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 text-[11px] text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-60"
                        >
                          {blankLoading ? <Loader2 size={12} className="animate-spin" /> : <Eraser size={12} />}
                          {t("Erase handwriting")}
                        </button>
                        <button
                          type="button"
                          disabled={seededitLoading}
                          title={t("AI-clean faded red marks and handwriting the local inpaint misses. Result is AI-redrawn.")}
                          onClick={() => void cloudClean(paper.id, activePage || detailPages[0]?.n || 1)}
                          className="flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 text-[11px] text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-60"
                        >
                          {seededitLoading ? <Loader2 size={12} className="animate-spin" /> : <Sparkles size={12} />}
                          {t("AI cleanup (cloud)")}
                        </button>
                        <button
                          type="button"
                          disabled={grading}
                          onClick={() => void autoGrade(paper.id, activePage || detailPages[0]?.n || 1)}
                          className="flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 text-[11px] text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-60"
                        >
                          {grading ? <Loader2 size={12} className="animate-spin" /> : <CheckCircle2 size={12} />}
                          {t("Auto grade this page")}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setBoxMode(!boxMode);
                            setBoxSelected(new Set());
                          }}
                          className={`flex items-center gap-1 rounded-md border px-2 py-1.5 text-[11px] transition-colors ${
                            boxMode
                              ? "border-[var(--primary)] bg-[var(--primary)]/10 text-[var(--primary)]"
                              : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
                          }`}
                        >
                          <ScanLine size={12} />
                          {t("Pick mistakes on paper")}
                        </button>
                        <button
                          type="button"
                          onClick={() => setKpAnnotate(!kpAnnotate)}
                          className={`flex items-center gap-1 rounded-md border px-2 py-1.5 text-[11px] transition-colors ${
                            kpAnnotate
                              ? "border-[var(--primary)] bg-[var(--primary)]/10 text-[var(--primary)]"
                              : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
                          }`}
                        >
                          <MapPin size={12} />
                          {t("Annotate KPs on paper")}
                        </button>
                      </div>

                      {/* 原卷知识点标注层（2026-11-14）：每题的 kp 标签按 bbox 贴到
                          原卷图上——学生看照片就知道每块区域考什么；点芯片弹讲解卡。
                          数据全部来自读题管线（kp_tags + bbox），无后端改动。 */}
                      {kpAnnotate
                        ? (() => {
                            const curN = activePage || detailPages[0]?.n || 1;
                            const page = detailPages.find((pg) => pg.n === curN);
                            const image = page?.image;
                            const annotated = pageProblems.filter(
                              (p) => p.bbox && (p.kp_tags ?? []).length,
                            );
                            return (
                              <div className="mb-3 rounded-lg border border-[var(--primary)]/40 bg-[var(--muted)]/30 p-2">
                                {image ? (
                                  <>
                                    <div className="relative mx-auto w-fit">
                                      {/* eslint-disable-next-line @next/next/no-img-element */}
                                      <img src={image} alt={t("Paper page")} className="max-h-[520px] rounded" />
                                      {annotated.map((problem, i) => {
                                        const style = bboxStyle(problem.bbox);
                                        if (!style) return null;
                                        return (
                                          <div
                                            key={problem.id ?? `${i}-${problem.text.slice(0, 12)}`}
                                            style={{
                                              ...style,
                                              width: "auto",
                                              maxWidth: "60%",
                                              height: "auto",
                                              transform: "translateY(-50%)",
                                              zIndex: 10 + i,
                                            }}
                                            className="absolute flex flex-wrap gap-1"
                                          >
                                            {(problem.kp_tags ?? []).map((tag) => {
                                              const label = typeof tag === "string" ? tag : (tag as { label?: string }).label || "";
                                              const sid = typeof tag === "string" ? "" : (tag as { structure_id?: string }).structure_id || "";
                                              if (!label) return null;
                                              const hintKey = problem.text.slice(0, 20) + ":" + (sid || label);
                                              return (
                                                <button
                                                  key={hintKey}
                                                  type="button"
                                                  title={t("Tap for a quick explanation")}
                                                  onClick={() =>
                                                    void openKpHint(problem.text.slice(0, 20) + ":" + (sid || label), problem.text, label, "overlay")
                                                  }
                                                  className={`rounded-full border px-1.5 py-0.5 text-[10.5px] font-medium shadow-sm transition-colors ${
                                                    kpHint?.key === hintKey && kpHintSource === "overlay"
                                                      ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                                                      : "border-[var(--primary)]/50 bg-[var(--popover)]/95 text-[var(--primary)] hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
                                                  }`}
                                                >
                                                  {kpLoading === hintKey ? "…" : label}
                                                </button>
                                              );
                                            })}
                                          </div>
                                        );
                                      })}
                                    </div>
                                    <p className="mt-1.5 text-[11px] text-[var(--muted-foreground)]">
                                      {t("Each problem's knowledge points are pinned to its region — tap a chip for the explanation card.")}
                                      {annotated.length
                                        ? ` ${t("{{count}} of {{total}} problems annotated.", { count: annotated.length, total: pageProblems.length })}`
                                        : ` ${t("No problems have a detected region yet — re-read the paper to enable annotations.")}`}
                                    </p>
                                    {kpHint && kpHintSource === "overlay" ? (
                                      <div className="mt-2 rounded-lg border border-[var(--primary)]/40 bg-[var(--primary)]/[0.05] p-2.5 text-[12px]">
                                        <p className="font-medium text-[var(--foreground)]">{kpHint.title}</p>
                                        {kpHint.oneLiner ? (
                                          <p className="mt-1 text-[var(--muted-foreground)]">{kpHint.oneLiner}</p>
                                        ) : null}
                                        {kpHint.traps.length ? (
                                          <ul className="mt-1 list-disc pl-4 text-[var(--muted-foreground)]">
                                            {kpHint.traps.map((trap, ti) => (
                                              <li key={ti}>
                                                {t("Common trap")}: {typeof trap === "string" ? trap : trap.trap}
                                                {typeof trap !== "string" && trap.fix ? ` → ${trap.fix}` : ""}
                                              </li>
                                            ))}
                                          </ul>
                                        ) : null}
                                        {kpHint.coverage.length ? (
                                          <p className="mt-1 text-[var(--muted-foreground)]">
                                            {t("Check yourself")}: {kpHint.coverage.join("；")}
                                          </p>
                                        ) : null}
                                      </div>
                                    ) : null}
                                  </>
                                ) : (
                                  <p className="py-3 text-center text-[12px] text-[var(--muted-foreground)]">
                                    {t("Original page image not available.")}
                                  </p>
                                )}
                              </div>
                            );
                          })()
                        : null}

                      {/* 框选模式：原卷图 + 自动识别题框点选 */}
                      {boxMode ? (
                        <div className="mb-3 rounded-lg border border-[var(--primary)]/40 bg-[var(--muted)]/30 p-2">
                          {(() => {
                            const page = detailPages.find((pg) => pg.n === (activePage || detailPages[0]?.n));
                            const image = page?.image;
                            if (!image) {
                              return (
                                <p className="py-3 text-center text-[12px] text-[var(--muted-foreground)]">
                                  {t("Original page image not available.")}
                                </p>
                              );
                            }
                            return (
                              <>
                                <div className="relative mx-auto w-fit">
                                  {/* eslint-disable-next-line @next/next/no-img-element */}
                                  <img src={image} alt={t("Paper page")} className="max-h-[480px] rounded" />
                                  {pageProblems.map((problem, i) => {
                                    const style = bboxStyle(problem.bbox);
                                    if (!style) return null;
                                    const selected = boxSelected.has(i);
                                    return (
                                      <button
                                        key={i}
                                        type="button"
                                        onClick={() => {
                                          setBoxSelected((prev) => {
                                            const next = new Set(prev);
                                            if (next.has(i)) next.delete(i);
                                            else next.add(i);
                                            return next;
                                          });
                                        }}
                                        style={style}
                                        className={`absolute rounded border-2 transition-colors ${
                                          selected
                                            ? "border-[var(--primary)] bg-[var(--primary)]/25"
                                            : "border-sky-400/70 bg-sky-400/10 hover:bg-sky-400/20"
                                        }`}
                                        aria-label={t("Problem {{i}}", { i: i + 1 })}
                                      />
                                    );
                                  })}
                                </div>
                                <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                                  <span className="text-[11.5px] text-[var(--muted-foreground)]">
                                    {t("Tap the highlighted boxes to pick problems. {{count}} selected.", {
                                      count: boxSelected.size,
                                    })}
                                  </span>
                                  <span className="flex flex-wrap gap-1.5">
                                    <button
                                      type="button"
                                      disabled={!!verdictSaving || boxSelected.size === 0}
                                      onClick={() =>
                                        void saveBoxSelection(
                                          paper.id,
                                          activePage || detailPages[0]?.n || 1,
                                          pageProblems,
                                          "incorrect",
                                        )
                                      }
                                      className="flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--primary-foreground)] disabled:opacity-50"
                                    >
                                      {verdictSaving === "incorrect" ? <Loader2 size={12} className="animate-spin" /> : <XCircle size={12} />}
                                      {t("Mark wrong → mistake notebook")}
                                    </button>
                                    <button
                                      type="button"
                                      disabled={!!verdictSaving || boxSelected.size === 0}
                                      onClick={() =>
                                        void saveBoxSelection(
                                          paper.id,
                                          activePage || detailPages[0]?.n || 1,
                                          pageProblems,
                                          "correct",
                                        )
                                      }
                                      className="flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--foreground)] hover:border-emerald-500 hover:text-emerald-600 disabled:opacity-50"
                                    >
                                      {verdictSaving === "correct" ? <Loader2 size={12} className="animate-spin" /> : <CheckCircle2 size={12} />}
                                      {t("Mark correct (out of review queue)")}
                                    </button>
                                  </span>
                                </div>
                              </>
                            );
                          })()}
                        </div>
                      ) : null}

                      {/* 空白卷预览浮层（持久化:生成过一次,原卷/空白卷随时切换对照；
                          2026-11-14 起支持云端清理稿 blank_cloud —— AI 重画,标注差异） */}
                      {(() => {
                        const curN = activePage || detailPages[0]?.n || 1;
                        const page = detailPages.find((pg) => pg.n === curN);
                        const cloudUrl = page?.blank_cloud || null;
                        const freshUrl = blankImage?.n === curN ? blankImage.image : null;
                        const blankUrl = freshUrl || page?.blank || cloudUrl;
                        if (!blankView || !blankUrl) return null;
                        const isCloud = !freshUrl && !page?.blank && !!cloudUrl;
                        return (
                          <div className="mb-3 rounded-lg border border-[var(--border)] bg-[var(--muted)]/30 p-3">
                            <div className="mb-2 flex items-center justify-between">
                              <span className="text-[12px] font-medium">
                                {isCloud
                                  ? t("AI-cleaned paper (page {{n}}) — redrawn by AI, verify before printing", { n: curN })
                                  : t("Blank paper (page {{n}}) — handwriting erased", { n: curN })}
                              </span>
                              <span className="flex gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => window.print()}
                                  className="flex items-center gap-1 rounded-md border border-[var(--border)] px-2 py-1 text-[11px]"
                                >
                                  <Printer size={12} />
                                  {t("Print")}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setBlankView(false)}
                                  aria-label={t("Close")}
                                  className="rounded-md border border-[var(--border)] px-1.5 py-1 text-[11px]"
                                >
                                  ✕
                                </button>
                              </span>
                            </div>
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img src={blankUrl} alt={t("Blank paper")} className="mx-auto max-h-[460px] rounded" />
                          </div>
                        );
                      })()}

                      {pageProblems.map((problem, i) => {
                        const gradeItem = problem.id ? gradeResults[problem.id] : undefined;
                        const key = `${paper.id}:${problem.id ?? problem.text.slice(0, 12)}`;
                        // 口径：solved=已讲解 ≠ 已入错题本（真机实测 2026-11-15：讲过的题
                        // 按钮被禁用但错题本里没有）——入库判据只认 mistake_id / 本页刚保存
                        const saved = savedProblems.has(key) || Boolean(problem.mistake_id);
                        const options = problem.options ?? {};
                        const isEditing = editingProblem === problem.text && editDraft;
                        return (
                          <div
                            key={`${key}:${i}`}
                            className="mb-1.5 rounded-lg px-2.5 py-2 transition-colors hover:bg-[var(--muted)]/50"
                          >
                            <div className="flex items-start gap-2">
                              <span className="mt-0.5 inline-grid size-5 shrink-0 place-items-center rounded-full bg-[var(--muted)] text-[9.5px] font-bold text-[var(--muted-foreground)]">
                                {i + 1}
                              </span>
                              <div className="min-w-0 flex-1">
                                {isEditing ? (
                                  /* 手动修正读题结果：题干/选项内联编辑 */
                                  <div className="flex flex-col gap-1.5">
                                    <textarea
                                      value={editDraft.text}
                                      onChange={(e) =>
                                        setEditDraft({ ...editDraft, text: e.target.value })
                                      }
                                      rows={Math.min(8, editDraft.text.split("\n").length + 1)}
                                      className="w-full rounded-lg border border-[var(--primary)]/50 bg-[var(--background)] p-2 text-[12.5px] leading-snug outline-none focus:outline-none"
                                    />
                                    {Object.entries(editDraft.options).map(([letter, body]) => (
                                      <div key={letter} className="flex items-center gap-1.5">
                                        <span className="w-4 shrink-0 text-[12px] font-semibold text-[var(--muted-foreground)]">
                                          {letter}.
                                        </span>
                                        <input
                                          value={body}
                                          onChange={(e) =>
                                            setEditDraft({
                                              ...editDraft,
                                              options: { ...editDraft.options, [letter]: e.target.value },
                                            })
                                          }
                                          className="flex-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[12px] outline-none focus:outline-none"
                                        />
                                      </div>
                                    ))}
                                    <span className="flex items-center gap-1.5">
                                      <button
                                        type="button"
                                        disabled={editSaving}
                                        onClick={() => void saveEdit(paper.id, problem)}
                                        className="rounded-md bg-[var(--primary)] px-2.5 py-1 text-[11px] font-medium text-[var(--primary-foreground)] disabled:opacity-50"
                                      >
                                        {editSaving ? t("Saving…") : t("Save changes")}
                                      </button>
                                      <button
                                        type="button"
                                        onClick={() => setEditingProblem(null)}
                                        className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[11px] text-[var(--muted-foreground)]"
                                      >
                                        {t("Cancel")}
                                      </button>
                                    </span>
                                  </div>
                                ) : (
                                <>
                                <div className="line-clamp-3 text-[12.5px] leading-snug text-[var(--foreground)]">
                                  <RichInlineMarkdown content={problem.text} />
                                </div>
                                {Object.keys(options).length ? (
                                  <ul className="mt-1 space-y-0.5 text-[12px] text-[var(--muted-foreground)]">
                                    {Object.entries(options).map(([letter, body]) => (
                                      <li key={letter}>
                                        <span className="font-semibold">{letter}.</span>{" "}
                                        <RichInlineMarkdown content={body} />
                                      </li>
                                    ))}
                                  </ul>
                                ) : null}
                                {problem.mistake_id ? (
                                  <button
                                    type="button"
                                    onClick={() => router.push("/mistakes")}
                                    className="mt-1 inline-flex items-center gap-1 rounded-full bg-red-500/15 px-2 py-0.5 text-[10.5px] font-medium text-red-500"
                                  >
                                    <XCircle size={10} />
                                    {t("In mistake notebook")}
                                  </button>
                                ) : null}
                                {problem.teacher_verdict === "incorrect" ? (
                                  <p className="mt-1 flex items-center gap-1 text-[11px] text-red-500">
                                    <XCircle size={12} />
                                    {t("Teacher marked wrong")}
                                    {problem.teacher_comment ? `：${problem.teacher_comment}` : ""}
                                  </p>
                                ) : problem.teacher_verdict === "correct" ? (
                                  <p className="mt-1 flex items-center gap-1 text-[11px] text-emerald-600">
                                    <CheckCircle2 size={12} />
                                    {t("Teacher marked correct")}
                                  </p>
                                ) : null}
                                {(problem.kp_tags ?? []).length ? (
                                  <div className="mt-1 flex flex-wrap items-center gap-1">
                                    {(problem.kp_tags ?? []).map((tag) => {
                                      const label = typeof tag === "string" ? tag : (tag as { label?: string }).label || "";
                                      const sid = typeof tag === "string" ? "" : (tag as { structure_id?: string }).structure_id || "";
                                      const kk = `${problem.text.slice(0, 20)}:${label}`;
                                      const hintKey = problem.text.slice(0, 20) + ":" + (sid || label);
                                      return (
                                        <button
                                          key={kk}
                                          type="button"
                                          onClick={() => void openKpHint(problem.text.slice(0, 20) + ":" + (sid || label), problem.text, label)}
                                          className={`rounded-full px-2 py-0.5 text-[11px] transition-colors ${
                                            kpHint?.key === hintKey
                                              ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                                              : "bg-[var(--primary)]/10 text-[var(--primary)] hover:bg-[var(--primary)]/20"
                                          }`}
                                        >
                                          {kpLoading === hintKey ? "…" : label}
                                        </button>
                                      );
                                    })}
                                  </div>
                                ) : null}
                                {kpHint && kpHint.key.startsWith(problem.text.slice(0, 20)) && (
                                  <div className="mt-1.5 rounded-lg border border-[var(--primary)]/40 bg-[var(--primary)]/[0.05] p-2.5 text-[12px]">
                                    <p className="font-medium text-[var(--foreground)]">{kpHint.title}</p>
                                    {kpHint.oneLiner ? (
                                      <p className="mt-1 text-[var(--muted-foreground)]">{kpHint.oneLiner}</p>
                                    ) : null}
                                    {kpHint.traps.length ? (
                                      <ul className="mt-1 list-disc pl-4 text-[var(--muted-foreground)]">
                                        {kpHint.traps.map((trap, ti) => (
                                          <li key={ti}>
                                            {t("Common trap")}: {typeof trap === "string" ? trap : trap.trap}
                                            {typeof trap !== "string" && trap.fix ? ` → ${trap.fix}` : ""}
                                          </li>
                                        ))}
                                      </ul>
                                    ) : null}
                                    {kpHint.coverage.length ? (
                                      <p className="mt-1 text-[var(--muted-foreground)]">
                                        {t("Check yourself")}: {kpHint.coverage.join("；")}
                                      </p>
                                    ) : null}
                                  </div>
                                )}
                                {gradeItem ? (
                                  <p
                                    className={`mt-1 text-[11px] ${
                                      gradeItem.correct === true
                                        ? "text-emerald-600"
                                        : gradeItem.correct === false
                                          ? "text-red-500"
                                          : "text-amber-600"
                                    }`}
                                  >
                                    {gradeItem.correct === true
                                      ? `✓ ${t("Your written answer is correct.")}`
                                      : gradeItem.correct === false
                                        ? `✗ ${t("Graded wrong — saved to mistake notebook.")}`
                                        : `? ${t("Could not grade confidently — check it yourself.")}`}
                                    {gradeItem.explanation ? ` ${gradeItem.explanation}` : ""}
                                  </p>
                                ) : null}
                                </>
                                )}
                              </div>
                              <span className="flex shrink-0 flex-col gap-1">
                                <button
                                  type="button"
                                  onClick={() => explain(paper.id, problem, "deep_solve")}
                                  className="rounded-md bg-[var(--primary)] px-2 py-1 text-[10.5px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95"
                                >
                                  {t("Chat solve")}
                                </button>
                                <span className="flex gap-1">
                                  <button
                                    type="button"
                                    onClick={() => explain(paper.id, problem, "visualize")}
                                    className="rounded-md border border-[var(--border)] px-1.5 py-1 text-[10.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]"
                                  >
                                    {t("Diagram solve")}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => explain(paper.id, problem, "video_lesson")}
                                    className="rounded-md border border-[var(--border)] px-1.5 py-1 text-[10.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]"
                                  >
                                    {t("Video solve")}
                                  </button>
                                </span>
                                <button
                                  type="button"
                                  disabled={saved}
                                  onClick={() => void saveToMistakes(paper.id, problem.read || 1, problem)}
                                  className="rounded-md border border-[var(--border)] px-1.5 py-1 text-[10.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
                                >
                                  {saved ? t("In notebook") : t("To mistakes")}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => startEdit(problem)}
                                  title={t("Fix recognition errors")}
                                  className="flex items-center justify-center rounded-md border border-[var(--border)] px-1.5 py-1 text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]"
                                >
                                  <Pencil size={11} />
                                </button>
                              </span>
                            </div>
                          </div>
                        );
                      })}
                    </>
                  )}
                </div>
              ) : null}
            </section>
          );
        })
        )}
        </>
      )}
    </div>
  );
}
