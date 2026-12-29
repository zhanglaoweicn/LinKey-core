"use client";
/**
 * LinkTutor · 原卷画布（2026-11-17，linktutor 分支）。
 *
 * 跨页连续画布：多页卷子纵向连排，页签只做跳转锚点；拖动平移、滚轮缩放。
 * 点题出卡片 → 对话/画图/视频交接（与原产品同一 payload 管线）；
 * 收题走 /api/homework/dock-save（进错题本，待家长确认）。
 * 批注：结构卡命中直接展示；未命中点开后由 /api/annotate-problem 生成。
 */

import { Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  BookX,
  Camera,
  Clapperboard,
  Download,
  Eraser,
  GripVertical,
  Highlighter,
  Layers,
  ListChecks,
  ListTree,
  Loader2,
  Maximize,
  MessageSquareText,
  Minus,
  Move,
  PenLine,
  Plus,
  Printer,
  Redo2,
  RotateCcw,
  ScanLine,
  Undo2,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { bbox1000 as sharedBbox1000, bboxStyle as sharedBboxStyle } from "@/lib/bbox";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { FormulaField, OptionFields } from "@/components/solve/QuestionReview";
import { QuestionScope, combineQuestion, type Scope } from "@/components/solve/QuestionScope";
import { questionBadge, questionLabel, missingNumbers } from "@/lib/question-label";
import SolveModePicker from "@/components/solve/SolveModePicker";
import {
  addSessionProblem,
  editSessionProblem,
  errorTagLabels,
  fetchHomeworkSession,
  listMistakes,
  lookupSolutionCard,
  recognizeSessionProblem,
  rereadSessionProblem,
  repairHomeworkBboxes,
  saveMistake,
  type MistakeEntry,
  type HomeworkPaperProblem,
  type HomeworkSessionPage,
} from "@/lib/homework-api";
import { setPendingPromptPayload, setActivePaper } from "@/lib/pending-prompt";
import { startSolveInChat, INSTANT_SOLVE_MODES, type SolveModeId } from "@/lib/solve-modes";
import { teachBackPrompt } from "@/lib/teach-back";
import { problemPromptText } from "@/lib/homework-api";
import { setAnswerMode } from "@/lib/answer-mode";
import { findLessonForQuestion, type LessonLike } from "@/lib/lesson-match";
import { cropProblemImage, safeCropMargin } from "@/lib/problem-crop";
import { apiFetch, apiUrl } from "@/lib/api";
import { scopedUrl } from "@/lib/workspace-scope";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { cleanPaperTitle } from "@/lib/paper-title";
import { bandCn, kpText, subjectCn } from "@/lib/tutor-format";
import ProblemCrop from "@/components/common/ProblemCrop";
import SolutionRecallDialog from "@/components/homework/SolutionRecallDialog";
import {
  CanvasAnnotationLayer,
  type AnnotationStroke,
  type AnnotationTool,
} from "@/components/homework/CanvasAnnotationLayer";

interface Archive {
  id: string;
  name?: string;
  problem_count?: number;
}

interface PageBlock {
  n: number;
  image: string;
  problems: HomeworkPaperProblem[];
}

interface CardState {
  block: number;
  index: number;
  x: number;
  y: number;
}

interface AddProblemDraft {
  pageN: number;
  bbox: [number, number, number, number];
  text: string;
  latex: string;
  options: Record<string, string>;
  loading: boolean;
  saving: boolean;
  error: string;
}

type BboxHandle = "nw" | "n" | "ne" | "e" | "se" | "s" | "sw" | "w";

const BBOX_HANDLES: BboxHandle[] = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];

const BBOX_HANDLE_CLASS: Record<BboxHandle, string> = {
  nw: "-left-2 -top-2 cursor-nwse-resize",
  n: "left-1/2 -top-2 -translate-x-1/2 cursor-ns-resize",
  ne: "-right-2 -top-2 cursor-nesw-resize",
  e: "-right-2 top-1/2 -translate-y-1/2 cursor-ew-resize",
  se: "-right-2 -bottom-2 cursor-nwse-resize",
  s: "left-1/2 -bottom-2 -translate-x-1/2 cursor-ns-resize",
  sw: "-left-2 -bottom-2 cursor-nesw-resize",
  w: "-left-2 top-1/2 -translate-y-1/2 cursor-ew-resize",
};

const BBOX_HANDLE_LABEL: Record<BboxHandle, string> = {
  nw: "左上角调整题目位置",
  n: "上边调整题目位置",
  ne: "右上角调整题目位置",
  e: "右边调整题目位置",
  se: "右下角调整题目位置",
  s: "下边调整题目位置",
  sw: "左下角调整题目位置",
  w: "左边调整题目位置",
};

interface HintInfo {
  title: string;
  oneLiner: string;
  traps: string[];
  coverage: string[];
}

interface TrapItem {
  trap?: string;
  fix?: string;
}

// bbox 归一化收拢到 lib/bbox（2026-12-09）：按分量判栅格/归一化单位，
// 修掉"同一数组混用两种单位 → 框被裁掉 → 画布显示没识别到"。
const bbox1000 = sharedBbox1000;
const bboxStyle = sharedBboxStyle;

/**
 * 把每道题的框向下补到"下一道题的上沿"（2026-11-27）。
 *
 * 读题模型给的框经常只有题干那一行（化学卷实测：题干 1 行 + 选项 1 行，
 * 框只有题干行高），学生点选项时落在框外，看起来像"点了没反应"。
 * 只在同一栏（水平方向有重叠）时补，避免两栏卷把左栏题框拉到右栏。
 */
function extendBoxesToNext<T extends { bbox?: number[] | null }>(list: T[]): T[] {
  const items = list.map((item) => ({ item, box: bbox1000(item.bbox) }));
  const ordered = items.filter((it) => it.box).sort((a, b) => (a.box as number[])[1] - (b.box as number[])[1]);
  for (let i = 0; i < ordered.length - 1; i += 1) {
    const cur = ordered[i].box as number[];
    const next = ordered[i + 1].box as number[];
    const overlapX = Math.min(cur[0] + cur[2], next[0] + next[2]) - Math.max(cur[0], next[0]);
    if (overlapX < Math.min(cur[2], next[2]) * 0.4) continue; // 不同栏，不补
    const height = Math.max(cur[3], next[1] - cur[1] - 1);
    cur[3] = Math.max(3, Math.min(height, 1000 - cur[1]));
  }
  // 最后一题没有下一题上沿可参照：按自身高度放宽一点，别把选项留在框外
  const last = ordered[ordered.length - 1];
  if (last) {
    const box = last.box as number[];
    box[3] = Math.max(box[3], Math.min(box[3] * 1.7, 1000 - box[1]));
  }
  return items.map(({ item, box }) => (box ? { ...item, bbox: box } : item));
}

function bboxArea(bbox?: number[] | null): number {
  const v = bbox1000(bbox);
  return v ? v[2] * v[3] : 0;
}

function clamp1000(value: number): number {
  return Math.max(0, Math.min(1000, value));
}

/** 卡面里 `$ABCD$` / `$E$` 这类单变量不值得走 KaTeX；保留 `$` 反而会露出源码。
 *  只剥 1–4 位字母数字的简单变量，复杂公式仍交给 RichInlineMarkdown。 */
function plainInlineVariables(text: string): string {
  return String(text || "").replace(/\$([A-Za-z0-9]{1,4})\$/g, "$1");
}

/** 两个题框的交集 / 较小框面积；用于提示“点哪个都可能错”的重叠。 */
function bboxOverlapRatio(a?: number[] | null, b?: number[] | null): number {
  const x = bbox1000(a);
  const y = bbox1000(b);
  if (!x || !y) return 0;
  const left = Math.max(x[0], y[0]);
  const top = Math.max(x[1], y[1]);
  const right = Math.min(x[0] + x[2], y[0] + y[2]);
  const bottom = Math.min(x[1] + x[3], y[1] + y[3]);
  if (right <= left || bottom <= top) return 0;
  const inter = (right - left) * (bottom - top);
  const smaller = Math.min(x[2] * x[3], y[2] * y[3]);
  return smaller > 0 ? inter / smaller : 0;
}

