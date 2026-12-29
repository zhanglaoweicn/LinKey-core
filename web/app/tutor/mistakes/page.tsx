"use client";
/**
 * LinkTutor · 错题本（2026-11-18 视觉改版）。
 * 左侧状态色轨 + 错因色块 + 掌握度圆环：一眼看出「这道题现在什么状态」。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BookX, Camera, Clapperboard, Download, Dumbbell, FileText, FlaskConical, History, Lightbulb, Loader2, Mic, Plus, Search, Tag, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import AnswerCameraDialog from "@/components/camera/AnswerCameraDialog";
import MistakeAdjudication from "@/components/homework/MistakeAdjudication";
import MistakeCoachDialog from "@/components/homework/MistakeCoachDialog";
import PhysicsAnimationDialog from "@/components/homework/PhysicsAnimationDialog";
import SolutionRecallDialog from "@/components/homework/SolutionRecallDialog";
import SolveModePicker from "@/components/solve/SolveModePicker";
import VoiceRecordOverlay from "@/components/chat/home/VoiceRecordOverlay";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import {
  createMistake,
  errorTagLabel,
  errorTagLabels,
  generateMistakeVariants,
  gradeVariant,
  listMistakes,
  lookupSolutionCard,
  mistakeSnapshotUrl,
  transcribeAnswer,
  transcribeQuestion,
  targetedRecordMistake,
  updateMistakeTags,
  type MistakeEntry,
  type MistakeVariant,
} from "@/lib/homework-api";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { REVIEW_SOLVE_MODES, startSolveInChat, type SolveModeId } from "@/lib/solve-modes";
import { createTask, markTaskSeen, updateTask } from "@/lib/task-table";
import { findLessonForQuestion, type LessonLike } from "@/lib/lesson-match";
import { subjectTone, TUTOR_SUBJECTS } from "@/lib/tutor-subject";
import { fmtDate } from "@/lib/tutor-format";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import {
  fetchExperiments,
  matchExperimentForText,
  type ExperimentMeta,
} from "@/lib/experiments-api";

type Filter = "all" | "pending" | "review" | "done";

const MANUAL_SUBJECTS = TUTOR_SUBJECTS;

/** 手动加错题时，默认学科是数学；题干里出现明显别的学科词就自动改过去，
 *  省得学生自己在下拉里找。只在还是默认“数学”时猜，手动选过的不覆盖。 */
function guessSubject(text: string): string {
  const raw = String(text || "").toLowerCase();
  if (/化学|溶液|元素|氧化|还原|反应|分子|原子|电极|酸碱|h₂o|co₂|nacl|mol|ph/.test(raw)) return "chemistry";
  if (/物理|速度|加速度|电路|电压|电阻|压强|浮力|透镜|机械能|摩擦力/.test(raw)) return "physics";
  if (/生物|细胞|遗传|基因|生态|植物|动物|蛋白|光合|呼吸作用/.test(raw)) return "biology";
  if (/地理|地图|气候|地形|河流|人口|城市|农业|经纬|等高线/.test(raw)) return "geography";
  if (/古诗|文言|阅读|作文|修辞|语文/.test(raw)) return "chinese";
  if (/英语|english|grammar|vocabulary/.test(raw)) return "english";
  return "";
}

/** “A. 氧气 / B、二氧化碳 …”每行一个选项；识别不了的行忽略。 */
function parseOptionLines(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  const fullWidth: Record<string, string> = { "Ａ": "A", "Ｂ": "B", "Ｃ": "C", "Ｄ": "D" };
  for (const line of String(text || "").split(/\r?\n/)) {
    const match = line.trim().match(/^([A-DＡ-Ｄ])\s*[.．、:：]?\s*(.+)$/);
    if (!match) continue;
    const letter = fullWidth[match[1]] || match[1].toUpperCase();
    const value = match[2].trim();
    if (value) out[letter] = value.slice(0, 120);
  }
  return out;
}

/** 手动加错题可选的错因（顺序即展示顺序）；文案统一走 ERROR_TAG_KEYS → t()，
 *  不再在常量里存中文，否则组件外拿不到 t。 */
const MANUAL_TAGS = [
  "concept_confusion",
  "misread",
  "reasoning_break",
  "modeling_failure",
  "calculation",
  "expression_gap",
  "memory_decay",
  "transfer_difficulty",
  "attention_start",
  "pretend_understand",
  "hint_dependency",
  "prerequisite_gap",
];

function tagTone(tag: string): string {
  if (tag === "calculation") return "indigo";
  if (tag === "misread") return "amber";
  if (tag === "modeling_failure") return "rose";
  if (tag === "reasoning_break") return "teal";
  if (tag === "expression_gap") return "sky";
  if (tag === "memory_decay") return "lime";
  if (tag === "transfer_difficulty") return "indigo";
  if (tag === "hint_dependency") return "amber";
  if (tag === "prerequisite_gap") return "rose";
  return "coral";
}

/** `sid:read_3` / `sid:3` → 3；没有页信息返回空串。 */
function sourcePageOf(sourcePageId?: string): string {
  const part = String(sourcePageId || "").split(":")[1] || "";
  return part.match(/(\d+)\s*$/)?.[1] || "";
}