function CanvasView() {
  const featureFlags = useFeatureFlags();
  const { t } = useTranslation();
  const router = useRouter();
  const params = useSearchParams();
  const sidParam = params.get("sid") || "";
  const bboxParamRaw = params.get("bbox") || "";
  // ?fresh=1：刚从上传/拍照读题直接落进画布（不在外面停题目列表）
  const freshParam = params.get("fresh") || "";
  const pageParamRaw = Number(params.get("page") || "") || 0;
  const pageParam = pageParamRaw > 0 ? Math.floor(pageParamRaw) : 0;
  const stageRef = useRef<HTMLDivElement | null>(null);
  const trayRef = useRef<HTMLDivElement | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pageRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const wrapRef = useRef<HTMLDivElement | null>(null);
  /** 只消费一次 URL 上的 page 参数，避免缩放/刷新时反复跳页。 */
  const pageJumpRef = useRef("");

  const [loading, setLoading] = useState(true);
  const [archiveError, setArchiveError] = useState("");
  const [archive, setArchive] = useState<Archive | null>(null);
  const [problems, setProblems] = useState<HomeworkPaperProblem[]>([]);
  // 已有视频课件：按题干相似度匹配到当前题（2026-11-26）
  const [lessons, setLessons] = useState<LessonLike[]>([]);
  const [pages, setPages] = useState<HomeworkSessionPage[]>([]);
  // 教学图层（2026-11-17）：老师红笔 / 知识点 / 错因 / 掌握度，可叠加
  const [layers, setLayers] = useState({ red: false, kp: false, cause: false, mastery: false });
  const [layersOpen, setLayersOpen] = useState(false);
  // 题目导航默认收起（2026-11-21 UI 评审 P1）：展开态浮层在窄窗/单题页
  // 会盖住卷面左上角。点工具栏「目录」或单题卡随时展开。
  const [tocOpen, setTocOpen] = useState(false);
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [mistakeCount, setMistakeCount] = useState(0);
  const [savedLabels, setSavedLabels] = useState<string[]>([]);
  const [toast, setToast] = useState("");
  const [card, setCard] = useState<CardState | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const [cardHeight, setCardHeight] = useState(0);
  const [editingOptions,setEditingOptions] = useState<Record<string,string>>({});
  const [editingCardText, setEditingCardText] = useState<string | null>(null);
  const [rereadingCard, setRereadingCard] = useState(false);
  const [savingCardText, setSavingCardText] = useState(false);
  const [zoom, setZoom] = useState(0.9);
  const [pan, setPan] = useState({ x: 0, y: 64 });
  const [dragDelta, setDragDelta] = useState<{ x: number; y: number } | null>(null);
  const [overTray, setOverTray] = useState(false);
  const [hints, setHints] = useState<Record<string, HintInfo>>({});
  const [hintLoading, setHintLoading] = useState<Record<string, boolean>>({});
  const [hintCard, setHintCard] = useState<{ key: string; x: number; y: number } | null>(null);
  const [refining, setRefining] = useState(false);
  // 讲题准备中（cropProblemImage 跨网络加载+裁剪可达数秒）：期间禁用讲法按钮防连点。
  const [explainingKey, setExplainingKey] = useState("");
  const [recall, setRecall] = useState<{
    question: string;
    send: () => void;
  } | null>(null);
  // 收错题防双击竞态：saveMistake 在途时忽略再次点击（与题目列表同一纪律）。
  const collectSavingRef = useRef(false);
  // 0 题空态可跳过：空白卷还原/纯标注场景合法地没有题目，给入口但不锁死画布。
  const [emptyBypass, setEmptyBypass] = useState(false);
  // 画布手写层（2026-11-20）：红笔 / 荧光笔 / 橡皮 / 撤销 / 导出 / 原卷重做
  const [tool, setTool] = useState<AnnotationTool | null>(null);
  // 手动调框（2026-11-25）：拖动题框移动，拖右下角改大小，松手落盘。
  const [bboxEdit, setBboxEdit] = useState(false);
  const [bboxDrafts, setBboxDrafts] = useState<Record<string, number[]>>({});
  const [bboxSaving, setBboxSaving] = useState(false);
  const [bboxRepairing, setBboxRepairing] = useState(false);
  // 手动补题（2026-11-26）：在卷面上拖一个新框，识别/手填题干后追加到本页。
  const [addMode, setAddMode] = useState(false);
  const [addPreview, setAddPreview] = useState<{ pageN: number; bbox: number[] } | null>(null);
  const [addDraft, setAddDraft] = useState<AddProblemDraft | null>(null);
  const addDrawRef = useRef<{
    pageN: number;
    rect: DOMRect;
    startX: number;
    startY: number;
  } | null>(null);
  const bboxDragRef = useRef<{
    key: string;
    pageN: number;
    index: number;
    problemText: string;
    problemId?: string;
    mode: "move" | "resize";
    handle: BboxHandle | null;
    startX: number;
    startY: number;
    rect: DOMRect;
    orig: [number, number, number, number];
    next: [number, number, number, number] | null;
  } | null>(null);
  const [annotations, setAnnotations] = useState<Record<number, AnnotationStroke[]>>({});
  const [undoStacks, setUndoStacks] = useState<Record<number, AnnotationStroke[][]>>({});
  const [redoStacks, setRedoStacks] = useState<Record<number, AnnotationStroke[][]>>({});
  const [currentPage, setCurrentPage] = useState(1);
  const [redoMode, setRedoMode] = useState(false);
  const [redoImages, setRedoImages] = useState<Record<number, string>>({});
  const [redoBusy, setRedoBusy] = useState(false);
  const [annotationsHydrated, setAnnotationsHydrated] = useState(false);
  /** 从错题本按 ?bbox= 进来时，闪一下命中的题框（用 OCR 溯源框定位）。 */
  const [flashBbox, setFlashBbox] = useState("");

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(""), 2000);
  }, []);

  useEffect(() => {
    let alive = true;
    setArchiveError("");
    setEmptyBypass(false);
    (async () => {
      try {
        const res = await apiFetch(apiUrl(`/api/homework/sessions?child_id=${encodeURIComponent(getActiveChildId())}`));
        if (!res.ok) throw new Error(`sessions ${res.status}`);
        const archives = (await res.json()) as { archives?: Archive[] };
        const list = archives.archives ?? [];
        const target = sidParam ? list.find((a) => a.id === sidParam) ?? { id: sidParam } : list[0];
        if (!alive) return;
        if (!target) {
          setLoading(false);
          return;
        }
        setArchive(target);
        const detail = await fetchHomeworkSession(target.id);
        if (!alive) return;
        if (!detail.ok) {
          // 失效 sid / 别的档案的卷子：不能假装是一张 0 题的空卷。
          const raw = detail.error || "";
          setArchiveError(
            /not found|expired/i.test(raw)
              ? "这份卷子已经不在了，或不属于当前学生。"
              : raw || "这份卷子已经不在了，或不属于当前学生。",
          );
          return;
        }
        const nextProblems = detail.problems ?? [];
        const nextPages = detail.pages ?? [];
        if (!alive) return;
        // 先出原卷，再后台修题框（2026-11-25）：8 页旧卷的 OCR 修复实测
        // 21 秒，以前 await 在这里，用户一直停在“正在打开卷子”。
        setProblems(nextProblems);
        setPages(nextPages);
        setBboxRepairing(true);
        void (async () => {
          try {
            const repaired = await repairHomeworkBboxes(target.id);
            if (!repaired?.refined) return;
            const fixed = await fetchHomeworkSession(target.id);
            if (alive && fixed.ok) {
              setProblems(fixed.problems ?? nextProblems);
              setPages(fixed.pages ?? nextPages);
            }
          } catch {
            /* 题框自愈失败不挡打开原卷 */
          } finally {
            if (alive) setBboxRepairing(false);
          }
        })();
        const mistakes = await listMistakes().catch(() => []);
        if (alive) {
          setMistakes(mistakes);
          setMistakeCount(mistakes.length);
        }
      } catch {
        if (alive) setArchiveError("原卷加载失败，请稍后重试；一直失败就重启一下 LinKey。");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [sidParam]);

  // 题面归一：与错题本按题干前缀匹配（读题文本与入库文本基本一致）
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

  const statusOf = useCallback(
    (p: HomeworkPaperProblem, saved = false) => {
      const m = mistakeFor(p);
      // 讲解状态与错题状态是两条轴：已讲也可能仍在错题本里，不能互相覆盖。
      const mistakeLabel = !m && !p.mistake_id && saved
        ? "错题"
        : m?.status === "resolved"
          ? "已过关"
          : m
            ? "错题"
            : "";
      const parts = [p.solved ? "已讲" : "", mistakeLabel].filter(Boolean);
      return {
        label: parts.join(" · ") || "未讲",
        color: mistakeLabel
          ? (mistakeLabel === "已过关" ? "#2f7a52" : "#e15b38")
          : p.solved
            ? "#4f8f4a"
            : "#a99b88",
      };
    },
    [mistakeFor],
  );

  const kpColor = useCallback((label: string) => {
    let h = 0;
    for (let i = 0; i < label.length; i += 1) h = (h * 31 + label.charCodeAt(i)) % 360;
    return `hsl(${h} 42% 40%)`;
  }, []);

  const causeColor = useCallback((tag: string) => {
    if (tag === "calculation") return "#2c5f8a";
    if (tag === "misread") return "#7a5a2f";
    if (tag === "modeling_failure") return "#6a4a8a";
    if (tag === "reasoning_break") return "#8a3a4a";
    return "#b0501e";
  }, []);

  // 跨页连续：每页一个块，题目按 read（页序）归属；无页信息时单块兜底
  const blocks: PageBlock[] = useMemo(() => {
    if (pages.length === 0) return [{ n: 1, image: "", problems }];
    return pages.map((pg) => ({
      n: pg.n,
      image: pg.image || "",
      // 框补到下一题上沿：点选项也要能命中这道题
      problems: extendBoxesToNext(problems.filter((p) => (p.read ?? 1) === pg.n)),
    }));
  }, [pages, problems]);

  const solvedCount = useMemo(() => problems.filter((p) => p.solved).length, [problems]);

  const overlapCount = useMemo(() => {
    let count = 0;
    for (const block of blocks) {
      const boxes = block.problems
        .map((p, pi) => bboxDrafts[`${block.n}-${pi}`] ?? p.bbox)
        .filter((b): b is number[] => Boolean(b));
      for (let i = 0; i < boxes.length; i += 1) {
        for (let j = i + 1; j < boxes.length; j += 1) {
          if (bboxOverlapRatio(boxes[i], boxes[j]) > 0.35) count += 1;
        }
      }
    }
    return count;
  }, [blocks, bboxDrafts]);

  const missingBoxCount = useMemo(
    () => problems.filter((p) => !bboxStyle(p.bbox)).length,
    [problems],
  );

  const toggleBboxEdit = useCallback(() => {
    setBboxEdit((on) => !on);
    setAddMode(false);
    addDrawRef.current = null;
    setAddPreview(null);
    if (!bboxEdit) {
      setTool(null);
      showToast("拖动边框挪位置，拖边角改大小，松手就保存");
    }
  }, [bboxEdit, showToast]);

  const beginBboxDrag = useCallback((
    e: React.PointerEvent,
    pageN: number,
    index: number,
    mode: "move" | "resize",
    problem: HomeworkPaperProblem,
    handle: BboxHandle | null = null,
  ) => {
    if (!bboxEdit || !archive?.id || bboxSaving) return;
    e.stopPropagation();
    e.preventDefault();
    const pageEl = pageRefs.current[pageN];
    if (!pageEl) return;
    setCurrentPage(pageN);
    const key = `${pageN}-${index}`;
    const orig = bbox1000(bboxDrafts[key] ?? problem.bbox);
    if (!orig) return;
    const rect = pageEl.getBoundingClientRect();
    bboxDragRef.current = {
      key,
      pageN,
      index,
      problemText: problem.text,
      problemId: problem.id,
      mode,
      handle,
      startX: e.clientX,
      startY: e.clientY,
      rect,
      orig,
      next: null,
    };
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  }, [archive?.id, bboxDrafts, bboxEdit, bboxSaving]);

  const moveBboxDrag = useCallback((e: React.PointerEvent) => {
    const drag = bboxDragRef.current;
    if (!drag) return;
    e.stopPropagation();
    const dx = ((e.clientX - drag.startX) / Math.max(1, drag.rect.width)) * 1000;
    const dy = ((e.clientY - drag.startY) / Math.max(1, drag.rect.height)) * 1000;
    let [x, y, w, h] = drag.orig;
    if (drag.mode === "move") {
      x = Math.max(0, Math.min(1000 - w, x + dx));
      y = Math.max(0, Math.min(1000 - h, y + dy));
    } else if (drag.handle) {
      const handle = drag.handle;
      if (handle.includes("w")) {
        const right = x + w;
        x = Math.max(0, Math.min(right - 20, x + dx));
        w = right - x;
      }
      if (handle.includes("e")) {
        w = Math.max(20, Math.min(1000 - x, w + dx));
      }
      if (handle.includes("n")) {
        const bottom = y + h;
        y = Math.max(0, Math.min(bottom - 20, y + dy));
        h = bottom - y;
      }
      if (handle.includes("s")) {
        h = Math.max(20, Math.min(1000 - y, h + dy));
      }
    }
    const next: [number, number, number, number] = [
      Math.round(x), Math.round(y), Math.round(w), Math.round(h),
    ];
    drag.next = next;
    setBboxDrafts((prev) => ({ ...prev, [drag.key]: next }));
  }, []);

  const endBboxDrag = useCallback((e: React.PointerEvent) => {
    const drag = bboxDragRef.current;
    if (!drag) return;
    e.stopPropagation();
    bboxDragRef.current = null;
    (e.currentTarget as HTMLElement).releasePointerCapture?.(e.pointerId);
    const next = drag.next;
    if (!next || !archive?.id) return;
    setBboxSaving(true);
    void (async () => {
      try {
        const res = await editSessionProblem({
          session_id: archive.id,
          problem_text: drag.problemText,
          problem_id: drag.problemId,
          page_n: drag.pageN,
          bbox: next,
        });
        if (!res.ok) {
          showToast(res.error || "位置保存失败，请重试");
          return;
        }
        setProblems((prev) => prev.map((item) => (
          item.text === drag.problemText && (!drag.problemId || item.id === drag.problemId) && (item.read ?? 1) === drag.pageN
            ? { ...item, bbox: next }
            : item
        )));
        setBboxDrafts((prev) => {
          const copy = { ...prev };
          delete copy[drag.key];
          return copy;
        });
        showToast("题目位置已保存");
      } catch {
        showToast("位置保存失败，请稍后重试；一直失败就重启一下 LinKey");
      } finally {
        setBboxSaving(false);
      }
    })();
  }, [archive?.id, showToast]);

  /** 未框选的题：在调框模式里补一个可拖动的默认框。 */
  const createBboxForProblem = useCallback(async (
    pageN: number,
    index: number,
    problem: HomeworkPaperProblem,
  ) => {
    if (!archive?.id || bboxSaving) return;
    const y = Math.min(860, 60 + index * 90);
    const box: [number, number, number, number] = [80, y, 840, Math.min(120, 1000 - y)];
    setBboxSaving(true);
    try {
      const res = await editSessionProblem({
        session_id: archive.id,
        problem_text: problem.text,
        problem_id: problem.id,
        page_n: pageN,
        bbox: box,
      });
      if (!res.ok) {
        showToast(res.error || "补题失败，请重试");
        return;
      }
      setProblems((prev) => prev.map((item) => (
        item.text === problem.text && (!problem.id || item.id === problem.id) && (item.read ?? 1) === pageN
          ? { ...item, bbox: box }
          : item
      )));
      setBboxDrafts((prev) => ({ ...prev, [`${pageN}-${index}`]: box }));
      showToast("已补上，可以拖动调整位置");
    } catch {
      showToast("补题失败，请稍后重试；一直失败就重启一下 LinKey");
    } finally {
      setBboxSaving(false);
    }
  }, [archive?.id, bboxSaving, showToast]);

  const openAddDraft = useCallback(async (
    pageN: number,
    bbox: [number, number, number, number],
  ) => {
    if (!archive?.id) return;
    setAddMode(false);
    setAddPreview(null);
    addDrawRef.current = null;
    setAddDraft({
      pageN,
      bbox,
      text: "",
      latex: "",
      options: {},
      loading: true,
      saving: false,
      error: "",
    });
    try {
      const res = await recognizeSessionProblem({
        session_id: archive.id,
        page_n: pageN,
        bbox,
        subject: pages.find((pg) => pg.n === pageN)?.subject,
      });
      setAddDraft((prev) => prev ? {
        ...prev,
        loading: false,
        text: res.ok ? (res.question_text || "") : "",
        latex: res.ok ? (res.question_latex || "") : "",
        options: res.ok ? (res.options || {}) : {},
        error: res.ok ? "" : (res.error || "没识别出题目，可以直接手动输入"),
      } : prev);
    } catch {
      setAddDraft((prev) => prev ? {
        ...prev,
        loading: false,
        error: "没识别出题目，可以直接手动输入",
      } : prev);
    }
  }, [archive?.id, pages]);

  const beginAddBox = useCallback((e: React.PointerEvent, pageN: number) => {
    if (!addMode || !archive?.id) return;
    const pageEl = pageRefs.current[pageN];
    if (!pageEl) return;
    e.preventDefault();
    e.stopPropagation();
    const rect = pageEl.getBoundingClientRect();
    const x = clamp1000(((e.clientX - rect.left) / Math.max(1, rect.width)) * 1000);
    const y = clamp1000(((e.clientY - rect.top) / Math.max(1, rect.height)) * 1000);
    addDrawRef.current = { pageN, rect, startX: x, startY: y };
    setAddPreview({ pageN, bbox: [x, y, 0, 0] });
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  }, [addMode, archive?.id]);

  const moveAddBox = useCallback((e: React.PointerEvent) => {
    const draw = addDrawRef.current;
    if (!draw) return;
    e.preventDefault();
    e.stopPropagation();
    const x = clamp1000(((e.clientX - draw.rect.left) / Math.max(1, draw.rect.width)) * 1000);
    const y = clamp1000(((e.clientY - draw.rect.top) / Math.max(1, draw.rect.height)) * 1000);
    setAddPreview({
      pageN: draw.pageN,
      bbox: [
        Math.min(draw.startX, x),
        Math.min(draw.startY, y),
        Math.abs(x - draw.startX),
        Math.abs(y - draw.startY),
      ],
    });
  }, []);

  const endAddBox = useCallback((e: React.PointerEvent) => {
    const draw = addDrawRef.current;
    if (!draw) return;
    e.preventDefault();
    e.stopPropagation();
    addDrawRef.current = null;
    (e.currentTarget as HTMLElement).releasePointerCapture?.(e.pointerId);
    const x = clamp1000(((e.clientX - draw.rect.left) / Math.max(1, draw.rect.width)) * 1000);
    const y = clamp1000(((e.clientY - draw.rect.top) / Math.max(1, draw.rect.height)) * 1000);
    const bbox: [number, number, number, number] = [
      Math.min(draw.startX, x),
      Math.min(draw.startY, y),
      Math.abs(x - draw.startX),
      Math.abs(y - draw.startY),
    ];
    setAddPreview(null);
    if (bbox[2] < 30 || bbox[3] < 30) {
      showToast("框太小了，请把整道题框进来");
      return;
    }
    setAddMode(false);
    void openAddDraft(draw.pageN, [
      Math.round(bbox[0]),
      Math.round(bbox[1]),
      Math.round(bbox[2]),
      Math.round(bbox[3]),
    ]);
  }, [openAddDraft, showToast]);

  const cancelAddBox = useCallback(() => {
    addDrawRef.current = null;
    setAddPreview(null);
  }, []);

  const toggleAddMode = useCallback(() => {
    setAddMode((on) => {
      const next = !on;
      if (next) {
        setBboxEdit(false);
        setTool(null);
        showToast("用鼠标圈出漏掉的题目");
      } else {
        addDrawRef.current = null;
        setAddPreview(null);
      }
      return next;
    });
  }, [showToast]);

  const saveNewProblem = useCallback(async () => {
    if (!archive?.id || !addDraft || addDraft.saving) return;
    const text = addDraft.text.trim();
    if (!text) return;
    setAddDraft((prev) => prev ? { ...prev, saving: true, error: "" } : prev);
    try {
      const res = await addSessionProblem({
        session_id: archive.id,
        page_n: addDraft.pageN,
        bbox: addDraft.bbox,
        question_text: text,
        question_latex: addDraft.latex,
        options: addDraft.options,
      });
      if (!res.ok || !res.problem) {
        setAddDraft((prev) => prev ? {
          ...prev,
          saving: false,
          error: res.error || "补题保存失败，请重试",
        } : prev);
        return;
      }
      const added = res.problem as HomeworkPaperProblem;
      setProblems((prev) => [
        ...prev,
        { ...added, read: res.page_n ?? addDraft.pageN },
      ]);
      setCurrentPage(addDraft.pageN);
      setAddDraft(null);
      setAddMode(false);
      showToast("已补题并加入题目列表");
    } catch {
      setAddDraft((prev) => prev ? {
        ...prev,
        saving: false,
        error: "补题保存失败，请稍后重试；一直失败就重启一下 LinKey",
      } : prev);
    }
  }, [addDraft, archive?.id, showToast]);

  // 首屏留白：内容块垂直居中会把首页顶到顶栏下面，加载后按实际高度校正一次。
  // 带 ?page=N 时交给下面的跳页 effect，别在它后面又把视图拉回整卷中心。
  useEffect(() => {
    if (pageParam) return;
    const stage = stageRef.current;
    const wrap = wrapRef.current;
    if (!stage || !wrap) return;
    const t = setTimeout(() => {
      const wrapH = wrap.getBoundingClientRect().height;
      setPan((prev) => ({ ...prev, y: 64 - (stage.clientHeight - wrapH) / 2 }));
    }, 120);
    return () => clearTimeout(t);
  }, [blocks.length, pageParam, pages.length, loading]);



  // 结构卡批注（快）；未命中时点击触发 LLM 兜底
  const fetchHint = useCallback(async (key: string, problem: HomeworkPaperProblem, subject?: string) => {
    setHintLoading((m) => ({ ...m, [key]: true }));
    try {
      const res = (await (await apiFetch(apiUrl("/api/homework/structure-hint"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question_text: problem.text,
          subject: subject || "math",
          kp_label: kpText(problem.kp_tags),
        }),
      })).json()) as {
        ok?: boolean;
        hint?: { title?: string; one_liner?: string; traps?: Array<string | TrapItem>; coverage_check?: string[] } | null;
      };
      const h = res.hint;
      if (h) {
        setHints((m) => ({
          ...m,
          [key]: {
            title: h.title || "解题方法",
            oneLiner: h.one_liner || "",
            traps: (h.traps ?? []).map((x) => (typeof x === "string" ? x : [x.trap, x.fix].filter(Boolean).join(" → "))),
            coverage: h.coverage_check ?? [],
          },
        }));
      }
    } catch {
      /* 批注失败不挡交互 */
    } finally {
      setHintLoading((m) => ({ ...m, [key]: false }));
    }
  }, []);

  const annotate = useCallback(async (key: string, problem: HomeworkPaperProblem, subject?: string) => {
    setHintLoading((m) => ({ ...m, [key]: true }));
    try {
      const res = (await (await apiFetch(apiUrl("/api/annotate-problem"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question_text: problem.text,
          subject: subject || "math",
          kp_label: kpText(problem.kp_tags),
        }),
      })).json()) as { ok?: boolean; annotation?: { note?: string; tag?: string } | null };
      const note = res.annotation?.note;
      const tag = res.annotation?.tag;
      if (note) {
        setHints((m) => ({
          ...m,
          [key]: { title: tag || "方法提示", oneLiner: note, traps: [], coverage: [] },
        }));
      }
    } catch {
      /* 批注失败不挡交互 */
    } finally {
      setHintLoading((m) => ({ ...m, [key]: false }));
    }
  }, []);

  const zoomAt = useCallback((factor: number, cx?: number, cy?: number) => {
    setZoom((z) => {
      const next = Math.min(2.4, Math.max(0.35, z * factor));
      if (next === z) return z;
      const stage = stageRef.current;
      if (stage && typeof cx === "number" && typeof cy === "number") {
        const rect = stage.getBoundingClientRect();
        const px = cx - rect.left - rect.width / 2;
        const py = cy - rect.top - rect.height / 2;
        const k = next / z;
        setPan((p) => ({ x: px - (px - p.x) * k, y: py - (py - p.y) * k }));
      }
      return next;
    });
  }, []);

  const onWheel = useCallback(
    (e: React.WheelEvent) => {
      // 浮层（题目导航/工具栏/托盘）里的滚轮只滚动它自己，不能冒泡去缩放卷面。
      if ((e.target as HTMLElement).closest("[data-no-pan]")) return;
      e.preventDefault();
      zoomAt(e.deltaY < 0 ? 1.1 : 1 / 1.1, e.clientX, e.clientY);
    },
    [zoomAt],
  );

  /** 视口里露出面积最大的那页 = 当前页（手动拖动/缩放后撤销/导出不串页）。 */
  const syncPageFromViewport = useCallback(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const sr = stage.getBoundingClientRect();
    let best = 0;
    let bestArea = 0;
    for (const [key, el] of Object.entries(pageRefs.current)) {
      if (!el) continue;
      const r = el.getBoundingClientRect();
      const w = Math.max(0, Math.min(r.right, sr.right) - Math.max(r.left, sr.left));
      const h = Math.max(0, Math.min(r.bottom, sr.bottom) - Math.max(r.top, sr.top));
      const area = w * h;
      if (area > bestArea) {
        bestArea = area;
        best = Number(key);
      }
    }
    if (best && best !== currentPage) setCurrentPage(best);
  }, [currentPage]);

  const panRef = useRef<{ sx: number; sy: number; px: number; py: number } | null>(null);
  const touchPointsRef = useRef<Map<number, { x: number; y: number }>>(new Map());
  const pinchRef = useRef<{
    dist: number;
    zoom: number;
    cx: number;
    cy: number;
    px: number;
    py: number;
  } | null>(null);

  const startPinch = useCallback(() => {
    const points = [...touchPointsRef.current.values()];
    const stage = stageRef.current;
    if (points.length < 2 || !stage) return;
    const [a, b] = points;
    const dist = Math.hypot(a.x - b.x, a.y - b.y);
    if (dist < 8) return;
    const rect = stage.getBoundingClientRect();
    pinchRef.current = {
      dist,
      zoom,
      cx: (a.x + b.x) / 2 - rect.left - rect.width / 2,
      cy: (a.y + b.y) / 2 - rect.top - rect.height / 2,
      px: pan.x,
      py: pan.y,
    };
    panRef.current = null;
  }, [pan, zoom]);

  const onPointerDown = useCallback(
    (e: React.PointerEvent) => {
      if ((e.target as HTMLElement).closest("[data-no-pan]")) return;
      if (card) return;
      if (e.pointerType === "touch") {
        touchPointsRef.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (touchPointsRef.current.size === 2) {
          startPinch();
          return;
        }
      }
      panRef.current = { sx: e.clientX, sy: e.clientY, px: pan.x, py: pan.y };
      (e.currentTarget as HTMLElement).style.cursor = "grabbing";
    },
    [pan, card, startPinch],
  );
  const onPointerMove = useCallback((e: React.PointerEvent) => {
    if (e.pointerType === "touch") {
      const points = touchPointsRef.current;
      if (points.has(e.pointerId)) {
        points.set(e.pointerId, { x: e.clientX, y: e.clientY });
      }
      const pinch = pinchRef.current;
      const pair = [...points.values()];
      if (pinch && pair.length >= 2) {
        const [a, b] = pair;
        const dist = Math.hypot(a.x - b.x, a.y - b.y);
        if (pinch.dist > 0) {
          const next = Math.min(2.4, Math.max(0.35, pinch.zoom * (dist / pinch.dist)));
          const k = next / pinch.zoom;
          setZoom(next);
          setPan({
            x: pinch.cx - (pinch.cx - pinch.px) * k,
            y: pinch.cy - (pinch.cy - pinch.py) * k,
          });
        }
        return;
      }
    }
    const ref = panRef.current;
    if (!ref) return;
    setPan({ x: ref.px + (e.clientX - ref.sx), y: ref.py + (e.clientY - ref.sy) });
  }, []);
  const onPointerUp = useCallback((e: React.PointerEvent) => {
    const hadPinch = Boolean(pinchRef.current);
    touchPointsRef.current.delete(e.pointerId);
    if (touchPointsRef.current.size < 2) pinchRef.current = null;
    const wasPanning = Boolean(panRef.current);
    panRef.current = null;
    (e.currentTarget as HTMLElement).style.cursor = "";
    if (hadPinch || wasPanning) syncPageFromViewport();
  }, [syncPageFromViewport]);

  const jumpToPage = useCallback((n: number) => {
    setCurrentPage(n);
    const el = pageRefs.current[n];
    const stage = stageRef.current;
    if (!el || !stage) return;
    // 用实际屏幕矩形校正，不再拿 offsetTop 估——多页卷/缩放后更准。
    const r = el.getBoundingClientRect();
    const sr = stage.getBoundingClientRect();
    setPan((p) => ({ x: p.x, y: p.y - (r.top - sr.top) + 72 }));
  }, []);

  // 错题本「原卷」带 ?page=N 进来：等页面块渲染完后跳到源页。
  useEffect(() => {
    if (loading || !pageParam || !pages.length) return;
    if (!pages.some((p) => p.n === pageParam)) return;
    const key = `${sidParam}:${pageParam}`;
    if (pageJumpRef.current === key) return;
    const t = setTimeout(() => {
      pageJumpRef.current = key;
      jumpToPage(pageParam);
    }, 160);
    return () => clearTimeout(t);
  }, [loading, pageParam, pages, jumpToPage, sidParam]);

  const focusProblem = useCallback(
    (blockIdx: number, pageN: number, idx: number) => {
      setCurrentPage(pageN);
      const el = document.querySelector(`[data-prob="${pageN}-${idx}"]`);
      const stage = stageRef.current;
      if (!stage) return;
      if (!el) {
        // 没有题框（读题未框选）：先跳到该页顶部，再把题目卡片打开（居中）
        jumpToPage(pageN);
        const rect = stage.getBoundingClientRect();
        window.setTimeout(
          () => setCard({ block: blockIdx, index: idx, x: rect.width / 2, y: rect.height / 2 }),
          260,
        );
        return;
      }
      const r = el.getBoundingClientRect();
      const sr = stage.getBoundingClientRect();
      setPan((p) => ({
        x: p.x - ((r.left + r.width / 2) - (sr.left + sr.width / 2)),
        y: p.y - ((r.top + r.height / 2) - (sr.top + sr.height / 2)),
      }));
      setCard(null);
    },
    [jumpToPage],
  );

  // 错题本「原卷」带 ?bbox=x,y,w,h 进来（2026-12-04）：错题只存了 OCR 溯源
  // 框、没存页内序号，这里按框与题框的交集找那道题，居中并闪一下。
  const bboxFocusRef = useRef("");
  useEffect(() => {
    if (loading || !pages.length || !bboxParamRaw) return;
    const key = `${sidParam}:${bboxParamRaw}`;
    if (bboxFocusRef.current === key) return;
    const parts = bboxParamRaw.split(",").map((v) => Number(v));
    const box = bbox1000(parts.length === 4 && parts.every(Number.isFinite) ? parts : null);
    if (!box) return;
    const timer = window.setTimeout(() => {
      let best = { bi: -1, pi: -1, ratio: 0 };
      blocks.forEach((b, bi) => {
        b.problems.forEach((p, pi) => {
          const ratio = bboxOverlapRatio(p.bbox, box);
          if (ratio > best.ratio) best = { bi, pi, ratio };
        });
      });
      bboxFocusRef.current = key;
      // 交集不足 1/4：宁可不定位，也别把学生带到另一道题上。
      if (best.bi >= 0 && best.ratio >= 0.25) {
        focusProblem(best.bi, blocks[best.bi].n, best.pi);
        setFlashBbox(`${blocks[best.bi].n}-${best.pi}`);
        window.setTimeout(() => setFlashBbox(""), 2400);
      }
    }, 260);
    return () => window.clearTimeout(timer);
  }, [loading, pages.length, bboxParamRaw, sidParam, blocks, focusProblem]);

  // ?fresh=1（2026-12-10）：上传/拍照读题后直接落在这里，画布上不给任何提示的话
  // 学生会以为流程卡住了。一句话把下一步说清，然后把这个参数从地址栏抹掉——
  // 刷新或从历史回来不再重复弹。
  const freshHintRef = useRef("");
  useEffect(() => {
    if (loading || !freshParam) return;
    const total = blocks.reduce((n, b) => n + b.problems.length, 0);
    const key = `${sidParam}:${freshParam}`;
    if (freshHintRef.current === key) return;
    freshHintRef.current = key;
    if (total > 0) {
      showToast(`切出 ${total} 道题，点哪一道就能讲`);
    }
    if (typeof window !== "undefined") {
      window.history.replaceState(
        null,
        "",
        scopedUrl(`/tutor/canvas?sid=${encodeURIComponent(sidParam)}`),
      );
    }
  }, [loading, freshParam, sidParam, blocks, showToast]);

  const navLabel = useCallback((text?: string) => {
    const raw = (text || "")
      .replace(/^\s*\d{1,2}\s*[.．、]\s*/, "")
      .replace(/\$\$?[^$]*\$\$?/g, "…")
      .replace(/\\[a-zA-Z]+/g, "")
      .replace(/\s+/g, " ")
      .trim();
    return raw.slice(0, 16);
  }, []);

  const openCard = useCallback((block: number, index: number, clientX?: number, clientY?: number) => {
    const stage = stageRef.current;
    if (!stage) return;
    const pageN = blocks[block]?.n;
    if (pageN) setCurrentPage(pageN);
    const rect = stage.getBoundingClientRect();
    const x = typeof clientX === "number" ? clientX - rect.left : rect.width / 2;
    const y = typeof clientY === "number" ? clientY - rect.top : rect.height / 2;
    setCard({ block, index, x, y });
    setDragDelta(null);
    setEditingCardText(null);
    setRereadingCard(false);
  }, [blocks]);

  useEffect(() => {
    if (!featureFlags.problemVideoLessonUi) return;
    let alive = true;
    fetch("/api/homework/video-lessons")
      .then((r) => r.json())
      .then((data: { lessons?: LessonLike[] }) => {
        if (alive && Array.isArray(data.lessons)) setLessons(data.lessons);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [featureFlags.problemVideoLessonUi]);

  const cardBlock = card ? blocks[card.block] : null;
  const cardProblem = card && cardBlock ? cardBlock.problems[card.index] : null;
  const cardLessonTurn = useMemo(
    () => (cardProblem?.text ? findLessonForQuestion(cardProblem.text, lessons) : null),
    [cardProblem?.text, lessons],
  );

  // Esc 关闭题目卡：卡片变大后盖住卷面更多，键盘退出要顺手。
  useEffect(() => {
    if (!card) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setCard(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [card]);

  // 卡片高度用实际渲染值做拖拽 clamp：用固定 310/620 会让大卡片在拖动时
  // 提前顶到画布上缘，看起来像“拖不动/拖不进托盘”。
  useLayoutEffect(() => {
    if (!card) {
      setCardHeight(0);
      return;
    }
    const el = cardRef.current;
    if (!el) return;
    const measure = () => setCardHeight(el.offsetHeight);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [card]);

  const problemLabel = useCallback(
    (block: PageBlock, index: number) =>
      (pages.length > 1 ? `第${block.n}页·` : "") + questionLabel(block.problems,index),
    [pages.length],
  );

  const refineBoxes = useCallback(async () => {
    if (!archive?.id || refining) return;
    setRefining(true);
    try {
      const res = (await (await apiFetch(
        apiUrl(`/api/homework/session/${encodeURIComponent(archive.id)}/refine-bboxes`),
        { method: "POST" },
      )).json()) as { ok?: boolean; refined?: number; error?: string };
      if (!res.ok) {
        showToast(res.error || "对齐失败，请重试");
        return;
      }
      const detail = await fetchHomeworkSession(archive.id);
      if (detail.ok) {
        setProblems(detail.problems ?? []);
        setPages(detail.pages ?? []);
      }
      const refined = res.refined ?? 0;
      showToast(
        refined
          ? `已重新对齐 ${refined} 题`
          : "没找到可以对齐的题号，建议把这一页拍清楚后重新识别",
      );
    } catch {
      showToast("对齐失败，请重试");
    } finally {
      setRefining(false);
    }
  }, [archive, refining, showToast]);

  const collect = useCallback(
    async (blockIdx: number, index: number) => {
      const block = blocks[blockIdx];
      const p = block?.problems[index];
      if (!p) return;
      const label = problemLabel(block, index);
      if (p.mistake_id || savedLabels.includes(label)) {
        showToast("这道题已经在错题本里了");
        setCard(null);
        return;
      }
      // 双击竞态：上一次 saveMistake 还在途时直接忽略这次点击。
      if (collectSavingRef.current) return;
      collectSavingRef.current = true;
      try {
        const res = await saveMistake({
          question_text: p.text,
          question_latex: p.latex,
          subject: pages.find((pg) => pg.n === block.n)?.subject,
          grade_band: pages.find((pg) => pg.n === block.n)?.band,
          options: p.options,
          source_bbox: p.bbox ?? null,
          source_page_id: `${archive?.id ?? ""}:read_${block.n}`,
          note: hints[`${block.n}-${index}`]?.oneLiner || "",
        });
        if (res.ok) {
          setSavedLabels((prev) => [...prev, label]);
          setMistakeCount((n) => n + 1);
          showToast(`已收进错题本 · ${label}（等家长看一眼）`);
        } else {
          showToast(res.error || "保存失败，请重试");
        }
      } catch {
        showToast("保存失败，请检查本机服务后重试");
      } finally {
        collectSavingRef.current = false;
        setCard(null);
      }
    },
    [blocks, archive, pages, savedLabels, hints, problemLabel, showToast],
  );

  const rereadCardProblem = useCallback(async () => {
    if (!archive?.id || !cardBlock || !cardProblem || rereadingCard) return;
    setRereadingCard(true);
    setEditingCardText(null);
    try {
      const res = await rereadSessionProblem({
        session_id: archive.id,
        page_n: cardBlock.n,
        problem_text: cardProblem.text,
        bbox: cardProblem.bbox ?? undefined,
        subject: pages.find((pg) => pg.n === cardBlock.n)?.subject,
      });
      if (!res.ok || !res.problem) {
        showToast(res.error || "重新识别失败，请稍后重试");
        return;
      }
      const updated = res.problem;
      setProblems((prev) => prev.map((item) => {
        const same = cardProblem.id && item.id
          ? item.id === cardProblem.id
          : item.text === cardProblem.text && (item.read ?? 1) === cardBlock.n;
        return same ? { ...item, ...updated, read: cardBlock.n } : item;
      }));
      showToast("题目已重新识别");
    } catch {
      showToast("重新识别失败，请稍后重试；一直失败就重启一下 LinKey");
    } finally {
      setRereadingCard(false);
    }
  }, [archive?.id, cardBlock, cardProblem, pages, rereadingCard, showToast]);

  const saveCardText = useCallback(async () => {
    if (!archive?.id || !cardBlock || !cardProblem || editingCardText === null || savingCardText) return;
    const nextText = editingCardText.trim();
    if (!nextText) return;
    setSavingCardText(true);
    try {
      const res = await editSessionProblem({
        session_id: archive.id,
        problem_text: cardProblem.text,
        page_n: cardBlock.n,
        problem_id: cardProblem.id,
        question_text: nextText,
        options: editingOptions,
        latex: "",
      });
      if (!res.ok) {
        showToast(res.error || "题干保存失败，请重试");
        return;
      }
      setProblems((prev) => prev.map((item) => {
        const same = cardProblem.id && item.id
          ? item.id === cardProblem.id
          : item.text === cardProblem.text && (item.read ?? 1) === cardBlock.n;
        return same && item.text === cardProblem.text && (item.read ?? 1) === cardBlock.n ? { ...item, text: nextText, latex: "", options: editingOptions } : item;
      }));
      setEditingCardText(null);
      showToast("题干和选项已保存");
    } catch {
      showToast("题干保存失败，请稍后重试；一直失败就重启一下 LinKey");
    } finally {
      setSavingCardText(false);
    }
  }, [archive?.id, cardBlock, cardProblem, editingCardText, editingOptions, savingCardText, showToast]);

  const [scope,setScope]=useState<Scope>({});
  useEffect(()=>setScope({}),[card?.block,card?.index,cardProblem?.text,archive?.id]);
  const explain = useCallback(
    async (blockIdx: number, index: number, mode: SolveModeId) => {
      const key = `${blockIdx}-${index}`;
      if (explainingKey) return;
      const p = blocks[blockIdx]?.problems[index];
      if (!p) return;
      setExplainingKey(key);
      try {
        // 解题方式 / 顺序 / 提示词全应用一份（lib/solve-modes）；这里只裁题图。
        const imageDataUrl =
          (await cropProblemImage(
                blocks[blockIdx]?.image || "",
                p.bbox,
                1400,
                p.figure_bbox,
                safeCropMargin(p,blocks[blockIdx].problems),
              )) || undefined;
        if (blocks[blockIdx]?.image && p.bbox && !imageDataUrl) {
          showToast("裁图失败，请检查题框后重试");
          setExplainingKey("");
          return;
        }
        const combined = await combineQuestion(blocks,blockIdx,index,scope,
          problemPromptText({ text: p.text, options: p.options }),imageDataUrl);
        const question = combined.text;
        const send = () =>
          startSolveInChat(
            {
              mode,
              text: question,
              imageDataUrl:combined.image,
              checkImage: Boolean(blocks[blockIdx]?.image && !imageDataUrl && (p.figure_bbox || /如图|见图|下图/.test(question))),
              paperSessionId: archive?.id,
            },
            (href) => router.push(href),
          );
        // 整卷入口先查解题记录：同一道题重拍/重新导入时不再重解。
        try {
          const hit = await lookupSolutionCard({
            question_text: question,
            child_id: getActiveChildId(),
          });
          if (hit.ok && hit.card) {
            setExplainingKey("");
            setRecall({ question, send });
            return;
          }
        } catch {
          // 查询失败直接正常讲解
        }
        send();
      } catch {
        showToast("无法组合题图，请核对题框或取消补充题块");
        // 裁图失败不跳转：把讲法按钮放开，让学生重试或换一种讲法。
        setExplainingKey("");
      }
    },
    [blocks, archive, router, explainingKey, showToast, scope],
  );

  // 卡片拖拽：拖到错题托盘 = 收题
  const explainTeachBack = useCallback(
    async (blockIdx: number, index: number) => {
      const p = blocks[blockIdx]?.problems[index];
      if (!p) return;
      if (archive?.id) setActivePaper(archive.id);
      setAnswerMode("guided");
      setPendingPromptPayload({
        text: teachBackPrompt(problemPromptText({ text: p.text, options: p.options })),
        capability: "deep_solve",
        paperSessionId: archive?.id,
        imageDataUrl:
          (await cropProblemImage(
            blocks[blockIdx]?.image || "",
            p.bbox,
            1400,
            p.figure_bbox,
            safeCropMargin(p,blocks[blockIdx].problems),
          )) || undefined,
      });
      router.push("/tutor/chat");
    },
    [blocks, archive, router],
  );

  const dragRef = useRef<{ block: number; index: number; sx: number; sy: number } | null>(null);
  const onCardDragStart = (e: React.PointerEvent) => {
    if (!card) return;
    if ((e.target as HTMLElement).closest("button")) return;
    e.preventDefault();
    dragRef.current = { block: card.block, index: card.index, sx: e.clientX, sy: e.clientY };
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  };
  const onCardDragMove = (e: React.PointerEvent) => {
    const d = dragRef.current;
    if (!d) return;
    setDragDelta({ x: e.clientX - d.sx, y: e.clientY - d.sy });
    const tray = trayRef.current;
    if (tray) {
      const r = tray.getBoundingClientRect();
      setOverTray(e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom);
    }
  };
  const onCardDragEnd = (e: React.PointerEvent) => {
    const d = dragRef.current;
    if (!d) return;
    dragRef.current = null;
    const tray = trayRef.current;
    const r = tray?.getBoundingClientRect();
    const dropped = Boolean(r && e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom);
    setOverTray(false);
    setDragDelta(null);
    if (dropped) void collect(d.block, d.index);
  };
  const onCardDragCancel = () => {
    dragRef.current = null;
    setOverTray(false);
    setDragDelta(null);
  };

  /**
   * 回看清理稿（2026-12-04 P1）：上次「清空重做 / AI 清理」产出的空白卷已经
   * 随会话入档（blank_cloud 优先、本地 blank 兜底）。重进画布必须接着看清理
   * 稿——否则孩子刷新一次就退回带手写的原卷，重做就白做了；而笔迹层是按
   * 清理稿画的，压回原卷还会出现「新笔迹 + 旧答案」的重影。
   * 只水合一次：后续题框自愈会再次 setPages，不能把用户手动「结束重做」推翻。
   */
  const redoHydratedRef = useRef("");
  const canvasSid = archive?.id || sidParam || "";
  // 换卷子（?sid= 变化不会卸载组件）时先清掉上一卷的清理稿，避免串图；
  // 接着由下面的水合把本卷的清理稿补回来。
  useEffect(() => {
    setRedoImages({});
    setRedoMode(false);
    redoHydratedRef.current = "";
  }, [canvasSid]);
  useEffect(() => {
    if (!pages.length) return;
    const sidKey = canvasSid;
    if (!sidKey || redoHydratedRef.current === sidKey) return;
    const clean: Record<number, string> = {};
    for (const page of pages) {
      const n = Number(page.n) || 0;
      const url = page.blank_cloud || page.blank;
      if (n && url) clean[n] = url;
    }
    if (!Object.keys(clean).length) return;
    redoHydratedRef.current = sidKey;
    setRedoImages((prev) => ({ ...clean, ...prev }));
    // 只有整卷都清理过才进「重做」态：混合卷（部分页 AI 失败）直接标重做，
    // 会让人以为每页都空白，其实还有几页带着旧答案。
    setRedoMode(pages.every((page) => !!clean[Number(page.n) || 0]));
  }, [canvasSid, pages]);

  const annotationKey = `linkey.canvas-annotations.${sidParam || archive?.id || "draft"}`;

  useEffect(() => {
    // 先落盘保护：读取完成前不能把初始空对象写回去，否则刷新会擦掉手写。
    setAnnotationsHydrated(false);
    try {
      const raw = window.localStorage.getItem(annotationKey);
      setAnnotations(raw ? (JSON.parse(raw) as Record<number, AnnotationStroke[]>) : {});
      setUndoStacks({});
      setRedoStacks({});
    } catch {
      setAnnotations({});
    } finally {
      setAnnotationsHydrated(true);
    }
  }, [annotationKey]);

  useEffect(() => {
    if (!annotationsHydrated) return;
    try {
      window.localStorage.setItem(annotationKey, JSON.stringify(annotations));
    } catch {
      /* 存储已满时不影响当前绘画 */
    }
  }, [annotations, annotationKey, annotationsHydrated]);

  const applyAnnotations = useCallback((pageN: number, next: AnnotationStroke[]) => {
    // 在哪一页落笔，哪一页就是当前页；撤销/清空/导出跟着它走。
    setCurrentPage(pageN);
    setAnnotations((prev) => {
      const current = prev[pageN] || [];
      setUndoStacks((stacks) => ({
        ...stacks,
        [pageN]: [...(stacks[pageN] || []), current].slice(-40),
      }));
      setRedoStacks((stacks) => ({ ...stacks, [pageN]: [] }));
      return { ...prev, [pageN]: next };
    });
  }, []);

  const undoPage = useCallback(() => {
    const pageN = currentPage;
    setAnnotations((prev) => {
      const stack = undoStacks[pageN] || [];
      if (!stack.length) return prev;
      const previous = stack[stack.length - 1];
      setUndoStacks((stacks) => ({ ...stacks, [pageN]: stack.slice(0, -1) }));
      setRedoStacks((stacks) => ({
        ...stacks,
        [pageN]: [...(stacks[pageN] || []), prev[pageN] || []],
      }));
      return { ...prev, [pageN]: previous };
    });
  }, [currentPage, undoStacks]);

  const redoPage = useCallback(() => {
    const pageN = currentPage;
    setAnnotations((prev) => {
      const stack = redoStacks[pageN] || [];
      if (!stack.length) return prev;
      const next = stack[stack.length - 1];
      setRedoStacks((stacks) => ({ ...stacks, [pageN]: stack.slice(0, -1) }));
      setUndoStacks((stacks) => ({
        ...stacks,
        [pageN]: [...(stacks[pageN] || []), prev[pageN] || []],
      }));
      return { ...prev, [pageN]: next };
    });
  }, [currentPage, redoStacks]);

  const clearPage = useCallback(() => {
    applyAnnotations(currentPage, []);
  }, [applyAnnotations, currentPage]);

  const enterRedoMode = useCallback(async () => {
    if (!archive?.id || redoBusy) return;
    setRedoBusy(true);
    // AI 重画单页约 60-90s，先给用户一个明确预期，避免以为卡死
    showToast("正在用 AI 清理手写（每页约 1 分钟）…");
    try {
      const next: Record<number, string> = {};
      const cloudPages: number[] = [];
      const localPages: number[] = [];
      /** 本地/云端都失败时把真实原因带给用户（不再只说“稍后重试”）。 */
      let lastError = "";
      const targets = pages.length ? pages : [{ n: 1 }];
      // 原始页图宽高比，用于校验云端返回是否跑偏
      const pageAspect = await new Promise<number>((resolve) => {
        const img0 = blocks[0]?.image;
        if (!img0) return resolve(0);
        const im = new Image();
        im.onload = () => resolve(im.naturalWidth / im.naturalHeight);
        im.onerror = () => resolve(0);
        im.src = img0;
      });

      type CleanResult = { n: number; image?: string; error?: string };
      // 云端 Seedream 是空白卷的唯一主通道（密集手写卷上本地按框 cleanup 会
      // 连印刷题干一起抹）。后端已把生成图 resize 回原卷尺寸、并按页缓存，
      // 这里只负责兜底：请求失败/未配置/额度耗尽 → 该页转本地 TELEA。
      // 全部页面并发发出——串行时三页密卷要等 30s+。
      const cloudResults = await Promise.all<CleanResult>(
        targets.map(async (pg) => {
          try {
            const cloudRes = await apiFetch(apiUrl(`/api/homework/seededit-clean`), {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ session_id: archive.id, page_n: pg.n }),
            });
            const cloudData = (await cloudRes.json()) as {
              ok?: boolean;
              image?: string;
              error?: string;
              cached?: boolean;
            };
            if (cloudData.ok && cloudData.image) {
              // 双保险：结果图宽高比必须贴近原卷（±6%）。画布上的笔迹与题框
              // 都是 0-1000 归一化坐标，比例一变，笔迹就会相对题目上下漂。
              const okRatio = await new Promise<boolean>((resolve) => {
                const im = new Image();
                im.onload = () => {
                  const ratio = im.naturalWidth / im.naturalHeight;
                  resolve(!pageAspect || (ratio > pageAspect * 0.94 && ratio < pageAspect * 1.06));
                };
                im.onerror = () => resolve(false);
                im.src = cloudData.image!;
              });
              if (okRatio) return { n: pg.n, image: cloudData.image };
            }
            return { n: pg.n, error: cloudData.error || "" };
          } catch {
            return { n: pg.n, error: "" };
          }
        }),
      );

      const failedPages: number[] = [];
      for (const item of cloudResults) {
        if (item.image) {
          next[item.n] = item.image;
          cloudPages.push(item.n);
        } else {
          if (item.error) lastError = item.error;
          failedPages.push(item.n);
        }
      }

      if (failedPages.length) {
        const localResults = await Promise.all<CleanResult>(
          failedPages.map(async (n) => {
            try {
              const res = await apiFetch(
                apiUrl(`/api/homework/session/${encodeURIComponent(archive.id)}/blank-paper`),
                {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ page_n: n }),
                },
              );
              const data = (await res.json()) as {
                ok?: boolean;
                image?: string;
                error?: string;
                needs_cloud?: boolean;
              };
              if (data.ok && data.image) return { n, image: data.image };
              return { n, error: data.error || "" };
            } catch {
              return { n, error: "" };
            }
          }),
        );
        for (const item of localResults) {
          if (item.image) {
            next[item.n] = item.image;
            localPages.push(item.n);
          } else if (item.error) {
            lastError = item.error;
          }
        }
      }
      if (!Object.keys(next).length) {
        showToast(lastError || "本卷没有可清除的手写或红笔");
        return;
      }
      // 合并而不是覆盖：本次只清了几页时，之前已归档的清理稿不能丢，
      // 否则那几页会掉回带手写的原卷。
      setRedoImages((prev) => ({ ...prev, ...next }));
      // 清空重做 = 换一张干净卷纸，画布上的红笔/荧光笔也必须一起撤掉：
      // 否则清理稿上还压着旧笔迹，"空白卷"并不空白。走 applyAnnotations
      // 清空 → 每页都进撤销栈，误清可逐页撤回。
      for (const n of Object.keys(next).map(Number)) {
        if ((annotations[n] || []).length) applyAnnotations(n, []);
      }
      setRedoMode(true);
      setTool("pen");
      if (cloudPages.length && !localPages.length) {
        showToast("已清空手写，开始重做；AI 清理稿请先核对题号是否连续、题干是否完整");
      } else if (cloudPages.length && localPages.length) {
        showToast(
          `已清空手写，开始重做：第 ${cloudPages.join("、")} 页为 AI 清理；` +
            `第 ${localPages.join("、")} 页 AI 暂不可用、已用本地清理（密集笔迹可能残留）`,
        );
      } else {
        showToast("已清空手写，开始重做；本地清理只适合零星笔迹，密集手写建议连网后用 AI 清理重做");
      }
    } catch {
      showToast("没能准备好重做，请稍后重试");
    } finally {
      setRedoBusy(false);
    }
  }, [annotations, applyAnnotations, archive?.id, pages, redoBusy, showToast]);

  const exportPage = useCallback(async () => {
    const block = blocks.find((item) => item.n === currentPage) || blocks[0];
    const src = redoImages[block?.n ?? currentPage] || block?.image;
    if (!src) {
      showToast("当前页没有可导出的图片");
      return;
    }
    try {
      const image = await new Promise<HTMLImageElement>((resolve, reject) => {
        const img = new Image();
        img.onload = () => resolve(img);
        img.onerror = () => reject(new Error("image load failed"));
        img.src = src;
      });
      const W = image.naturalWidth || 1600;
      const H = image.naturalHeight || 1200;
      const canvas = document.createElement("canvas");
      canvas.width = W;
      canvas.height = H;
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("canvas unavailable");
      ctx.drawImage(image, 0, 0, W, H);
      for (const stroke of annotations[block?.n ?? currentPage] || []) {
        if (stroke.points.length < 2) continue;
        ctx.save();
        ctx.strokeStyle = stroke.color;
        ctx.globalAlpha = stroke.tool === "highlight" ? 0.35 : 0.9;
        // 笔宽换算（2026-12-04 P3）：画布上的笔画用 non-scaling-stroke 按
        // CSS 像素描边，相对页宽约 width/1000；导出早先按 min(W,H) 折算，
        // 竖版卷上只有屏幕的六成粗。这里统一按页宽折算，纸上/屏幕一致。
        ctx.lineWidth = Math.max(1, (stroke.width / 1000) * W);
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        if (stroke.tool === "highlight") ctx.globalCompositeOperation = "multiply";
        ctx.beginPath();
        stroke.points.forEach((point, index) => {
          const x = (point.x / 1000) * W;
          const y = (point.y / 1000) * H;
          if (index === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.stroke();
        ctx.restore();
      }
      const a = document.createElement("a");
      a.href = canvas.toDataURL("image/png");
      a.download = `原卷-第${block?.n ?? currentPage}页.png`;
      a.click();
      showToast("已导出当前页 PNG");
    } catch {
      showToast("导出失败，请重试");
    }
  }, [annotations, blocks, currentPage, redoImages, showToast]);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--lt-muted)]">
        <Loader2 size={16} className="animate-spin" /> 正在打开卷子…
      </div>
    );
  }

  if (archiveError) {
    return (
      <div className="lt-page lt-page-narrow items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <span className="lt-empty-icon"><Camera size={22} /></span>
          <div className="text-[14px] font-semibold">这份卷子打不开</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">{archiveError}</p>
          <div className="mt-1 flex gap-2">
            <Link href="/tutor/papers" className="lt-btn lt-btn-primary lt-btn-sm">回试卷库</Link>
            <Link href="/tutor/capture" className="lt-btn lt-btn-soft lt-btn-sm">去拍一页</Link>
          </div>
        </div>
      </div>
    );
  }

  if (!archive) {
    return (
      <div className="lt-page lt-page-narrow items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <span className="lt-empty-icon"><Camera size={22} /></span>
          <div className="text-[14px] font-semibold">还没有拍过卷子</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">拍下整页，题目会自动圈出来，再回到这里点题讲解。</p>
          <Link href="/tutor/capture" className="lt-btn lt-btn-primary lt-btn-sm mt-1">去拍一页</Link>
        </div>
      </div>
    );
  }

  // 半页卷/整页识别全失败时，画布不该是一张毫无提示的白图（对齐题目列表空态）。
  // 空白卷还原、纯手写标注是合法的 0 题场景——给「继续打开画布」出口。
  if (problems.length === 0 && !emptyBypass) {
    return (
      <div className="lt-page lt-page-narrow items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <span className="lt-empty-icon"><BookX size={22} /></span>
          <div className="text-[14px] font-semibold">这份卷子还没有识别出题目</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">换一页更清晰的照片重读，或在画布里核对原卷。</p>
          <div className="mt-1 flex gap-2">
            <Link href="/tutor/capture" className="lt-btn lt-btn-primary lt-btn-sm">去拍一页</Link>
            <Link href="/tutor/papers" className="lt-btn lt-btn-soft lt-btn-sm">回试卷库</Link>
            <button type="button" onClick={() => setEmptyBypass(true)} className="lt-btn lt-btn-soft lt-btn-sm">
              仍要打开画布（标注 / 还原用）
            </button>
          </div>
        </div>
      </div>
    );
  }

  const stageW = stageRef.current?.clientWidth ?? 900;
  const stageH = stageRef.current?.clientHeight ?? 640;
  // 2026-11-25：题目卡从 356px 的小浮层放大为“可读操作卡”。
  // 桌面 460px，窄屏按视口收缩；高度随窗口限制，内部滚动，不再靠固定 310px。
  const cardW = Math.min(460, Math.max(240, stageW - 24));
  const cardMaxHeight = Math.min(620, Math.max(260, stageH - 80));
  // 首次渲染还没量到真实高度时用保守值，量到后按实际高度 clamp。
  const cardH = cardHeight || Math.min(cardMaxHeight, 420);
  const cardLeft = card ? Math.max(12, Math.min(stageW - cardW - 12, card.x - cardW / 2 + (dragDelta?.x ?? 0))) : 0;
  const cardTop = card ? Math.max(60, Math.min(stageH - cardH - 12, card.y + 12 + (dragDelta?.y ?? 0))) : 0;
  const cardKp = cardProblem ? kpText(cardProblem.kp_tags) : "";
  const cardPage = cardBlock ? pages.find((pg) => pg.n === cardBlock.n) : null;
  const cardMeta = [subjectCn(cardPage?.subject), bandCn(cardPage?.band)]
    .filter(Boolean)
    .join(" · ");
  const wrongCount = problems.filter((p) => p.teacher_verdict === "incorrect").length;
  // 题干里已经带 A./B./C./D. 选项时不再重复渲染一遍选项网格。
  const cardHasInlineOptions = Boolean(
    cardProblem &&
      /[AＡ][.．、]/.test(cardProblem.text) &&
      /[BＢ][.．、]/.test(cardProblem.text),
  );

  return (
    <div className="relative h-full w-full overflow-hidden">
      <div
        ref={stageRef}
        className="absolute inset-0 touch-none select-none bg-[var(--background)]"
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onPointerLeave={onPointerUp}
      >
        {/* 顶部：卷名 + 页跳转 + 批注开关 */}
        <div className="lt-canvas-bar absolute left-3 right-3 top-3 z-20 flex flex-wrap items-center gap-3 rounded-2xl px-4 py-2.5" data-no-pan>
          <span className="min-w-0 max-w-[40%] truncate text-[12.5px] font-medium text-[var(--lt-ink-2)]">{cleanPaperTitle(archive.name) || "未命名试卷"}</span>
          {bboxRepairing ? (
            <span className="lt-chip flex items-center gap-1" data-tone="amber">
              <Loader2 size={10} className="animate-spin" />
              对齐题目位置…
            </span>
          ) : null}
          {pages.length > 1 ? (
            <span className="flex gap-1">
              {pages.map((pg) => (
                <button
                  key={pg.n}
                  type="button"
                  onClick={() => jumpToPage(pg.n)}
                  className="lt-chip lt-chip-lg transition-colors hover:!bg-[rgba(225,91,56,0.12)] hover:!text-[var(--lt-coral)]"
                >
                  第 {pg.n} 页
                </button>
              ))}
            </span>
          ) : null}
          <span className="flex-1" />
          {archive?.id && wrongCount > 0 ? (
            <Link
              href={`/tutor/paper?sid=${encodeURIComponent(archive.id)}&review=1`}
              className="lt-btn lt-btn-soft lt-btn-sm"
              title="只看老师判错的题"
            >
              <BookX size={14} strokeWidth={1.8} />
              看老师判错的题 {wrongCount}
            </Link>
          ) : null}
          {archive?.id ? (
            <Link
              href={`/tutor/paper?sid=${encodeURIComponent(archive.id)}`}
              className="lt-btn lt-btn-soft lt-btn-sm"
              title="切到题目列表，一题一题讲"
            >
              <ListChecks size={14} strokeWidth={1.8} />
              列表
            </Link>
          ) : null}
          <button
            type="button"
            aria-pressed={tocOpen}
            onClick={() => setTocOpen((v) => !v)}
            className={`lt-btn lt-btn-sm ${
              tocOpen
                ? "border border-[rgba(225,91,56,0.35)] bg-[rgba(225,91,56,0.09)] text-[var(--lt-coral)]"
                : "lt-btn-soft"
            }`}
          >
            <ListTree size={14} strokeWidth={1.8} />
            目录
          </button>
          <div className="relative">
            <button
              type="button"
              aria-expanded={layersOpen}
              aria-haspopup="menu"
              onClick={() => setLayersOpen((v) => !v)}
              className={`lt-btn lt-btn-sm ${
                layers.red || layers.kp || layers.cause || layers.mastery
                  ? "lt-btn-primary"
                  : "lt-btn-soft"
              }`}
            >
              <Layers size={14} strokeWidth={1.8} />
              显示标注
            </button>
            {layersOpen ? (
              <div role="menu" className="lt-card absolute right-0 top-10 z-30 w-[204px] p-2.5">
                {([
                  ["red", "老师的红笔"],
                  ["kp", "这题考什么"],
                  ["cause", "错在哪"],
                  ["mastery", "练熟没"],
                ] as Array<[keyof typeof layers, string]>).map(([key, label]) => (
                  <label key={key} className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-[12.5px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]">
                    <input
                      type="checkbox"
                      checked={layers[key]}
                      onChange={() => setLayers((l) => ({ ...l, [key]: !l[key] }))}
                      className="size-3.5 accent-[var(--lt-coral)]"
                    />
                    <span>{label}</span>
                  </label>
                ))}
                <div className="mt-1.5 flex flex-wrap items-center gap-2 border-t border-[var(--lt-line)] px-2 pt-2 text-[10px] text-[var(--lt-muted)]">
                  <span className="inline-flex items-center gap-1"><i className="h-1.5 w-1.5 rounded-full bg-[#a99b88]" />未讲</span>
                  <span className="inline-flex items-center gap-1"><i className="h-1.5 w-1.5 rounded-full bg-[#4f8f4a]" />已讲</span>
                  <span className="inline-flex items-center gap-1"><i className="h-1.5 w-1.5 rounded-full bg-[#e15b38]" />错题</span>
                  <span className="inline-flex items-center gap-1"><i className="h-1.5 w-1.5 rounded-full bg-[#2f7a52]" />过关</span>
                </div>
              </div>
            ) : null}
          </div>
          <div className="flex items-center gap-0.5 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-0.5" data-no-pan>
            {([
              ["pen", "红笔", PenLine],
              ["highlight", "荧光笔", Highlighter],
              ["eraser", "橡皮", Eraser],
            ] as Array<[AnnotationTool, string, typeof PenLine]>).map(([key, label, Icon]) => (
              <button
                key={key}
                type="button"
                title={key === "eraser"
                  ? "橡皮：只擦画布上的红笔/荧光笔；照片里的原笔迹要用「清空重做」"
                  : label}
                aria-label={label}
                aria-pressed={tool === key}
                onClick={() => {
                  setBboxEdit(false);
                  setTool(tool === key ? null : key);
                }}
                className={`grid h-7 w-7 place-items-center rounded-[7px] transition-colors ${
                  tool === key
                    ? "bg-[rgba(225,91,56,0.14)] text-[var(--lt-coral)]"
                    : "text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]"
                }`}
              >
                <Icon size={14} />
              </button>
            ))}
            <span className="mx-0.5 h-4 w-px bg-[var(--lt-line)]" />
            <button
              type="button"
              title="撤销"
              aria-label="撤销"
              disabled={!(undoStacks[currentPage] || []).length}
              onClick={undoPage}
              className="grid h-7 w-7 place-items-center rounded-[7px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)] disabled:opacity-30"
            >
              <Undo2 size={14} />
            </button>
            <button
              type="button"
              title="重做"
              aria-label="重做"
              disabled={!(redoStacks[currentPage] || []).length}
              onClick={redoPage}
              className="grid h-7 w-7 place-items-center rounded-[7px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)] disabled:opacity-30"
            >
              <Redo2 size={14} />
            </button>
            <button
              type="button"
              title="清空本页手写"
              aria-label="清空本页手写"
              disabled={!(annotations[currentPage] || []).length}
              onClick={clearPage}
              className="grid h-7 w-7 place-items-center rounded-[7px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)] disabled:opacity-30"
            >
              <RotateCcw size={14} />
            </button>
            <button
              type="button"
              title="打印空白卷（清理稿，可直接给孩子重做）"
              aria-label="打印空白卷"
              onClick={() => {
                if (!archive?.id) return;
                router.push(`/tutor/canvas/print?sid=${encodeURIComponent(archive.id)}`);
              }}
              className="grid h-7 w-7 place-items-center rounded-[7px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]"
            >
              <Printer size={14} />
            </button>
            <button
              type="button"
              title="导出当前页 PNG"
              aria-label="导出当前页 PNG"
              onClick={() => void exportPage()}
              className="grid h-7 w-7 place-items-center rounded-[7px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]"
            >
              <Download size={14} />
            </button>
          </div>
          <button
            type="button"
            onClick={() => (redoMode ? setRedoMode(false) : void enterRedoMode())}
            disabled={redoBusy}
            className={`lt-btn lt-btn-sm ${redoMode ? "lt-btn-primary" : "lt-btn-soft"}`}
            title="清除手写/红笔，在空白卷上重做"
          >
            {redoBusy ? <Loader2 size={14} className="animate-spin" /> : <RotateCcw size={14} strokeWidth={1.8} />}
            {redoMode ? "结束重做" : "清空重做"}
          </button>
          {missingBoxCount > 0 ? (
            <button
              type="button"
              onClick={() => {
                setBboxEdit(true);
                setTool(null);
              }}
              className="lt-chip flex items-center gap-1"
              data-tone="neutral"
              title="有题目没被识别？点这里补上"
            >
              没识别到 {missingBoxCount}
            </button>
          ) : null}
          {overlapCount > 0 ? (
            <button
              type="button"
              onClick={() => {
                // 重叠时点画布容易打开错题；先把学生送到列表视图。
                if (archive?.id) {
                  router.push(`/tutor/paper?sid=${encodeURIComponent(archive.id)}`);
                } else {
                  setBboxEdit(true);
                  setTool(null);
                }
              }}
              className="lt-chip flex items-center gap-1"
              data-tone="amber"
              title="切到列表，一题一题看；要手动挪框可用旁边的「调整位置」"
            >
              题目框有重叠 · 切列表
            </button>
          ) : null}
          <button
            type="button"
            onClick={toggleAddMode}
            disabled={bboxSaving}
            aria-pressed={addMode}
            className={`lt-btn lt-btn-sm ${addMode ? "lt-btn-primary" : "lt-btn-soft"}`}
            title="用鼠标圈出漏掉的题目，补进来"
          >
            {addMode ? <X size={14} /> : <Plus size={14} strokeWidth={2} />}
            {addMode ? "取消补题" : "补题"}
          </button>
          <button
            type="button"
            onClick={toggleBboxEdit}
            aria-pressed={bboxEdit}
            disabled={bboxSaving}
            className={`lt-btn lt-btn-sm ${bboxEdit ? "lt-btn-primary" : "lt-btn-soft"}`}
            title="拖动边框挪位置，拖右下角改大小"
          >
            {bboxSaving ? <Loader2 size={14} className="animate-spin" /> : <Move size={14} strokeWidth={1.9} />}
            {bboxEdit ? "位置调好了" : "调整位置"}
          </button>
          <button
            type="button"
            onClick={() => void refineBoxes()}
            disabled={refining || bboxEdit}
            className="lt-btn lt-btn-soft lt-btn-sm"
            title="题目位置不对？重新对齐"
          >
            {refining ? <Loader2 size={14} className="animate-spin" /> : <ScanLine size={14} strokeWidth={1.9} />}
            对齐
          </button>
        </div>

        {/* 缩放控制 */}
        <div className="lt-canvas-bar absolute right-4 top-[76px] z-20 flex gap-0.5 rounded-xl !bg-[rgba(255,253,247,0.97)] p-0.5" data-no-pan>
          <button type="button" aria-label="缩小" onClick={() => zoomAt(1 / 1.22)} className="grid h-7 w-7 place-items-center rounded-[7px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]">
            <Minus size={14} />
          </button>
          <button type="button" aria-label="放大" onClick={() => zoomAt(1.22)} className="grid h-7 w-7 place-items-center rounded-[7px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]">
            <Plus size={14} />
          </button>
          <button
            type="button"
            aria-label="重置视图"
            onClick={() => {
              setZoom(0.9);
              setPan({ x: 0, y: 0 });
            }}
            className="grid h-7 w-7 place-items-center rounded-[7px] text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]"
          >
            <Maximize size={14} />
          </button>
        </div>

        {/* 题目导航：按页列出题号 + 题干，点击精准跳到题（知识点作为次级标签） */}
        {tocOpen ? (
          <div
            className="lt-toc absolute left-4 top-[76px] z-20 max-h-[calc(100%-170px)] w-[264px] overflow-y-auto rounded-2xl p-2.5 lt-scroll"
            data-no-pan
          >
            <div className="flex items-center justify-between px-1">
              <span className="text-[12.5px] font-semibold text-[var(--lt-ink)]">题目导航</span>
              <span className="lt-chip" data-tone="neutral">{problems.length} 题</span>
            </div>
            <div className="mb-2 mt-2 px-1">
              <div className="lt-progress !h-1.5" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((solvedCount / Math.max(1, problems.length)) * 100)} aria-label="解题进度">
                <i style={{ width: `${Math.round((solvedCount / Math.max(1, problems.length)) * 100)}%` }} />
              </div>
              <div className="mt-1 flex items-center justify-between text-[10px] text-[var(--lt-muted)]">
                <span>已讲 {solvedCount} / {problems.length}</span>
                <span>点击定位</span>
              </div>
            </div>
            {blocks.map((block, bi) => (
              <div key={block.n} className="mb-1">
                {pages.length > 1 ? (
                  <div className="px-1 py-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--lt-muted)]">
                    第 {block.n} 页
                  </div>
                ) : null}
                {missingNumbers(block.problems).length>0 && <p className="px-2 py-1 text-xs text-amber-700">请核对第 {missingNumbers(block.problems).join("、")} 题是否漏读</p>}
                {block.problems.map((p, pi) => {
                  const st = statusOf(p, Boolean(p.mistake_id) || savedLabels.includes(problemLabel(block, pi)));
                  const kp = kpText(p.kp_tags);
                  const snippet = navLabel(p.text);
                  return (
                    <button
                      key={`${block.n}-${pi}`}
                      type="button"
                      data-no-pan
                      onClick={() => focusProblem(bi, block.n, pi)}
                      className="group flex w-full items-center gap-2 rounded-xl px-1.5 py-1.5 text-left transition-colors hover:bg-[var(--lt-surface-2)]"
                    >
                      <span className="lt-serial !h-6 !min-w-6 !rounded-lg !text-[12px]">{questionBadge(block.problems,pi)}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[12px] font-medium text-[var(--lt-ink)]">
                          {snippet || (bboxStyle(p.bbox) ? "（无题干）" : "（没识别到）")}
                        </span>
                        <span className="mt-0.5 flex items-center gap-1.5 text-[10px] text-[var(--lt-muted)]">
                          <i className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: st.color }} title={st.label} />
                          <span style={{ color: st.color }}>{st.label}</span>
                          {kp ? <span className="min-w-0 truncate">· {kp}</span> : null}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        ) : null}

        {/* 连续卷面：所有页纵向连排 */}
        <div className="absolute inset-0 flex items-center justify-center overflow-hidden p-10">
          <div ref={wrapRef} style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})` }} className="origin-center">
            {blocks.map((block, bi) => (
              <div
                key={block.n}
                ref={(el) => {
                  pageRefs.current[block.n] = el;
                }}
                className="relative mb-10 w-[860px] rounded-xl bg-[var(--paper,#fffdf6)] shadow-[0_26px_60px_-32px_rgba(50,30,14,0.55)]"
              >
                {block.image ? (
                  <>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={redoImages[block.n] || block.image} alt={`第 ${block.n} 页`} className="block w-full select-none rounded" draggable={false} />
                    <CanvasAnnotationLayer
                      strokes={annotations[block.n] || []}
                      tool={tool}
                      scale={zoom}
                      onChange={(next) => applyAnnotations(block.n, next)}
                    />
                    {!redoMode ? block.problems
                      .map((p, pi) => ({ p, pi }))
                      // 小框后渲染、盖在大框上面：两栏卷/宽框重叠时优先命中更具体的题。
                      .sort((a, b) => bboxArea(b.p.bbox) - bboxArea(a.p.bbox))
                      .map(({ p, pi }) => {
                      const key = `${block.n}-${pi}`;
                      const style = bboxStyle(bboxDrafts[key] ?? p.bbox);
                      if (!style) return null;
                      const saved = Boolean(p.mistake_id) || savedLabels.includes(problemLabel(block, pi));
                      const wrong = p.teacher_verdict === "incorrect";
                      const h = hints[key];
                      const kpLabel = kpText(p.kp_tags);
                      const m = mistakeFor(p);
                      const st = statusOf(p, saved);
                      const cause = m?.error_tags?.[0] || "";
                      const prob = typeof m?.mastery_probability === "number" ? m.mastery_probability : null;
                      // 红笔角标不借用知识点文字：与知识点图层同开时会出现两个同名角标
                      const annotationLabel = h?.title || (hintLoading[key] ? "批注中…" : wrong ? "老师判错 · 点这里看批注" : "点这里看批注");
                      const redLabel = layers.red && kpLabel && annotationLabel === kpLabel ? "✎" : annotationLabel;
                      const masteryStyle =
                        layers.mastery && prob !== null
                          ? { borderColor: `rgba(47,122,82,${0.25 + 0.65 * prob})` }
                          : undefined;
                      return (
                        <div
                          key={p.id || key}
                          className={`absolute ${flashBbox === key ? "z-[6] rounded ring-2 ring-[var(--lt-coral)] ring-offset-2 ring-offset-transparent" : ""}`}
                          style={style}
                        >
                          <button
                            type="button"
                            data-no-pan
                            data-prob={`${block.n}-${pi}`}
                            onClick={(e) => {
                              if (bboxEdit) return;
                              openCard(bi, pi, e.clientX, e.clientY);
                            }}
                            onPointerDown={bboxEdit ? (e) => beginBboxDrag(e, block.n, pi, "move", p) : undefined}
                            onPointerMove={bboxEdit ? moveBboxDrag : undefined}
                            onPointerUp={bboxEdit ? endBboxDrag : undefined}
                            aria-label={bboxEdit ? `第 ${block.n} 页${questionLabel(block.problems,pi)}，拖动调整位置` : `第 ${block.n} 页${questionLabel(block.problems,pi)}`}
                            style={{ ...(masteryStyle ?? {}), cursor: bboxEdit ? "move" : undefined, touchAction: bboxEdit ? "none" : undefined }}
                            className={`h-full w-full rounded border-2 transition-colors ${
                              bboxEdit
                                ? "border-[var(--lt-coral)] bg-[rgba(225,91,56,0.10)]"
                                : layers.red && wrong
                                  ? "border-[#b23a2c]/80 bg-[#b23a2c]/10"
                                  : saved
                                    ? "border-[var(--primary)]/60 bg-[var(--primary)]/10"
                                    : "border-[rgba(36,31,26,0.16)] hover:border-[var(--primary)]/70 hover:bg-[var(--primary)]/8"
                            }`}
                          />
                          {bboxEdit
                            ? BBOX_HANDLES.map((handle) => (
                                <span
                                  key={handle}
                                  role="button"
                                  tabIndex={0}
                                  aria-label={BBOX_HANDLE_LABEL[handle]}
                                  title={BBOX_HANDLE_LABEL[handle]}
                                  data-no-pan
                                  onPointerDown={(e) => beginBboxDrag(e, block.n, pi, "resize", p, handle)}
                                  onPointerMove={moveBboxDrag}
                                  onPointerUp={endBboxDrag}
                                  onPointerCancel={endBboxDrag}
                                  className={`absolute z-10 h-3.5 w-3.5 rounded-full border-2 border-white bg-[var(--lt-coral)] shadow ${BBOX_HANDLE_CLASS[handle]}`}
                                  style={{ touchAction: "none" }}
                                />
                              ))
                            : null}
                          <span
                            className="pointer-events-none absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full border border-white/80 shadow"
                            style={{ background: st.color }}
                            title={`${st.label} · ${questionLabel(block.problems,pi)}`}
                          />
                          <span className={`absolute -top-5 left-0 flex max-w-[260px] flex-wrap items-center gap-1 ${bboxEdit ? "pointer-events-none" : ""}`}>
                            {layers.kp && kpLabel ? (
                              <span
                                className="whitespace-nowrap rounded-full bg-white/95 px-2 py-0.5 text-[10.5px] shadow"
                                style={{ color: kpColor(kpLabel) }}
                              >
                                {kpLabel}
                              </span>
                            ) : null}
                            {layers.cause && cause ? (
                              <span className="whitespace-nowrap rounded-full bg-white/95 px-2 py-0.5 text-[10.5px] shadow" style={{ color: causeColor(cause) }}>
                                {errorTagLabels([cause], t, "·")}
                              </span>
                            ) : null}
                            {layers.mastery && prob !== null ? (
                              <span className="whitespace-nowrap rounded-full bg-white/95 px-2 py-0.5 text-[10.5px] text-[#2f7a52] shadow">
                                掌握 {Math.round(prob * 100)}%
                              </span>
                            ) : null}
                            {layers.red ? (
                              <button
                                type="button"
                                data-no-pan
                                aria-label={`${redLabel}，查看批注`}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  const r = e.currentTarget.getBoundingClientRect();
                                  const stageRect = stageRef.current?.getBoundingClientRect();
                                  setHintCard({
                                    key,
                                    x: r.left - (stageRect?.left ?? 0),
                                    y: r.bottom - (stageRect?.top ?? 0) + 6,
                                  });
                                  if (!h && !hintLoading[key]) {
                                    void fetchHint(key, p, pages.find((pg) => pg.n === block.n)?.subject).then(() => {
                                      setHints((mm) => {
                                        if (!mm[key]) void annotate(key, p, pages.find((pg) => pg.n === block.n)?.subject);
                                        return mm;
                                      });
                                    });
                                  }
                                }}
                                className="whitespace-nowrap rounded-full bg-[#b23a2c] px-2 py-0.5 text-[10.5px] text-white shadow hover:brightness-110"
                              >
                                {redLabel}
                              </button>
                            ) : null}
                          </span>
                          {layers.red && p.teacher_comment ? (
                            <span className="pointer-events-none absolute left-0 top-full mt-1 max-w-[220px] rounded bg-white/95 px-1.5 py-0.5 text-[10.5px] leading-snug text-[#b23a2c] shadow">
                              ✎ {p.teacher_comment}
                            </span>
                          ) : null}
                        </div>
                      );
                    }) : null}
                    {!redoMode && block.problems.some((p) => !bboxStyle(p.bbox)) ? (
                      <div className="flex flex-wrap gap-2 border-t border-[var(--border)]/60 px-4 py-3" data-no-pan>
                        {block.problems.map((p, pi) =>
                          bboxStyle(p.bbox) ? null : (
                            <button
                              key={`nobox-${block.n}-${pi}`}
                              type="button"
                              data-no-pan
                              onClick={() => {
                                if (bboxEdit) void createBboxForProblem(block.n, pi, p);
                                else openCard(bi, pi);
                              }}
                              className="lt-chip max-w-[220px] truncate transition-colors hover:!bg-[rgba(225,91,56,0.12)] hover:!text-[var(--lt-coral)]"
                            >
                              {bboxEdit ? `补上 · ${questionLabel(block.problems,pi)}` : `没识别到 · ${questionLabel(block.problems,pi)}`}
                            </button>
                          )
                        )}
                      </div>
                    ) : null}
                    {addMode ? (
                      <div
                        data-no-pan
                        role="application"
                        aria-label="手动补题目"
                        className="absolute inset-0 z-20 cursor-crosshair touch-none select-none bg-[rgba(225,91,56,0.035)]"
                        onPointerDown={(e) => beginAddBox(e, block.n)}
                        onPointerMove={moveAddBox}
                        onPointerUp={endAddBox}
                        onPointerCancel={cancelAddBox}
                      >
                        <span className="pointer-events-none absolute left-1/2 top-2 -translate-x-1/2 rounded-full bg-stone-900/80 px-2.5 py-1 text-[10.5px] font-medium text-white shadow">
                          在题目上拖一个框
                        </span>
                        {addPreview?.pageN === block.n ? (
                          <span
                            className="pointer-events-none absolute rounded border-2 border-[var(--lt-coral)] bg-[rgba(225,91,56,0.10)]"
                            style={bboxStyle(addPreview.bbox) ?? undefined}
                          />
                        ) : null}
                      </div>
                    ) : null}
                  </>
                ) : (
                  <div className="space-y-2 p-3">
                    {block.problems.map((p, pi) => (
                      <button
                        key={p.id || pi}
                        type="button"
                        data-no-pan
                        onClick={() => openCard(bi, pi)}
                        className="w-full rounded-xl border border-[var(--border)] bg-[var(--card)] p-3 text-left text-[13px] hover:border-[var(--primary)]"
                      >
                        <RichInlineMarkdown content={p.text} />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
            <div className="h-28" aria-hidden="true" />
          </div>
        </div>

        <div className="pointer-events-none absolute bottom-20 left-1/2 -translate-x-1/2 text-[11px] text-[var(--lt-muted)]">
          拖动平移 · 滚轮缩放 · 点题目拎出来
        </div>

        {/* 错题托盘（拖拽落点） */}
        <div
          ref={trayRef}
          data-no-pan
          className={`lt-card absolute bottom-4 left-1/2 z-20 flex max-w-[calc(100%-140px)] -translate-x-1/2 items-center gap-2.5 !rounded-full px-4 py-2 text-[12px] backdrop-blur transition-all ${
            overTray ? "!border-[var(--lt-coral)] ring-4 ring-[rgba(225,91,56,0.12)]" : ""
          }`}
        >
          <BookX size={15} className="text-[var(--lt-coral)]" />
          <span className="font-medium text-[var(--lt-ink)]">错题本</span>
          <span className="lt-chip" data-tone="coral">{mistakeCount}</span>
          {savedLabels.length > 0 ? (
            <span className="flex gap-1">
              {savedLabels.slice(-3).map((label) => (
                <span key={label} className="lt-chip" data-tone="neutral">{label}</span>
              ))}
            </span>
          ) : null}
          <span className="ml-auto hidden text-[11px] text-[var(--lt-muted)] sm:inline">拖到这里，或点「收进错题本」</span>
        </div>

        <Link
          href="/tutor/papers"
          className="lt-link absolute bottom-4 left-4 z-20 inline-flex h-8 items-center gap-1.5"
        >
          <ArrowLeft size={13} />
          试卷库
        </Link>
      </div>

      {/* 题目卡片 */}
      {cardProblem && card ? (
        <div
          ref={cardRef}
          data-no-pan
          className={`lt-question-card absolute z-30 flex w-[min(460px,calc(100vw-24px))] flex-col overflow-hidden rounded-[20px] ${
            overTray ? "!border-[var(--lt-coral)]" : ""
          }`}
          style={{ left: cardLeft, top: cardTop, maxHeight: cardMaxHeight }}
          role="dialog"
          aria-label="题目操作卡"
        >
          <div
            className="flex flex-none cursor-grab select-none items-center gap-2.5 border-b border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-4 py-3"
            onPointerDown={onCardDragStart}
            onPointerMove={onCardDragMove}
            onPointerUp={onCardDragEnd}
            onPointerCancel={onCardDragCancel}
          >
            <span className="grid h-8 w-8 flex-none place-items-center rounded-xl bg-[rgba(225,91,56,0.10)] text-[var(--lt-coral)]">
              <GripVertical size={14} className="text-current" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex min-w-0 items-center gap-1.5">
                <span className="shrink-0 text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">
                  题目
                </span>
                {cardKp ? (
                  <span className="lt-chip max-w-[170px] truncate" data-tone="neutral">
                    {cardKp}
                  </span>
                ) : null}
                {cardMeta ? (
                  <span className="lt-chip shrink-0" data-tone="neutral">{cardMeta}</span>
                ) : null}
              </div>
              <div className="mt-0.5 truncate text-[14px] font-semibold text-[var(--lt-ink)]">
                {cardBlock ? problemLabel(cardBlock, card.index) : "题目"}
              </div>
            </div>
            <button
              type="button"
              aria-label="关闭"
              onClick={() => setCard(null)}
              className="grid h-8 w-8 flex-none place-items-center rounded-lg text-[var(--lt-muted)] transition-colors hover:bg-white hover:text-[var(--lt-ink)]"
            >
              <X size={15} />
            </button>
          </div>

          <div className="lt-scroll min-h-0 flex-1 overflow-y-auto p-4">
            <div className="rounded-2xl border border-[var(--lt-line-2)] bg-[var(--lt-surface-2)] p-3.5">
              {editingCardText !== null ? (
                <>
                  <FormulaField label="核对题干" autoFocus value={editingCardText} disabled={savingCardText} onChange={setEditingCardText}/>
                  <OptionFields options={editingOptions} onChange={setEditingOptions}/>
                  <TutorInputAssist
                    className="mt-1.5"
                    compact
                    disabled={savingCardText}
                    onText={(text) => setEditingCardText((prev) => `${prev || ""}${prev ? "\n" : ""}${text}`)}
                  />
                </>
              ) : (
                <div className="text-[14px] leading-[1.9] text-[var(--lt-ink)]">
                  <RichInlineMarkdown content={plainInlineVariables(cardProblem.text)} />
                </div>
              )}
              {editingCardText === null && Object.keys(cardProblem.options ?? {}).length > 0 && !cardHasInlineOptions ? (
                <div className="mt-2.5 grid grid-cols-2 gap-x-3 gap-y-1 border-t border-[var(--lt-line-2)] pt-2.5 text-[12.5px] text-[var(--lt-ink-2)]">
                  {Object.entries(cardProblem.options ?? {}).map(([k, v]) => (
                    <span key={k} className="min-w-0"><RichInlineMarkdown content={`${k}. ${v}`} /></span>
                  ))}
                </div>
              ) : null}
            </div>

            {cardProblem ? (
              <ProblemCrop
                expanded={editingCardText !== null || /[+−^√]|log|frac|指数|对数/.test(cardProblem.text)}
                exact={(cardBlock?.problems.length ?? 0)>1}
                image={cardBlock?.image}
                bbox={cardProblem.bbox}
                figureBBox={cardProblem.figure_bbox}
                text={cardProblem.text}
              />
            ) : null}

            {editingCardText===null && <QuestionScope pages={blocks} b={card.block} i={card.index} value={scope} change={setScope}/>}
            {editingCardText === null && (cardProblem.answer_text || "").trim() ? (
              <details className="mt-2 rounded-xl border border-[var(--lt-line-2)] bg-[var(--lt-surface)] px-3 py-2">
                <summary className="cursor-pointer text-[11.5px] font-medium text-[var(--lt-muted)]">
                  你的作答（手写识别）· {(cardProblem.answer_text || "").trim().length} 字
                </summary>
                <p className="mt-1.5 whitespace-pre-wrap text-[12.5px] leading-relaxed text-[var(--lt-ink-2)]">
                  {cardProblem.answer_text}
                </p>
              </details>
            ) : null}

            {editingCardText !== null ? (
              <div className="mt-2 flex items-center justify-end gap-2">
                <button
                  type="button"
                  disabled={savingCardText}
                  onClick={() => setEditingCardText(null)}
                  className="lt-btn lt-btn-ghost lt-btn-sm"
                >
                  取消
                </button>
                <button
                  type="button"
                  disabled={savingCardText || !editingCardText.trim()}
                  onClick={() => void saveCardText()}
                  className="lt-btn lt-btn-primary lt-btn-sm disabled:opacity-45"
                >
                  {savingCardText ? "保存中…" : "保存题干和选项"}
                </button>
              </div>
            ) : (
              <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10.5px]">
                <button
                  type="button"
                  disabled={rereadingCard}
                  onClick={() => void rereadCardProblem()}
                  className="inline-flex items-center gap-1 rounded-full border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2 py-1 text-[var(--lt-ink-2)] transition-colors hover:border-[rgba(225,91,56,0.35)] hover:text-[var(--lt-coral)] disabled:opacity-50"
                >
                  {rereadingCard ? <Loader2 size={11} className="animate-spin" /> : <ScanLine size={11} />}
                  {rereadingCard ? "识别中…" : "重新识别"}
                </button>
                <button
                  type="button"
                  disabled={rereadingCard}
                  onClick={() => { setEditingOptions(cardProblem.options ?? {});setEditingCardText(cardProblem.text); }}
                  className="inline-flex items-center gap-1 rounded-full border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2 py-1 text-[var(--lt-ink-2)] transition-colors hover:border-[rgba(225,91,56,0.35)] hover:text-[var(--lt-coral)] disabled:opacity-50"
                >
                  <PenLine size={11} />
                  核对题干和选项
                </button>
                <span className="text-[var(--lt-muted)]">请对照原图核对符号、指数和分母</span>
              </div>
            )}

            <SolveModePicker
              modes={INSTANT_SOLVE_MODES}
              disabled={Boolean(explainingKey) || editingCardText !== null || rereadingCard}
              onSelect={(mode) => void explain(card.block, card.index, mode)}
            />

            {featureFlags.problemVideoLessonUi && cardLessonTurn ? (
              <Link
                href={`/tutor/courseware/player?turn=${encodeURIComponent(cardLessonTurn)}`}
                className="mt-2 inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-[rgba(47,138,119,0.35)] bg-[rgba(47,138,119,0.08)] px-3 py-2 text-[12px] font-medium text-[var(--lt-teal)] transition-colors hover:border-[var(--lt-teal)]/60 hover:bg-[rgba(47,138,119,0.12)]"
              >
                <Clapperboard size={13} strokeWidth={2} /> 这道题已有视频讲解，直接看
              </Link>
            ) : null}

            <div className="mt-2 border-t border-dashed border-[var(--lt-line)] pt-2">
              <button
                type="button"
                onClick={() => explainTeachBack(card.block, card.index)}
                className="flex w-full items-center gap-2 rounded-xl px-1 py-1.5 text-left text-[11px] text-[var(--lt-muted)] transition-colors hover:text-[var(--lt-rose)]"
              >
                <MessageSquareText size={12} strokeWidth={2} className="text-[var(--lt-rose)]" />
                <span className="font-medium text-[var(--lt-ink)]">你来讲</span>
                <span>学完后让 AI 反过来问你，检验有没有真懂</span>
              </button>
            </div>

            <button
              type="button"
              onClick={() => void collect(card.block, card.index)}
              className="mt-2 flex w-full items-center gap-2.5 rounded-xl border border-dashed border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2.5 text-left transition-colors hover:border-[rgba(225,91,56,0.35)] hover:bg-[rgba(225,91,56,0.05)]"
            >
              <span className="grid h-8 w-8 flex-none place-items-center rounded-lg bg-[rgba(225,91,56,0.08)] text-[var(--lt-coral)]">
                <BookX size={14} strokeWidth={1.9} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[12px] font-medium text-[var(--lt-ink)]">收进错题本</span>
                <span className="block text-[10px] text-[var(--lt-muted)]">待家长确认，不直接判错</span>
              </span>
              <Move size={13} className="flex-none text-[var(--lt-muted)]" />
              <span className="flex-none text-[10px] text-[var(--lt-muted)]">也可拖到托盘</span>
            </button>
          </div>
        </div>
      ) : null}

      {/* 生成式批注弹卡 */}
      {hintCard ? (() => {
        const h = hints[hintCard.key] as HintInfo | undefined;
        const sw = stageRef.current?.clientWidth ?? 900;
        const sh = stageRef.current?.clientHeight ?? 640;
        const left = Math.max(12, Math.min(sw - 300, hintCard.x - 140));
        const top = Math.max(56, Math.min(sh - 240, hintCard.y));
        return (
          <>
            <button type="button" aria-label="关闭批注" onClick={() => setHintCard(null)} className="absolute inset-0 z-30 cursor-default bg-transparent" />
            <div
              className="lt-question-card absolute z-40 w-[min(292px,calc(100vw-24px))] rounded-2xl !border-[rgba(178,58,44,0.4)] p-3.5"
              style={{ left, top }}
              role="dialog"
              aria-label="方法提示"
            >
              <div className="flex items-start gap-2">
                <span className="min-w-0 flex-1 text-[13px] font-semibold text-[#b23a2c]">{h?.title || "方法提示"}</span>
                <button type="button" aria-label="关闭" onClick={() => setHintCard(null)} className="grid h-6 w-6 place-items-center rounded-md text-[var(--lt-muted)] hover:bg-white">
                  <X size={13} />
                </button>
              </div>
              {!h ? (
                <p className="mt-2 flex items-center gap-1.5 text-[12px] text-[var(--lt-muted)]">
                  <Loader2 size={12} className="animate-spin" />
                  {hintLoading[hintCard.key] ? "老师正在批注…" : "正在读取批注…"}
                </p>
              ) : null}
              {h?.oneLiner ? <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-ink)]">{h.oneLiner}</p> : null}
              {h && h.traps.length > 0 ? (
                <div className="mt-2 rounded-xl bg-[var(--lt-surface-2)] p-2.5">
                  <div className="text-[11px] font-semibold text-[var(--lt-muted)]">常见陷阱</div>
                  <ul className="mt-1 space-y-0.5 text-[11.5px] leading-relaxed text-[var(--lt-ink-2)]">
                    {h.traps.slice(0, 3).map((tr, k) => (
                      <li key={k}>· {tr}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {h && h.coverage.length > 0 ? (
                <p className="mt-1.5 text-[11px] leading-relaxed text-[var(--lt-muted)]">自查：{h.coverage.slice(0, 2).join("；")}</p>
              ) : null}
            </div>
          </>
        );
      })() : null}

      {addDraft && typeof document !== "undefined"
        ? createPortal(
          <div
            className="lt-app lt-dialog-backdrop fixed inset-0 z-[80] flex items-end justify-center p-3 sm:items-center sm:p-6"
            onClick={() => {
              if (!addDraft.saving) setAddDraft(null);
            }}
          >
            <div
              role="dialog"
              aria-modal="true"
              aria-labelledby="add-problem-title"
              className="lt-card w-full max-w-[560px] p-5"
              onClick={(event) => event.stopPropagation()}
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="lt-eyebrow">手动补题</p>
                  <h2 id="add-problem-title" className="mt-1 text-[17px] font-semibold">
                    第 {addDraft.pageN} 页 · 补一道题
                  </h2>
                  <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
                    框选区域已记录。识别不准可以直接改题干，保存后会加入当前页题目列表。
                  </p>
                </div>
                <button
                  type="button"
                  aria-label="关闭"
                  onClick={() => setAddDraft(null)}
                  disabled={addDraft.saving}
                  className="grid h-7 w-7 flex-none place-items-center rounded-full text-[var(--lt-muted)] hover:bg-[rgba(122,100,70,0.08)] disabled:opacity-40"
                >
                  <X size={15} />
                </button>
              </div>

              {addDraft.loading ? (
                <p className="mt-4 flex items-center gap-2 rounded-xl bg-[var(--lt-surface-2)] px-3 py-2.5 text-[12px] text-[var(--lt-muted)]">
                  <Loader2 size={14} className="animate-spin" />
                  正在识别框内题目…
                </p>
              ) : null}

              <label className="mt-4 block text-[11.5px] font-medium text-[var(--lt-muted)]">
                题干
              </label>
              <textarea data-voice="off"
                autoFocus
                rows={6}
                value={addDraft.text}
                disabled={addDraft.loading || addDraft.saving}
                onChange={(event) => setAddDraft((prev) => prev ? { ...prev, text: event.target.value, error: "" } : prev)}
                placeholder={addDraft.loading ? "识别中…" : "没认出来？把题目打在这里，记得写上已知条件。"}
                className="mt-1.5 w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2.5 text-[13.5px] leading-relaxed outline-none focus:border-[var(--lt-coral)] disabled:opacity-60"
              />
              <TutorInputAssist
                className="mt-1.5"
                compact
                disabled={addDraft.loading || addDraft.saving}
                onText={(text) => setAddDraft((prev) => prev ? { ...prev, text: `${prev.text}${prev.text ? "\n" : ""}${text}`, error: "" } : prev)}
              />
              <div className="mt-1 flex items-center justify-between text-[10.5px] text-[var(--lt-muted)]">
                <span>保存后可在题目列表里继续讲解、收题</span>
                <span>{addDraft.text.length} 字</span>
              </div>

              {addDraft.error ? (
                <p className="mt-2 rounded-lg border border-[rgba(197,58,44,0.24)] bg-[rgba(197,58,44,0.07)] px-3 py-2 text-[11.5px] leading-relaxed text-[#b23a2c]">
                  {addDraft.error}
                </p>
              ) : null}

              <div className="mt-4 flex flex-wrap items-center gap-2">
                {!addDraft.loading ? (
                  <button
                    type="button"
                    disabled={addDraft.saving}
                    onClick={() => void openAddDraft(addDraft.pageN, addDraft.bbox)}
                    className="lt-btn lt-btn-soft lt-btn-sm"
                  >
                    <ScanLine size={12} />
                    重新识别
                  </button>
                ) : null}
                <button
                  type="button"
                  onClick={() => setAddDraft(null)}
                  disabled={addDraft.saving}
                  className="lt-btn lt-btn-ghost lt-btn-sm sm:ml-auto"
                >
                  取消
                </button>
                <button
                  type="button"
                  onClick={() => void saveNewProblem()}
                  disabled={addDraft.loading || addDraft.saving || !addDraft.text.trim()}
                  className="lt-btn lt-btn-primary lt-btn-sm disabled:opacity-45"
                >
                  {addDraft.saving ? "保存中…" : "保存补题"}
                </button>
              </div>
            </div>
          </div>,
          document.body,
        )
        : null}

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
      {toast ? (
        <div className="pointer-events-none absolute left-1/2 top-3 z-40 -translate-x-1/2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[12.5px] shadow-xl">
          {toast}
        </div>
      ) : null}
    </div>
  );
}

export default function TutorCanvasPage() {
  return (
    <Suspense fallback={<div className="flex h-full items-center justify-center"><Loader2 size={16} className="animate-spin" /></div>}>
      <CanvasView />
    </Suspense>
  );
}