export default function TutorMistakesPage() {
  const { t } = useTranslation();
  const router = useRouter();
  const featureFlags = useFeatureFlags();
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [items, setItems] = useState<MistakeEntry[]>([]);
  // 已有视频课件：错题卡上直接给"看讲解"入口（2026-11-26）
  const [lessons, setLessons] = useState<LessonLike[]>([]);
  // 离线实验目录：错题卡可直达对应实验，先看现象再回去做题（2026-12-23）
  const [experiments, setExperiments] = useState<ExperimentMeta[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [expandedId, setExpandedId] = useState("");
  const [moreId, setMoreId] = useState("");
  const [query, setQuery] = useState("");
  const [activeTag, setActiveTag] = useState("");
  const [tagDrafts, setTagDrafts] = useState<Record<string, string>>({});
  const [variantMistake, setVariantMistake] = useState<MistakeEntry | null>(null);
  // 讲题准备中（查同题 + 拉快照可达数秒）：期间禁用讲题按钮防连点。
  const [explainingId, setExplainingId] = useState("");
  const [variantList, setVariantList] = useState<MistakeVariant[]>([]);
  const [variantBusy, setVariantBusy] = useState(false);
  const [variantIndex, setVariantIndex] = useState(0);
  const [variantAnswer, setVariantAnswer] = useState("");
  const [variantResult, setVariantResult] = useState<{
    correct: boolean | null;
    explanation?: string;
    correct_answer?: string;
  } | null>(null);
  const [variantCorrect, setVariantCorrect] = useState(0);
  const [variantError, setVariantError] = useState("");
  const [targetedKey, setTargetedKey] = useState("");
  const [targetedBusy, setTargetedBusy] = useState(false);
  const [targetedError, setTargetedError] = useState("");
  // 拍照写答案：不会打字/不会输公式的学生，草稿纸拍一张转成文本（2026-12-01）
  const [answerCameraOpen, setAnswerCameraOpen] = useState(false);
  // 上次讲解：同一道题讲过后可回看，不必重新花 token 解一遍（2026-12-01）
  const [recallMistake, setRecallMistake] = useState<MistakeEntry | null>(null);
  // 错题进阶闭环：思维追问 / 物理过程动画（2026-12-21）
  const [coachMistake, setCoachMistake] = useState<MistakeEntry | null>(null);
  const [physicsMistake, setPhysicsMistake] = useState<MistakeEntry | null>(null);
  const variantOpenRef = useRef(false);

  useEffect(() => {
    variantOpenRef.current = Boolean(variantMistake);
    if (!variantMistake) setAnswerCameraOpen(false);
  }, [variantMistake]);
  const practiceOpened = useRef(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [manualBusy, setManualBusy] = useState(false);
  const [manualError, setManualError] = useState("");
  const [manualForm, setManualForm] = useState({
    question_text: "",
    options_text: "",
    wrong_answer: "",
    correct_answer: "",
    subject: "math",
    error_tags: [] as string[],
    note: "",
  });
  const manualOptions = useMemo(
    () => parseOptionLines(manualForm.options_text),
    [manualForm.options_text],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const list = await listMistakes();
      // 按“最近动过”排序：复习过/家长确认过的题应该浮上来，而不是永远
      // 按入库时间沉在下面（列表显示的是 updated_at）。
      list.sort((a, b) => (b.updated_at || b.created_at) - (a.updated_at || a.created_at));
      setItems(list);
    } catch {
      // 旧实现把失败吞成空列表：后端没起来时会显示“这里还没有错题”。
      setLoadError(t("Could not load the mistake notebook. Try again in a moment; if it keeps failing, restart LinKey."));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    if (!featureFlags.tutorExperiments) return;
    let alive = true;
    fetchExperiments()
      .then((data) => {
        if (alive) setExperiments(data.figures ?? []);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [featureFlags.tutorExperiments]);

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

  // 从课件「回到这道题的错题卡」（?focus=<id>）：展开并滚到它
  useEffect(() => {
    if (typeof window === "undefined" || !items.length) return;
    const focus = new URLSearchParams(window.location.search).get("focus") || "";
    if (!focus) return;
    setExpandedId(focus);
    const el = document.getElementById(`mistake-${focus}`);
    el?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [items.length]);

  useEffect(() => {
    void load();
  }, [load, reloadKey]);

  const submitManual = useCallback(async () => {
    const text = manualForm.question_text.trim();
    if (!text) {
      setManualError(t("The question cannot be empty"));
      return;
    }
    setManualBusy(true);
    setManualError("");
    try {
      await createMistake(
        {
          question_text: text,
          wrong_answer: manualForm.wrong_answer.trim(),
          correct_answer: manualForm.correct_answer.trim(),
          options: parseOptionLines(manualForm.options_text),
          subject: manualForm.subject,
          error_tags: manualForm.error_tags,
          note: manualForm.note.trim(),
        },
        getActiveChildId(),
      );
      setManualOpen(false);
      setManualForm({
        question_text: "",
        options_text: "",
        wrong_answer: "",
        correct_answer: "",
        subject: "math",
        error_tags: [],
        note: "",
      });
      setReloadKey((key) => key + 1);
      window.dispatchEvent(new Event("linkey-mistakes-changed"));
    } catch (error) {
      setManualError(error instanceof Error ? error.message : t("Could not add the mistake manually"));
    } finally {
      setManualBusy(false);
    }
  }, [manualForm, t]);

  const counts = useMemo(
    () => ({
      all: items.length,
      pending: items.filter((m) => m.needs_review).length,
      // 只把 active 算“复习中”：archived 不是复习队列的一部分。
      review: items.filter((m) => m.status === "active" && !m.needs_review).length,
      done: items.filter((m) => m.status === "resolved").length,
    }),
    [items],
  );

  const allTags = useMemo(() => {
    const seen = new Set<string>();
    for (const m of items) {
      for (const tag of [
        ...(m.user_tags ?? []),
        ...(m.knowledge_points ?? []),
        ...(m.structure_title ? [m.structure_title] : []),
      ]) {
        const value = String(tag || "").trim();
        // 旧数据的 kg id 不适合直接给孩子看；错因标签在卡片上已中文化。
        if (value && !["kg_", "kg-", "kp_"].some((prefix) => value.toLowerCase().startsWith(prefix))) seen.add(value);
      }
    }
    return Array.from(seen).slice(0, 16);
  }, [items]);

  const rows = useMemo(() => {
    let out = items;
    if (filter === "pending") out = out.filter((m) => m.needs_review);
    else if (filter === "review") out = out.filter((m) => m.status === "active" && !m.needs_review);
    else if (filter === "done") out = out.filter((m) => m.status === "resolved");
    const q = query.trim().toLowerCase();
    if (activeTag) {
      out = out.filter((m) => {
        const tags = [
          ...(m.user_tags ?? []),
          ...(m.knowledge_points ?? []),
          ...(m.error_tags ?? []),
          ...(m.structure_title ? [m.structure_title] : []),
        ];
        return tags.some((tag) => String(tag).toLowerCase() === activeTag.toLowerCase());
      });
    }
    if (!q) return out;
    return out.filter((m) => {
      const haystack = [
        m.question_text,
        m.question_latex,
        m.structure_title,
        ...(m.user_tags ?? []),
        ...(m.knowledge_points ?? []),
        ...(m.error_tags ?? []),
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [items, filter, query, activeTag]);

  const saveTags = async (m: MistakeEntry, tags: string[]) => {
    const res = await updateMistakeTags(m.id, tags);
    if (!res.ok) return;
    setItems((prev) =>
      prev.map((item) => (item.id === m.id ? { ...item, user_tags: res.tags ?? tags } : item)),
    );
  };

  const addTag = (m: MistakeEntry) => {
    const draft = (tagDrafts[m.id] || "").trim();
    if (!draft) return;
    const next = Array.from(new Set([...(m.user_tags ?? []), draft.slice(0, 20)]));
    setTagDrafts((prev) => ({ ...prev, [m.id]: "" }));
    void saveTags(m, next);
  };

  const exportCsv = () => {
    if (!rows.length) return;
    const escape = (value: unknown) => `"${String(value ?? "").replace(/"/g, '""')}"`;
    const header = [
      t("Date"),
      t("Subject"),
      t("Question"),
      t("Wrong answer"),
      t("Correct answer"),
      t("Cause"),
      t("Knowledge point"),
      t("My tags"),
      t("Status"),
      t("Mastery"),
    ];
    const lines = rows.map((m) =>
      [
        fmtDate(m.updated_at || m.created_at, "short"),
        m.subject || "",
        m.question_latex || m.question_text || "",
        m.wrong_answer || "",
        m.correct_answer || "",
        errorTagLabels(m.error_tags, t, " / "),
        (m.knowledge_points ?? []).join(" / "),
        (m.user_tags ?? []).join(" / "),
        m.status === "resolved" ? t("Cleared") : m.needs_review ? t("Awaiting guardian") : t("To review"),
        typeof m.mastery_probability === "number" ? `${Math.round(m.mastery_probability * 100)}%` : "",
      ]
        .map(escape)
        .join(","),
    );
    const blob = new Blob(["﻿" + [header.map(escape).join(","), ...lines].join("\r\n")], {
      type: "text/csv;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = t("Mistakes export {{date}}.csv", { date: new Date().toISOString().slice(0, 10) });
    a.click();
    URL.revokeObjectURL(url);
  };

  /** 错题快照 → dataURL（讲题带图，模型才能看到完整题面，不只 OCR 截断文本）。 */
  const snapshotDataUrl = useCallback(async (m: MistakeEntry): Promise<string | undefined> => {
    if (!m.snapshot_path) return undefined;
    try {
      const res = await fetch(mistakeSnapshotUrl(m.id, getActiveChildId()));
      if (!res.ok) return undefined;
      const blob = await res.blob();
      return await new Promise<string | undefined>((resolve) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || "") || undefined);
        reader.onerror = () => resolve(undefined);
        reader.readAsDataURL(blob);
      });
    } catch {
      return undefined; // 快照拉不到就纯文字讲，不挡讲题
    }
  }, []);

  const explain = async (
    m: MistakeEntry,
    mode: SolveModeId,
    options?: { skipRecall?: boolean },
  ) => {
    if (explainingId) return;
    setExplainingId(m.id);
    try {
      // 解题前查一次精确同题：命中就先展示上次讲解，用户仍可点“重新讲一遍”。
      if (mode === "deep_solve" && !options?.skipRecall) {
        try {
          const res = await lookupSolutionCard({
            question_text: m.question_latex || m.question_text,
            child_id: getActiveChildId(),
          });
          if (res.ok && res.card) {
            setRecallMistake(m);
            return;
          }
        } catch {
          /* 查询失败不挡讲题 */
        }
      }
      // 把“当时怎么错的”交给老师，讲解才对得上孩子的卡点；不传正确答案，
      // 避免在输入框里先把答案剧透出来。口述卡存的不是作答，是卡住的那一步。
      const context = [
        m.wrong_answer
          ? m.source === "tutor_dialogue"
            ? t("Where I got stuck: {{answer}}", { answer: m.wrong_answer })
            : t("My answer back then: {{answer}}", { answer: m.wrong_answer })
          : "",
        m.error_tags?.length
          ? t("What I think went wrong: {{causes}}", { causes: errorTagLabels(m.error_tags, t, "、") })
          : "",
      ]
        .filter(Boolean)
        .join("\n");
      // 原卷溯源：错题来自某张卷时，讲解回写归档到那张卷（讲完变“已讲”）。
      const paperSid = /^([^:]+):read_/.exec(m.source_page_id || "")?.[1];
      // 走统一交接（solve-modes）：与画布/拍题一致地清掉上一轮的“先讲思路”
      // 提示状态。旧实现只 setPendingPromptPayload，学生上一次用过提示模式时，
      // 这里点“讲给我听”仍会被当成提示模式，答案被藏起来。
      startSolveInChat(
        {
          mode,
          text: [m.question_latex || m.question_text, context].filter(Boolean).join("\n"),
          imageDataUrl: await snapshotDataUrl(m),
          paperSessionId: paperSid || undefined,
        },
        (href) => router.push(href),
      );
    } finally {
      setExplainingId("");
    }
  };

  const openVariants = async (m: MistakeEntry, regenerate = false) => {
    variantOpenRef.current = true;
    setVariantMistake(m);
    setVariantBusy(true);
    setVariantError("");
    setVariantList([]);
    setVariantIndex(0);
    setVariantAnswer("");
    setVariantResult(null);
    setVariantCorrect(0);
    setTargetedKey("");
    setTargetedError("");
    answerRecorder.cancel();
    const taskLabel = m.knowledge_points?.[0] || m.structure_title || m.question_text.slice(0, 20).replace(/\n/g, " ");
    const task = createTask({
      kind: "variants",
      title: t("{{label}} · {{count}} similar problems", { label: taskLabel, count: 3 }),
      ref: m.id,
    });
    try {
      const res = await generateMistakeVariants(m.id, 3, regenerate);
      if (!res.ok) throw new Error(res.error || "variants failed");
      const list = res.variants ?? [];
      setVariantList(list);
      if (!list.length) throw new Error(t("No usable similar problems this time, please try again later."));
      updateTask(task.id, { status: "done", resultCount: list.length });
      if (variantOpenRef.current) markTaskSeen(task.id);
    } catch (err) {
      const message = err instanceof Error ? err.message : "";
      const readable = message && message !== "variants failed"
        ? message
        : t("Could not generate similar problems right now. Try again in a moment; if it keeps failing, restart LinKey.");
      setVariantError(readable);
      updateTask(task.id, { status: "failed", error: readable });
      if (variantOpenRef.current) markTaskSeen(task.id);
    } finally {
      setVariantBusy(false);
    }
  };

  const submitVariant = async () => {
    const item = variantList[variantIndex];
    const text = variantAnswer.trim();
    if (!item || !text || variantBusy) return;
    setVariantBusy(true);
    setVariantResult(null);
    try {
      const res = await gradeVariant({
        question_text: item.text,
        child_answer: text,
        correct_answer: item.answer,
        mistake_id: variantMistake?.id,
        knowledge_point: variantMistake?.knowledge_points?.[0] || variantMistake?.structure_title || "",
        subject: variantMistake?.subject,
        grade_band: variantMistake?.grade_band,
        difficulty: item.difficulty,
      });
      if (!res.ok) throw new Error(res.error || "grade failed");
      const result = {
        correct: res.correct ?? null,
        explanation: res.explanation,
        correct_answer: res.correct_answer || item.answer,
      };
      setVariantResult(result);
      if (result.correct === true) setVariantCorrect((n) => n + 1);
    } catch {
      setVariantError(t("Could not grade the practice problem. Try again."));
    } finally {
      setVariantBusy(false);
    }
  };

  const saveVariantToMistakes = async (item: MistakeVariant) => {
    if (!variantMistake || targetedBusy) return;
    const key = `${variantMistake.id}:${variantIndex}`;
    setTargetedBusy(true);
    setTargetedError("");
    try {
      const res = await targetedRecordMistake(variantMistake.id, {
        question_text: item.text,
        correct_answer: item.answer,
        wrong_answer: variantResult?.correct === false ? variantAnswer : "",
        error_tags: variantMistake.error_tags,
        note: "由变式练习专项补录",
      });
      if (!res.ok) {
        setTargetedError(res.error || t("Could not add to the mistake notebook."));
        return;
      }
      setTargetedKey(key);
      setReloadKey((k) => k + 1);
    } catch {
      setTargetedError(t("Could not add to the mistake notebook."));
    } finally {
      setTargetedBusy(false);
    }
  };

  // 语音写答案：不会打字/不会输公式的学生，说一遍转成文字追加进答案框（2026-12-02）。
  // 复用聊天输入框同一套录音→STT 链路；转写文本与手打/拍照一致，之后仍可编辑。
  const handleVariantVoiceTranscript = useCallback((text: string) => {
    setVariantAnswer((prev) => {
      const next = (prev || "").trimEnd();
      return next ? `${next}\n${text}` : text;
    });
    setVariantResult(null);
  }, []);
  const answerRecorder = useVoiceRecorder(handleVariantVoiceTranscript);

  useEffect(() => {
    if (loading || practiceOpened.current || !items.length) return;
    const pid = new URLSearchParams(window.location.search).get("practice");
    if (!pid) return;
    const target = items.find((m) => m.id === pid);
    if (target) {
      practiceOpened.current = true;
      void openVariants(target);
    }
  }, [items, loading]);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
        <Loader2 size={16} className="animate-spin" /> {t("Loading the mistake notebook…")}
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <span className="lt-empty-icon"><BookX size={22} /></span>
          <div className="text-[14px] font-semibold">{t("Mistake notebook is unavailable right now")}</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">{loadError}</p>
          <div className="mt-1 flex gap-2">
            <button type="button" onClick={() => setReloadKey((n) => n + 1)} className="lt-btn lt-btn-primary lt-btn-sm">
              {t("Retry")}
            </button>
            <Link href="/tutor" className="lt-btn lt-btn-soft lt-btn-sm">{t("Back to today")}</Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="lt-page lt-page-narrow lt-scroll">
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">{t("Mistake notebook")}</p>
          <h1 className="lt-h1 mt-1">{t("Mistakes are where the next points come from")}</h1>
          <p className="lt-sub">{t("Grouped by status: problems awaiting guardian confirmation can be overridden or practiced right away; problems to review return to training on schedule.")}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setManualError("");
              setManualOpen(true);
            }}
            className="lt-btn lt-btn-primary"
          >
            <Plus size={13} />
            {t("Add a mistake manually")}
          </button>
          {featureFlags.tutorPracticeCenter && items.length > 0 && (
            <Link className="lt-btn lt-btn-soft" href="/tutor/practice">去练习中心导入</Link>
          )}
          {rows.length > 0 ? (
            <>
              <Link href="/tutor/worksheet?plan=weak&count=12" className="lt-btn lt-btn-soft">
                <Dumbbell size={13} />
                {t("Pick problems by weak spots")}
              </Link>
              <button type="button" onClick={exportCsv} className="lt-btn lt-btn-soft">
                <Download size={13} />
                {t("Export spreadsheet")}
              </button>
              <Link
                href={`/tutor/worksheet?ids=${encodeURIComponent(rows.map((m) => m.id).join(","))}`}
                className="lt-btn lt-btn-soft"
              >
                <FileText size={13} />
                {t("Build a practice sheet ({{count}})", { count: rows.length })}
              </Link>
            </>
          ) : null}
        </div>
      </header>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] flex-1">
          <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--lt-muted)]" />
          <input data-voice="off"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t("Search question, cause, knowledge point or tag")}
            aria-label={t("Search mistakes")}
            className="h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] pl-9 pr-3 text-[12px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]/50"
          />
        </div>
        <TutorInputAssist
          compact
          showPhoto={false}
          showImport={false}
          onText={(text) => setQuery((prev) => `${prev}${prev ? " " : ""}${text}`)}
        />
        {activeTag ? (
          <button type="button" onClick={() => setActiveTag("")} className="lt-chip" data-tone="coral">
            #{activeTag} <X size={11} />
          </button>
        ) : null}
      </div>

      {allTags.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <Tag size={12} className="text-[var(--lt-muted)]" />
          {allTags.map((tag) => (
            <button
              key={tag}
              type="button"
              onClick={() => setActiveTag(activeTag === tag ? "" : tag)}
              className={`lt-chip transition ${activeTag === tag ? "ring-1 ring-[var(--lt-coral)]/50" : ""}`}
              data-tone="neutral"
            >
              {tag}
            </button>
          ))}
        </div>
      ) : null}

      <div className="lt-seg self-start">
        {(
          [
            ["all", t("All"), counts.all],
            ["pending", t("Awaiting guardian"), counts.pending],
            ["review", t("To review"), counts.review],
            ["done", t("Cleared"), counts.done],
          ] as Array<[Filter, string, number]>
        ).map(([key, label, n]) => (
          <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)} className="lt-seg-btn">
            {label} {n}
          </button>
        ))}
      </div>

      {rows.length === 0 ? (
        <div className="lt-empty">
          <span className="lt-empty-icon"><BookX size={22} /></span>
          <div className="text-[14px] font-semibold">
            {filter === "pending" ? t("No mistakes awaiting confirmation") : t("No mistakes here yet")}
          </div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
            {items.length === 0
              ? t("Capture a homework page and mistakes show up here automatically; after the explanation you can move on to today's training.")
              : t("Try a different filter.")}
          </p>
          {items.length === 0 ? (
            <Link href="/tutor/capture" className="lt-btn lt-btn-primary lt-btn-sm mt-1">{t("Go capture")}</Link>
          ) : (
            <button type="button" onClick={() => setFilter("all")} className="lt-btn lt-btn-soft lt-btn-sm mt-1">
              {t("View all")}
            </button>
          )}
        </div>
      ) : (
        <div className="flex flex-col gap-2.5">
          {rows.map((m) => {
            const pending = Boolean(m.needs_review);
            const done = m.status === "resolved";
            const state = pending ? "pending" : done ? "done" : "review";
            const mastery = typeof m.mastery_probability === "number" ? m.mastery_probability : null;
            const nextReview =
              typeof m.repetition?.next_review_at === "number" ? m.repetition.next_review_at : null;
            // 没排期（口述卡首次练习前）或已到期，才算“今天该复习”。
            const due = nextReview === null || nextReview * 1000 <= Date.now();
            const experiment =
              featureFlags.tutorExperiments && experiments.length
                ? matchExperimentForText(experiments, {
                    subject: m.subject,
                    text: [
                      m.question_text,
                      m.question_latex,
                      m.structure_title,
                      ...(m.knowledge_points ?? []),
                    ]
                      .filter(Boolean)
                      .join(" "),
                    cardIds: m.card_id ? [String(m.card_id)] : [],
                  })
                : null;
            return (
              <article key={m.id} id={`mistake-${m.id}`} className="lt-problem-card" data-state={state}>
                <div className="flex items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="lt-chip" data-tone={subjectTone(m.subject)}>{t(`subject.${m.subject}`)}</span>
                      <span className="lt-chip" data-tone={pending ? "amber" : done ? "green" : "coral"}>
                        {pending ? t("Awaiting guardian confirmation") : done ? t("Cleared") : t("To review")}
                      </span>
                      {m.structure_title ? <span className="lt-chip" data-tone="indigo">{m.structure_title}</span> : null}
                      {!pending && !done && ((m.independent_streak || 0) > 0 || m.retell_passed) ? (
                        <span className="lt-chip" data-tone="teal">
                          独立 {m.independent_streak || 0}/2 · {m.retell_passed ? "复述通过" : "待复述"}
                        </span>
                      ) : null}
                      <span className="text-[10.5px] text-[var(--lt-muted)]">{fmtDate(m.updated_at || m.created_at, "short")}</span>
                      {!pending && !done && nextReview !== null && !due ? (
                        <span className="lt-chip" data-tone="neutral">
                          {t("Next review {{date}}", { date: fmtDate(nextReview, "short") })}
                        </span>
                      ) : null}
                    </div>
                    <div className="lt-problem-q mt-2 line-clamp-2">
                      <RichInlineMarkdown content={m.question_latex || m.question_text} />
                    </div>
                    {Object.keys(m.options ?? {}).length > 0 ? (
                      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-[11.5px] text-[var(--lt-muted)]">
                        {Object.entries(m.options ?? {}).map(([k, v]) => (
                          <span key={k} className="min-w-0 truncate"><RichInlineMarkdown content={`${k}. ${v}`} /></span>
                        ))}
                      </div>
                    ) : null}
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {m.error_tags?.length ? (
                        m.error_tags.slice(0, 3).map((tag) => (
                          <span key={tag} className="lt-chip" data-tone={tagTone(tag)}>{errorTagLabels([tag], t, " · ")}</span>
                        ))
                      ) : (
                        <span className="lt-chip" data-tone="neutral">{t("Cause not analyzed yet")}</span>
                      )}
                    </div>
                    {m.mistake_analysis ? (
                      <div className="mt-2 rounded-xl border-l-[3px] border-[rgba(225,91,56,0.35)] bg-[rgba(225,91,56,0.05)] px-3 py-2 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
                        <RichInlineMarkdown content={m.mistake_analysis} />
                      </div>
                    ) : null}
                    {expandedId === m.id ? (
                      <div className="mt-2.5 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3.5">
                        {m.correct_answer ? (
                          <p className="text-[12px]"><span className="text-[var(--lt-muted)]">{t("Correct answer:")}</span><RichInlineMarkdown content={m.correct_answer} /></p>
                        ) : null}
                        {m.wrong_answer ? (
                          <p className="mt-1 text-[12px]">
                            <span className="text-[var(--lt-muted)]">
                              {m.source === "tutor_dialogue" ? t("Stuck at:") : t("Your answer then:")}
                            </span>
                            <RichInlineMarkdown content={m.wrong_answer} />
                          </p>
                        ) : null}
                        {(m.option_diagnoses ?? []).length > 0 ? (
                          <ul className="mt-2 space-y-1">
                            {(m.option_diagnoses ?? []).map((d, k) => (
                              <li key={k} className="text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
                                {d.option ? <span className="font-semibold text-[var(--lt-ink)]">{d.option}. </span> : null}
                                <RichInlineMarkdown content={d.note || ""} />
                              </li>
                            ))}
                          </ul>
                        ) : null}
                        {(() => {
                          const url = mistakeSnapshotUrl(m.id, getActiveChildId());
                          return url ? (
                            // eslint-disable-next-line @next/next/no-img-element
                            <img
                              src={url}
                              alt={t("Original page image")}
                              className="mt-2.5 max-h-48 rounded-lg border border-[var(--lt-line)]"
                              onError={(e) => {
                                e.currentTarget.style.display = "none";
                              }}
                            />
                          ) : null;
                        })()}
                      </div>
                    ) : null}
                  </div>
                  {mastery !== null ? (
                    <div className="lt-mastery" style={{ ["--v" as string]: Math.max(0.02, Math.min(1, mastery)) }} title={t("Mastery {{pct}}%", { pct: Math.round(mastery * 100) })}>
                      <span>{Math.round(mastery * 100)}%</span>
                    </div>
                  ) : null}
                </div>

                <div className="lt-problem-actions">
                  <SolveModePicker
                    variant="row"
                    modes={REVIEW_SOLVE_MODES}
                    disabled={Boolean(explainingId)}
                    onSelect={(mode) => void explain(m, mode)}
                  />
                  {explainingId === m.id ? (
                    <span className="text-[11px] text-[var(--lt-muted)]">准备中…</span>
                  ) : null}
                  {featureFlags.problemVideoLessonUi ? (() => {
                    // 直连优先（2026-12-03 L2）：错题已对齐 card_id 且该卡有内置微课
                    // （知识点课，turn_id = builtin_<卡id>）→ 直接秒开，不走题干相似度
                    // （内置课没有题干指纹，0.8 相似度对它永远匹配不上）。直连未命中
                    // 再回退旧的"用户生成课"题干匹配。
                    const cardId = String(m.card_id || "");
                    const direct =
                      cardId &&
                      lessons.some((l) => l.turn_id === `builtin_${cardId}`)
                        ? `builtin_${cardId}`
                        : "";
                    const turn = direct || findLessonForQuestion(m.question_text, lessons);
                    return turn ? (
                      <Link
                        href={`/tutor/courseware/player?turn=${encodeURIComponent(turn)}`}
                        className="lt-btn lt-btn-soft lt-btn-sm"
                        title={t("This problem has a video explanation")}
                      >
                        <Clapperboard size={12} strokeWidth={2} />
                        {t("Video explanation")}
                      </Link>
                    ) : null;
                  })() : null}
                  {experiment ? (
                    <Link
                      href={`/tutor/experiments/${encodeURIComponent(experiment.id)}`}
                      className="lt-btn lt-btn-soft lt-btn-sm"
                      title={`做实验：${experiment.title}`}
                    >
                      <FlaskConical size={12} strokeWidth={2} />
                      做实验
                    </Link>
                  ) : null}
                  {m.source_page_id?.startsWith("chat:") && m.source_page_id.split(":")[1] ? (
                    <Link href={`/tutor/chat/${encodeURIComponent(m.source_page_id.split(":")[1])}`} className="lt-btn lt-btn-soft lt-btn-sm">
                      查看原对话
                    </Link>
                  ) : m.source_page_id ? (
                    <Link
                      href={`/tutor/canvas?sid=${encodeURIComponent(m.source_page_id.split(":")[0])}${
                        sourcePageOf(m.source_page_id) ? `&page=${sourcePageOf(m.source_page_id)}` : ""
                      }${
                        Array.isArray(m.source_bbox) && m.source_bbox.length === 4
                          ? `&bbox=${m.source_bbox.join(",")}`
                          : ""
                      }`}
                      className="lt-btn lt-btn-soft lt-btn-sm"
                    >
                      {t("View original page")}
                    </Link>
                  ) : null}
                  <button type="button" onClick={() => setExpandedId(expandedId === m.id ? "" : m.id)} className="lt-btn lt-btn-soft lt-btn-sm">
                    {expandedId === m.id ? t("Collapse") : t("Details")}
                  </button>
                  <button
                    type="button"
                    onClick={() => setMoreId(moreId === m.id ? "" : m.id)}
                    className="lt-btn lt-btn-soft lt-btn-sm"
                  >
                    {moreId === m.id ? t("Collapse") : t("More")}
                  </button>
                  {moreId === m.id ? (
                    <>
                      <button type="button" onClick={() => setRecallMistake(m)} className="lt-btn lt-btn-soft lt-btn-sm">
                        <History size={12} strokeWidth={2} />
                        {t("Last explanation")}
                      </button>
                      <button
                        type="button"
                        onClick={() => void openVariants(m)}
                        className="lt-btn lt-btn-soft lt-btn-sm !border-[rgba(225,91,56,0.35)] !text-[var(--lt-coral)]"
                      >
                        <Dumbbell size={12} strokeWidth={2} />
                        {t("Practice similar problems")}
                      </button>
                      <button
                        type="button"
                        onClick={() => setCoachMistake(m)}
                        className="lt-btn lt-btn-soft lt-btn-sm"
                      >
                        <Lightbulb size={12} strokeWidth={2} />
                        思维追问
                      </button>
                      {m.subject === "physics" ? (
                        <button
                          type="button"
                          onClick={() => setPhysicsMistake(m)}
                          className="lt-btn lt-btn-soft lt-btn-sm"
                        >
                          过程动画
                        </button>
                      ) : null}
                    </>
                  ) : null}
                  {moreId === m.id ? (
                    <MistakeAdjudication
                      mistake={m}
                      onUpdated={() => setReloadKey((k) => k + 1)}
                    />
                  ) : null}
                  {!pending && !done && due ? (
                    <Link href={`/tutor/training?mistake=${encodeURIComponent(m.id)}`} className="lt-btn lt-btn-soft lt-btn-sm ml-auto !border-[rgba(91,110,225,0.35)] !text-[var(--lt-indigo)]">
                      {t("Go review")}
                    </Link>
                  ) : null}
                  {pending ? (
                    <>
                      <Link
                        href={`/tutor/training?mistake=${encodeURIComponent(m.id)}`}
                        className="lt-btn lt-btn-soft lt-btn-sm ml-auto !border-[rgba(91,110,225,0.35)] !text-[var(--lt-indigo)]"
                      >
                        {t("Go train")}
                      </Link>
                      <Link href="/tutor/parent" className="lt-btn lt-btn-soft lt-btn-sm">
                        {t("Go confirm")}
                      </Link>
                    </>
                  ) : null}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {manualOpen ? (
        <div className="lt-dialog-backdrop fixed inset-0 z-[80] flex items-center justify-center p-4">
          <div
            className="lt-card flex max-h-[90vh] w-full max-w-[960px] flex-col overflow-hidden p-0"
            role="dialog"
            aria-modal="true"
            aria-label={t("Add a mistake manually")}
            onKeyDown={(event) => {
              if (event.key === "Escape" && !manualBusy) {
                setManualOpen(false);
              } else if (
                (event.ctrlKey || event.metaKey) &&
                event.key === "Enter" &&
                !manualBusy &&
                manualForm.question_text.trim()
              ) {
                event.preventDefault();
                void submitManual();
              }
            }}
          >
            <div className="flex items-center gap-2 border-b border-[var(--lt-line)] px-4 py-3">
              <Plus size={15} className="text-[var(--lt-coral)]" />
              <div className="min-w-0 flex-1">
                <div className="text-[13.5px] font-semibold">{t("Add a mistake manually")}</div>
                <div className="mt-0.5 text-[10.5px] text-[var(--lt-muted)]">
                  {t("Straight into the review queue; the question is required, everything else is optional.")}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setManualOpen(false)}
                className="grid h-8 w-8 place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]"
                aria-label={t("Close")}
              >
                <X size={16} />
              </button>
            </div>
            <div className="lt-scroll min-h-0 flex-1 overflow-y-auto p-4">
              <div className="grid gap-4 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)]">
              <div>
              <label htmlFor="manual-question" className="text-[11px] font-medium text-[var(--lt-muted)]">{t("Question *")}</label>
              <textarea data-voice="off"
                id="manual-question"
                value={manualForm.question_text}
                onChange={(event) =>
                  setManualForm((form) => {
                    const question_text = event.target.value.slice(0, 600);
                    const guessed =
                      form.subject === "math" ? guessSubject(question_text) : "";
                    return {
                      ...form,
                      question_text,
                      subject: guessed || form.subject,
                    };
                  })
                }
                placeholder={t("Paste or type the question")}
                className="mt-1 min-h-[100px] w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12.5px] outline-none focus:border-[var(--lt-coral)]/50"
              />
              <TutorInputAssist
                className="mt-1.5"
                disabled={manualBusy}
                photoTitle={t("拍题目")}
                photoHint="拍下题目照片，识别题干后填入；可继续修改。"
                recognize={(img) =>
                  transcribeQuestion({ imageDataUrl: img }).then((res) => {
                    if (!res.ok) throw new Error(res.error || "题目识别失败");
                    return res.questionText || "";
                  })
                }
                onText={(text) =>
                  setManualForm((form) => {
                    const question_text = `${form.question_text}${form.question_text ? "\n" : ""}${text}`.slice(0, 600);
                    const guessed = form.subject === "math" ? guessSubject(question_text) : "";
                    return { ...form, question_text, subject: guessed || form.subject };
                  })
                }
              />
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="manual-wrong" className="text-[11px] font-medium text-[var(--lt-muted)]">{t("My wrong answer")}</label>
                  <input data-voice="off"
                    id="manual-wrong"
                    value={manualForm.wrong_answer}
                    onChange={(event) =>
                      setManualForm((form) => ({ ...form, wrong_answer: event.target.value.slice(0, 200) }))
                    }
                    placeholder={t("What did you write back then (optional)")}
                    className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 text-[12px] outline-none focus:border-[var(--lt-coral)]/50"
                  />
                  <TutorInputAssist
                    className="mt-1.5"
                    compact
                    disabled={manualBusy}
                    photoTitle={t("拍我的作答")}
                    photoHint="拍下你当时的作答，识别后填入。"
                    recognize={(img) =>
                      transcribeAnswer({ imageDataUrl: img, questionText: manualForm.question_text }).then((res) => {
                        if (!res.ok) throw new Error(res.error || "答案识别失败");
                        return res.answerText || "";
                      })
                    }
                    onText={(text) => setManualForm((form) => ({ ...form, wrong_answer: `${form.wrong_answer}${form.wrong_answer ? " " : ""}${text}`.slice(0, 200) }))}
                  />
                </div>
                <div>
                  <label htmlFor="manual-correct" className="text-[11px] font-medium text-[var(--lt-muted)]">{t("Correct answer")}</label>
                  <input data-voice="off"
                    id="manual-correct"
                    value={manualForm.correct_answer}
                    onChange={(event) =>
                      setManualForm((form) => ({ ...form, correct_answer: event.target.value.slice(0, 300) }))
                    }
                    placeholder={t("Optional; used on the review card")}
                    className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 text-[12px] outline-none focus:border-[var(--lt-coral)]/50"
                  />
                  <TutorInputAssist
                    className="mt-1.5"
                    compact
                    disabled={manualBusy}
                    photoTitle={t("拍正确答案")}
                    photoHint="拍下正确答案或参考答案，识别后填入。"
                    onText={(text) => setManualForm((form) => ({ ...form, correct_answer: `${form.correct_answer}${form.correct_answer ? " " : ""}${text}`.slice(0, 300) }))}
                  />
                </div>
              </div>
              <div className="mt-3">
                <label htmlFor="manual-options" className="text-[11px] font-medium text-[var(--lt-muted)]">{t("Options (one per line)")}</label>
                <textarea data-voice="off"
                  id="manual-options"
                  value={manualForm.options_text}
                  onChange={(event) =>
                    setManualForm((form) => ({ ...form, options_text: event.target.value.slice(0, 500) }))
                  }
                  placeholder={"A. 氧气\nB. 二氧化碳\nC. 水\nD. 氯化钠"}
                  className="mt-1 min-h-[64px] w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12px] outline-none focus:border-[var(--lt-coral)]/50"
                />
                <TutorInputAssist
                  className="mt-1.5"
                  compact
                  disabled={manualBusy}
                  onText={(text) => setManualForm((form) => ({ ...form, options_text: `${form.options_text}${form.options_text ? "\n" : ""}${text}`.slice(0, 500) }))}
                />
                <p className="mt-1 text-[10.5px] text-[var(--lt-muted)]">
                  {t("Optional; lets the review tell which choice you picked.")}
                </p>
              </div>
              <div className="mt-3">
                <label htmlFor="manual-subject" className="text-[11px] font-medium text-[var(--lt-muted)]">{t("Subject")}</label>
                <select
                  id="manual-subject"
                  value={manualForm.subject}
                  onChange={(event) => setManualForm((form) => ({ ...form, subject: event.target.value }))}
                  className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 text-[12px] outline-none focus:border-[var(--lt-coral)]/50"
                >
                  {MANUAL_SUBJECTS.map(([value, label]) => (
                    <option key={value} value={value}>
                      {t(label)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="mt-3">
                <label className="text-[11px] font-medium text-[var(--lt-muted)]">{t("Cause (multi-select; leave empty to auto-detect)")}</label>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {MANUAL_TAGS.map((value) => {
                    const active = manualForm.error_tags.includes(value);
                    return (
                      <button
                        key={value}
                        type="button"
                        aria-pressed={active}
                        onClick={() =>
                          setManualForm((form) => ({
                            ...form,
                            error_tags: active
                              ? form.error_tags.filter((tag) => tag !== value)
                              : [...form.error_tags, value],
                          }))
                        }
                        className={`lt-chip transition ${active ? "ring-1 ring-[var(--lt-coral)]/50" : ""}`}
                        data-tone={active ? "coral" : "neutral"}
                      >
                        {errorTagLabel(value, t)}
                      </button>
                    );
                  })}
                </div>
              </div>
              <label htmlFor="manual-note" className="mt-3 block text-[11px] font-medium text-[var(--lt-muted)]">{t("Note / where it went wrong")}</label>
              <textarea data-voice="off"
                id="manual-note"
                value={manualForm.note}
                onChange={(event) => setManualForm((form) => ({ ...form, note: event.target.value.slice(0, 200) }))}
                placeholder={t("e.g. took the diameter for the radius; didn't think of drawing the height")}
                className="mt-1 min-h-[64px] w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12.5px] outline-none focus:border-[var(--lt-coral)]/50"
              />
              <TutorInputAssist
                className="mt-1.5"
                compact
                disabled={manualBusy}
                onText={(text) => setManualForm((form) => ({ ...form, note: `${form.note}${form.note ? "\n" : ""}${text}`.slice(0, 200) }))}
              />
              {manualError ? (
                <p className="mt-2 rounded-lg border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
                  {manualError}
                </p>
              ) : null}
              </div>
              <aside className="flex min-w-0 flex-col gap-3 lg:sticky lg:top-0 lg:self-start">
                <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-medium text-[var(--lt-ink-2)]">
                    <span>{t("Live preview")}</span>
                    <span className="font-normal text-[var(--lt-muted)]">{t("Ctrl/Cmd + Enter to save")}</span>
                  </div>
                  <p className="mt-0.5 text-[10.5px] text-[var(--lt-muted)]">{t("Preview updates as you type.")}</p>
                </div>
                <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-3">
                  <div className="mb-2 flex flex-wrap items-center gap-1.5">
                    <span className="lt-chip" data-tone={subjectTone(manualForm.subject)}>
                      {t(`subject.${manualForm.subject}`)}
                    </span>
                    {manualForm.error_tags.slice(0, 3).map((tag) => (
                      <span key={tag} className="lt-chip" data-tone={tagTone(tag)}>
                        {errorTagLabel(tag, t)}
                      </span>
                    ))}
                  </div>
                  {manualForm.question_text.trim() ? (
                    <div className="lt-problem-q text-[13.5px] leading-relaxed">
                      <RichInlineMarkdown content={manualForm.question_text.trim()} />
                    </div>
                  ) : (
                    <div className="rounded-lg border border-dashed border-[var(--lt-line)] px-3 py-6 text-center text-[11.5px] text-[var(--lt-muted)]">
                      {t("No question yet")}
                    </div>
                  )}
                  {Object.keys(manualOptions).length > 0 ? (
                    <ul className="mt-2 grid gap-0.5 text-[12px] text-[var(--lt-muted)] sm:grid-cols-2">
                      {Object.entries(manualOptions).map(([letter, body]) => (
                        <li key={letter} className="min-w-0">
                          <span className="font-semibold text-[var(--lt-ink)]">{letter}. </span>
                          <RichInlineMarkdown content={body} />
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {manualForm.correct_answer.trim() ? (
                    <p className="mt-2 rounded-lg border-l-[3px] border-emerald-500/40 bg-emerald-500/[0.05] px-2.5 py-1.5 text-[12px]">
                      <span className="text-[var(--lt-muted)]">{t("Correct answer")}：</span>
                      <RichInlineMarkdown content={manualForm.correct_answer.trim()} />
                    </p>
                  ) : null}
                  {manualForm.wrong_answer.trim() ? (
                    <p className="mt-1.5 text-[12px]">
                      <span className="text-[var(--lt-muted)]">{t("My wrong answer")}：</span>
                      <RichInlineMarkdown content={manualForm.wrong_answer.trim()} />
                    </p>
                  ) : null}
                  {manualForm.note.trim() ? (
                    <p className="mt-2 rounded-lg border-l-[3px] border-[rgba(225,91,56,0.35)] bg-[rgba(225,91,56,0.05)] px-2.5 py-1.5 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
                      <RichInlineMarkdown content={manualForm.note.trim()} />
                    </p>
                  ) : null}
                </div>
              </aside>
              </div>
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-[var(--lt-line)] px-4 py-3">
              <button type="button" onClick={() => setManualOpen(false)} className="lt-btn lt-btn-soft lt-btn-sm">
                {t("Cancel")}
              </button>
              <button
                type="button"
                onClick={() => void submitManual()}
                disabled={manualBusy || !manualForm.question_text.trim()}
                className="lt-btn lt-btn-primary lt-btn-sm"
              >
                {manualBusy ? <Loader2 size={12} className="animate-spin" /> : null}
                {t("Add to mistake notebook")}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {variantMistake ? (
        <div className="lt-dialog-backdrop fixed inset-0 z-[80] flex items-center justify-center p-4">
          <div className="lt-card flex max-h-[90vh] w-full max-w-[600px] flex-col overflow-hidden p-0" role="dialog" aria-modal="true" aria-label={t("Practice one type from one mistake")}>
            <div className="flex items-center gap-2 border-b border-[var(--lt-line)] px-4 py-3">
              <Dumbbell size={15} className="text-[var(--lt-coral)]" />
              <div className="min-w-0 flex-1">
                <div className="text-[13.5px] font-semibold">{t("One mistake, one whole problem type")}</div>
                <div className="mt-0.5 truncate text-[10.5px] text-[var(--lt-muted)]">
                  {variantMistake.knowledge_points?.[0] || variantMistake.structure_title || t("Similar problems")}
                  {variantList.length
                    ? ` · ${t("{{correct}}/{{total}} correct", { correct: variantCorrect, total: variantList.length })}`
                    : ""}
                </div>
              </div>
              {variantList.length ? (
                <button
                  type="button"
                  onClick={() => void openVariants(variantMistake, true)}
                  disabled={variantBusy}
                  className="lt-btn lt-btn-soft lt-btn-sm"
                >
                  {t("Another set")}
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => {
                  answerRecorder.cancel();
                  setVariantMistake(null);
                }}
                className="grid h-8 w-8 place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]"
                aria-label={t("Close")}
              >
                <X size={16} />
              </button>
            </div>

            <div className="lt-scroll min-h-0 flex-1 overflow-y-auto p-4">
              {variantBusy && !variantList.length ? (
                <div className="flex items-center justify-center gap-2 py-10 text-[12.5px] text-[var(--lt-muted)]">
                  <Loader2 size={15} className="animate-spin" />{" "}
                  {t("Generating {{count}} variants from this mistake's cause… you can close this window; you'll be notified in the corner when it's done", { count: 3 })}
                </div>
              ) : variantError ? (
                <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] p-3 text-[12px] text-[var(--lt-coral)]">
                  {variantError}
                  <button type="button" onClick={() => void openVariants(variantMistake)} className="lt-btn lt-btn-soft lt-btn-sm ml-2">
                    {t("Retry")}
                  </button>
                </div>
              ) : variantList.length ? (
                (() => {
                  const item = variantList[variantIndex];
                  return (
                    <div>
                      <div className="flex items-center justify-between text-[10.5px] text-[var(--lt-muted)]">
                        <span>{t("Problem {{index}} / {{total}}", { index: variantIndex + 1, total: variantList.length })}</span>
                        <span>{item.difficulty === "easier" ? t("Confidence first") : item.difficulty === "harder" ? t("Challenge") : t("Same level")}</span>
                      </div>
                      <div className="lt-problem-q mt-2 text-[14px] leading-relaxed">
                        <RichInlineMarkdown content={item.text} />
                        {!!item.teaching_sources?.length && <p className="mt-2 text-xs text-[var(--lt-muted)]">
                          出题参考 · {item.teaching_sources.map(s => [s.title, s.locator].filter(Boolean).join(" ")).join("、")}
                        </p>}
                      </div>
                      {item.needs_diagram && item.diagram_hint ? (
                        <p className="mt-2 rounded-lg bg-[var(--lt-surface-2)] px-3 py-2 text-[11.5px] text-[var(--lt-muted)]">
                          {t("Diagram hint: {{hint}}", { hint: item.diagram_hint })}
                        </p>
                      ) : null}
                      {variantResult ? (
                        <div
                          className={`mt-3 rounded-xl border p-3 text-[12px] ${
                            variantResult.correct === true
                              ? "border-emerald-500/35 bg-emerald-500/[0.07] text-emerald-700 dark:text-emerald-400"
                              : variantResult.correct === false
                                ? "border-[var(--lt-coral)]/35 bg-[rgba(225,91,56,0.06)] text-[var(--lt-coral)]"
                                : "border-amber-500/35 bg-amber-500/[0.06] text-amber-700"
                          }`}
                        >
                          <div className="font-semibold">
                            {variantResult.correct === true ? t("That's right") : variantResult.correct === false ? t("Not there yet") : t("Could not grade this one")}
                          </div>
                          {variantResult.correct !== true && variantResult.correct_answer ? (
                            <p className="mt-1">{t("Reference answer:")}<RichInlineMarkdown content={variantResult.correct_answer} /></p>
                          ) : null}
                          {variantResult.explanation ? (
                            <div className="mt-1 leading-relaxed"><RichInlineMarkdown content={variantResult.explanation} /></div>
                          ) : null}
                        </div>
                      ) : null}
                      <div className="relative mt-3">
                        <textarea data-voice="off"
                          value={variantAnswer}
                          onChange={(event) => setVariantAnswer(event.target.value.slice(0, 2000))}
                          placeholder={t("Write your answer or key steps")}
                          disabled={Boolean(variantResult) || variantBusy || answerRecorder.state === "recording"}
                          className="min-h-[104px] w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 pb-9 pt-2 text-[12.5px] outline-none focus:border-[var(--lt-coral)]/50 disabled:opacity-70"
                        />
                        {/* 录音中：答案框换成蓝色波形浮层（X 取消 / ↑ 结束并转写） */}
                        {answerRecorder.state === "recording" ? (
                          <VoiceRecordOverlay
                            levelsRef={answerRecorder.levelsRef}
                            onCancel={answerRecorder.cancel}
                            onSend={answerRecorder.stop}
                          />
                        ) : null}
                        {!variantResult ? (
                          <div className="absolute bottom-2 left-2 flex items-center gap-1">
                            <button
                              type="button"
                              onClick={answerRecorder.toggle}
                              disabled={variantBusy || answerRecorder.state === "transcribing"}
                              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11.5px] font-medium text-[var(--lt-coral)] transition-colors hover:bg-[var(--lt-coral)]/10 disabled:opacity-40"
                            >
                              {answerRecorder.state === "transcribing" ? (
                                <Loader2 size={13} className="animate-spin" />
                              ) : (
                                <Mic size={13} strokeWidth={1.9} />
                              )}
                              {answerRecorder.state === "transcribing" ? t("Transcribing…") : t("Can't type? Say your answer")}
                            </button>
                            <button
                              type="button"
                              onClick={() => setAnswerCameraOpen(true)}
                              disabled={variantBusy || answerRecorder.state === "recording"}
                              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11.5px] font-medium text-[var(--lt-coral)] transition-colors hover:bg-[var(--lt-coral)]/10 disabled:opacity-40"
                            >
                              <Camera size={13} strokeWidth={1.9} />
                              {t("Photograph your answer")}
                            </button>
                          </div>
                        ) : null}
                        {!variantResult ? (
                          <TutorInputAssist
                            className="mt-1.5"
                            compact
                            showVoice={false}
                            showPhoto={false}
                            disabled={variantBusy || answerRecorder.state === "recording"}
                            onText={(text) => setVariantAnswer((prev) => `${prev}${prev ? "\n" : ""}${text}`.slice(0, 2000))}
                          />
                        ) : null}
                        {answerRecorder.error ? (
                          <p className="mt-1 text-[11px] leading-relaxed text-[var(--lt-coral)]">
                            {answerRecorder.error}
                          </p>
                        ) : null}
                      </div>
                      <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
                        {variantResult ? (
                          <>
                            <button
                              type="button"
                              onClick={() => void saveVariantToMistakes(item)}
                              disabled={targetedBusy || targetedKey === `${variantMistake.id}:${variantIndex}`}
                              className="lt-btn lt-btn-soft lt-btn-sm"
                              title="把这道理变式挂回原错题，进入同一复习闭环"
                            >
                              {targetedBusy
                                ? "保存中…"
                                : targetedKey === `${variantMistake.id}:${variantIndex}`
                                  ? "已加入错题本"
                                  : "加入错题本 · 专项补录"}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                answerRecorder.cancel();
                                if (variantIndex + 1 >= variantList.length) {
                                  setVariantMistake(null);
                                  return;
                                }
                                setVariantIndex((i) => i + 1);
                                setVariantAnswer("");
                                setVariantResult(null);
                                setTargetedError("");
                              }}
                              className="lt-btn lt-btn-primary lt-btn-sm"
                            >
                              {variantIndex + 1 >= variantList.length ? t("Finish") : t("Next one")}
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => void submitVariant()}
                            disabled={!variantAnswer.trim() || variantBusy}
                            className="lt-btn lt-btn-primary lt-btn-sm"
                          >
                            {variantBusy ? <Loader2 size={12} className="animate-spin" /> : null}
                            {t("Submit")}
                          </button>
                        )}
                      </div>
                      {targetedError ? (
                        <p className="mt-1.5 text-[11px] text-[var(--lt-coral)]">{targetedError}</p>
                      ) : null}
                    </div>
                  );
                })()
              ) : (
                <div className="py-8 text-center text-[12px] text-[var(--lt-muted)]">{t("No practice problems available.")}</div>
              )}
            </div>
          </div>
        </div>
      ) : null}

      <AnswerCameraDialog
        open={answerCameraOpen && Boolean(variantMistake)}
        onClose={() => setAnswerCameraOpen(false)}
        onRecognized={(text) => {
          setVariantAnswer(text.slice(0, 2000));
          setVariantResult(null);
        }}
        questionText={variantList[variantIndex]?.text || ""}
      />

      <SolutionRecallDialog
        open={Boolean(recallMistake)}
        questionText={recallMistake?.question_latex || recallMistake?.question_text || ""}
        onClose={() => setRecallMistake(null)}
        onRetry={() => {
          const mistake = recallMistake;
          setRecallMistake(null);
          if (mistake) void explain(mistake, "deep_solve", { skipRecall: true });
        }}
      />

      <MistakeCoachDialog
        open={Boolean(coachMistake)}
        mistake={coachMistake}
        onClose={() => setCoachMistake(null)}
        onOpenPhysics={(mistake) => setPhysicsMistake(mistake)}
      />

      <PhysicsAnimationDialog
        open={Boolean(physicsMistake)}
        initialQuestion={physicsMistake?.question_latex || physicsMistake?.question_text || ""}
        initialSolution={[physicsMistake?.mistake_analysis || physicsMistake?.correct_answer || ""].join("\n").trim()}
        subject={physicsMistake?.subject || "physics"}
        title={physicsMistake?.question_text?.slice(0, 30) || "物理过程动画解析"}
        onClose={() => setPhysicsMistake(null)}
      />
    </div>
  );
}
