"use client";
/**
 * LinkTutor · 视频课件（2026-11-18）。
 * 图书馆视图：按学科分组 + 时长标签；顶部可直接发起「生成课件」。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { Camera, Clapperboard, Clock3, Crop, ImagePlus, Loader2, Play, Plus, RefreshCw, Search, Sparkles, X } from "lucide-react";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import ContentTabs from "@/components/tutor/ContentTabs";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import BoardLesson from "@/components/video-lesson/BoardLesson";
import { extractAnswerSteps } from "@/lib/answer-steps";
import { fetchVideoLessonStats, listMistakes, transcribeQuestion, type MistakeEntry } from "@/lib/homework-api";
import { setPendingPromptPayload } from "@/lib/pending-prompt";
import { buildSolvePrompt } from "@/lib/solve-modes";
import { cameraErrorMessage, openCameraStream, readCameraDeviceId } from "@/lib/camera";
import { CameraDevicePicker } from "@/components/camera/CameraDevicePicker";
import PhotoCropDialog from "@/components/camera/PhotoCropDialog";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { subjectTone, subjectLabel, subjectColor, TUTOR_SUBJECTS } from "@/lib/tutor-subject";
import { fmtDate } from "@/lib/tutor-format";

interface LessonEntry {
  turn_id: string;
  title: string;
  url: string;
  mtime: number;
  subject?: string;
  question?: string;
  duration_s?: number;
  builtin?: boolean;
  // 2026-12-04 分类：knowledge=知识点微课（内置课为主）/ problem=题目课件。
  // 旧后端响应没有 kind，按 builtin 标志兜底推断。
  kind?: "knowledge" | "problem";
}

/** 任务账本条目（/api/homework/video-lessons/jobs）。只含元数据，无题干。 */
interface JobEntry {
  id: string;
  turn_id?: string;
  status: "queued" | "running" | "done" | "failed" | "cancelled" | "interrupted";
  stage?: string;
  progress?: number;
  message?: string;
  error?: string;
  duration_s?: number | null;
  cache_hit?: string | null;
  created_at: number;
  updated_at: number;
}

const JOB_LABEL: Record<JobEntry["status"], string> = {
  queued: "Queued",
  running: "Running",
  done: "Done",
  failed: "Failed",
  cancelled: "Cancelled",
  interrupted: "Interrupted",
};

function jobTone(status: string): string {
  switch (status) {
    case "done":
      return "green";
    case "running":
      return "sky";
    case "queued":
      return "amber";
    case "failed":
      return "rose";
    default:
      return "indigo";
  }
}

/** 题目课件免费预览（2026-12-16）：轻量识别 + 板书步骤 + 教学策略。 */
interface LessonPreview {
  ok: boolean;
  question: string;
  board_text: string;
  content_type: "problem" | "knowledge" | string;
  subject: string;
  grade_band: string;
  question_type: string;
  kp_id: string;
  kp_title: string;
  estimated_minutes: number[];
  error?: string;
}

/** 云端公共题目题库同题匹配结果。 */
interface ProblemBankMatch {
  hit: boolean;
  no_generation?: boolean;
  turn_id?: string;
  lesson_id?: string;
  title?: string;
  subject?: string;
  grade?: string;
  duration_s?: number;
  url?: string;
  message?: string;
}

async function fetchProblemBankMatch(text: string): Promise<ProblemBankMatch | null> {
  try {
    const res = await fetch(
      `/api/homework/video-lessons/question-bank/match?q=${encodeURIComponent(text.slice(0, 4000))}`,
    );
    if (!res.ok) return null;
    const data = (await res.json()) as ProblemBankMatch;
    return data && data.hit ? data : null;
  } catch {
    return null;
  }
}

const SUBJECTS = TUTOR_SUBJECTS;

function lessonKind(l: LessonEntry): "knowledge" | "problem" {
  return l.kind || (l.builtin ? "knowledge" : "problem");
}

/**
 * 从提示词里抽一个像标题的片段。抽不出来时返回空串，由调用方补
 * `t("Untitled lesson")` —— 这里是模块级函数，拿不到 i18n 上下文。
 */
function lessonTitle(title: string): string {
  const raw = (title || "").trim();
  if (!raw) return "";
  // 历史课件的标题里可能还留着交接指令（后端 2026-12-11 之前直接取消息前
  // 60 字）。这里一并剥掉，老课件在列表里也不会显示成"请把这道题做成…"。
  const stripped = raw
    .replace(/^请(?:一步一步|逐步)?讲(?:解|授)?这道题[：:]\s*/u, "")
    .replace(/^请把这道题做成[^：:\n]*[：:]\s*/u, "")
    .replace(/^(?:Turn this problem into|Explain this problem)[^：:\n]*[：:]\s*/iu, "")
    .trim();
  // 用户提示词里的 LaTeX 不适合当标题：$ 之前的自然语言足够长就用它。
  const head = stripped.split("$")[0].trim();
  if (head.length >= 6) return head;
  const cleaned = stripped.replace(/\$[^$]*\$/g, "…").replace(/\\[a-zA-Z]+/g, "").replace(/\s+/g, " ").trim();
  return cleaned || stripped || raw;
}

function TutorCoursewarePageInner() {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const featureFlags = useFeatureFlags();
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [lessons, setLessons] = useState<LessonEntry[]>([]);
  // 最近生成（2026-12-08）：任务账本只读投影，用于展示排队/生成中/失败/中断。
  const [jobs, setJobs] = useState<JobEntry[]>([]);
  const [stats, setStats] = useState<{
    total: number;
    success_rate: number | null;
    avg_duration_s: number | null;
    p90_duration_s: number | null;
  } | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  // 2026-12-14：「微课」入口合并后，本页只负责题目课件（做题产物）；
  // 知识点微课由 /tutor/knowledge-lessons 承担，页内页签可互跳。
  const [dialogOpen, setDialogOpen] = useState(false);
  const [tab, setTab] = useState<"mistake" | "custom">("mistake");
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [picked, setPicked] = useState("");
  const [custom, setCustom] = useState("");
  // 题目图片（拍照/上传）→ 只转写题干，供生成微课
  const [qImage, setQImage] = useState("");
  const [qCropSrc, setQCropSrc] = useState("");
  const [qCameraOn, setQCameraOn] = useState(false);
  const [qCameraError, setQCameraError] = useState("");
  const [qCameraStarting, setQCameraStarting] = useState(false);
  const [qDevices, setQDevices] = useState<MediaDeviceInfo[]>([]);
  const [qDeviceId, setQDeviceId] = useState("");
  const [qError, setQError] = useState("");
  const [qNote, setQNote] = useState("");
  const [qBusy, setQBusy] = useState(false);
  // 内置课命中但还没决定看哪个（2026-12-11）：原先命中就直接跳转播放，
  // 用户选的是一道具体的题，看到的却是同类知识点微课——无从分辨，只会
  // 觉得"课件还是旧的"。改成问一句。
  const [builtinHit, setBuiltinHit] = useState<{ turnId: string; title: string; text: string } | null>(null);
  // 公共题目题库同题命中（2026-12-16）：命中直接播放，提示用户无需重新生成。
  const [bankHit, setBankHit] = useState<{
    turnId: string;
    title: string;
    subject?: string;
    durationS?: number;
    text: string;
    message?: string;
  } | null>(null);
  // 免费预览确认（2026-12-16）：确认前先看题面识别/步骤/知识点，不启动完整生成。
  const [preview, setPreview] = useState<{ text: string; data: LessonPreview } | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [needsModel, setNeedsModel] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const matchReqRef = useRef(0);
  const qVideoRef = useRef<HTMLVideoElement | null>(null);
  const qStreamRef = useRef<MediaStream | null>(null);
  const qFileRef = useRef<HTMLInputElement | null>(null);

  const loadJobs = useCallback(() => {
    fetch("/api/homework/video-lessons/jobs?limit=8")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d: { ok?: boolean; jobs?: JobEntry[] }) => {
        if (d.ok !== false) setJobs(d.jobs ?? []);
      })
      .catch(() => {});
  }, []);

  // 生成任务进行中时自动轮询（2026-12-09）：此前进度条永远不动，得手动点刷新。
  const hasActiveJob = jobs.some((j) => j.status === "running" || j.status === "queued");
  useEffect(() => {
    if (!hasActiveJob) return;
    const timer = window.setInterval(loadJobs, 5000);
    return () => window.clearInterval(timer);
  }, [hasActiveJob, loadJobs]);

  useEffect(() => {
    let alive = true;
    fetch("/api/homework/video-lessons")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d: { ok?: boolean; lessons?: LessonEntry[] }) => {
        if (!alive) return;
        if (d.ok === false) throw new Error("lessons unavailable");
        setLessons(d.lessons ?? []);
        setLoadError("");
      })
      .catch(() => {
        if (alive) setLoadError("课件列表读取失败，请检查本机服务后重试。");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    fetch("/api/homework/video-lessons/stats")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d: { ok?: boolean; total?: number; success_rate?: number | null; avg_duration_s?: number | null; p90_duration_s?: number | null }) => {
        if (alive && typeof d.total === "number") {
          setStats({
            total: d.total,
            success_rate: d.success_rate ?? null,
            avg_duration_s: d.avg_duration_s ?? null,
            p90_duration_s: d.p90_duration_s ?? null,
          });
        }
      })
      .catch(() => {});
    loadJobs();
    return () => {
      alive = false;
    };
  }, [loadJobs]);

  useEffect(() => {
    if (!dialogOpen) return;
    listMistakes()
      .then((list) => setMistakes(list.filter((m) => m.status !== "resolved").slice(0, 6)))
      .catch(() => setMistakes([]));
  }, [dialogOpen]);

  // 只展示题目课件；知识点微课归 /tutor/knowledge-lessons，避免两个
  // “按知识点”目录给出不同计数。
  const problemLessons = useMemo(
    () => lessons.filter((l) => lessonKind(l) === "problem"),
    [lessons],
  );

  const groups = useMemo(
    () =>
      SUBJECTS.map(([id, label]) => ({
        id,
        label,
        items: problemLessons.filter((l) => (l.subject || "other") === id),
      })).filter((g) => g.items.length > 0),
    [problemLessons],
  );

  const term = query.trim().toLocaleLowerCase();
  const visibleGroups = groups.filter(g => filter === "all" || g.id === filter)
    .map(g => ({ ...g, items: g.items.filter(item => !term ||
      [item.title, item.question, t(g.label)].some(s => s?.toLocaleLowerCase().includes(term))) }))
    .filter(g => g.items.length);

  const stopQCam = useCallback(() => {
    qStreamRef.current?.getTracks().forEach((tr) => tr.stop());
    qStreamRef.current = null;
    setQCameraOn(false);
  }, []);

  useEffect(() => () => stopQCam(), [stopQCam]);

  const closeDialog = useCallback(() => {
    stopQCam();
    setQImage("");
    setQCropSrc("");
    setQCameraError("");
    setQError("");
    setBuiltinHit(null);
    setPreview(null);
    setNeedsModel(false);
    setPreviewError("");
    setPreviewBusy(false);
    setDialogOpen(false);
  }, [stopQCam]);

  useEffect(() => {
    if (!dialogOpen) return;
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.isComposing && !qCropSrc && !qCameraOn && !qBusy && !previewBusy) closeDialog();
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [dialogOpen, qCropSrc, qCameraOn, qBusy, previewBusy, closeDialog]);

  const openQCam = async (preferredId?: string) => {
    setQCameraError("");
    setQImage("");
    setQCameraStarting(true);
    try {
      const result = await openCameraStream(preferredId ?? readCameraDeviceId());
      qStreamRef.current?.getTracks().forEach((track) => track.stop());
      qStreamRef.current = result.stream;
      setQDevices(result.devices);
      setQDeviceId(result.deviceId);
      setQCameraOn(true);
      setTimeout(() => {
        if (qVideoRef.current) {
          qVideoRef.current.srcObject = result.stream;
          void qVideoRef.current.play();
        }
      }, 50);
    } catch (err) {
      setQCameraError(
        cameraErrorMessage(err, t("No camera available. Upload a photo of the problem instead.")),
      );
    } finally {
      setQCameraStarting(false);
    }
  };

  const snapQ = () => {
    const video = qVideoRef.current;
    if (!video) return;
    const w = video.videoWidth || 1280;
    const h = video.videoHeight || 720;
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    canvas.getContext("2d")?.drawImage(video, 0, 0, w, h);
    const shot = canvas.toDataURL("image/jpeg", 0.92);
    setQImage(shot);
    setQCropSrc(shot);
    stopQCam();
  };

  const onQFile = async (file: File) => {
    if (!file.type.startsWith("image/")) return;
    const dataUrl = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = reject;
      reader.readAsDataURL(file);
    }).catch(() => "");
    if (!dataUrl) return;
    stopQCam();
    setQImage(dataUrl);
    setQCropSrc(dataUrl);
    setQError("");
  };

  const recognizeQuestion = async (imageOverride?: string) => {
    const image = imageOverride || qImage;
    if (!image || qBusy) return;
    setQBusy(true);
    setQError("");
    try {
      const res = await transcribeQuestion({ imageDataUrl: image });
      if (!res.ok) {
        setQError(res.error || t("Could not read the problem. Take the photo again."));
        return;
      }
      const text = (res.questionText || "").trim();
      if (!text) {
        setQError(t("No problem found in the photo. Make sure the question text is clear."));
        return;
      }
      setCustom(text);
      setQNote(
        res.truncated
          ? t("This looks incomplete — check that every condition and option is here before generating.")
          : t("Problem recognized. Edit the text below before generating if needed."),
      );
    } catch {
      setQError(t("Could not read the problem. Try again."));
    } finally {
      setQBusy(false);
    }
  };
  // 当前对话框里"要生成课件的那道题"。命中内置课的询问条只在它没被换掉时
  // 显示——否则改了题再点"生成这道题的课件"，生成的还是上一道（2026-12-11）。
  const pendingProblemText = (
    tab === "mistake"
      ? mistakes.find((m) => m.id === picked)?.question_text || ""
      : custom
  ).trim();

  // 免费预览/生成前先查公共题目题库：同题命中直接播放，避免重复生成。
  const startPreview = async () => {
    stopQCam();
    const text = pendingProblemText;
    if (!text || previewBusy) return;
    const req = ++matchReqRef.current;
    setPreviewBusy(true);
    setNeedsModel(false);
    setPreviewError("");
    setBuiltinHit(null);
    setBankHit(null);
    try {
      const bank = await fetchProblemBankMatch(text);
      if (req !== matchReqRef.current) return;
      if (bank?.hit && bank.turn_id) {
        setBankHit({
          turnId: bank.turn_id,
          title: bank.title || "",
          subject: bank.subject,
          durationS: bank.duration_s,
          text,
          message: bank.message,
        });
        setPreview(null);
        return;
      }
      const res = await fetch("/api/homework/video-lessons/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text, language: i18n.language || "zh" }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as LessonPreview;
      if (req !== matchReqRef.current) return;
      if (!data?.ok) {
        setNeedsModel((data as {code?:string})?.code === "model_required");
        throw new Error(data?.error || "未能生成预览，请稍后重试。");
      }
      if (req !== matchReqRef.current) return;
      setPreview({ text, data });
    } catch (err) {
      if (req !== matchReqRef.current) return;
      setPreviewError(
        err instanceof Error ? err.message : t("Preview unavailable. You can still generate directly."),
      );
    } finally {
      if (req === matchReqRef.current) setPreviewBusy(false);
    }
  };

  const confirmGenerate = async () => {
    stopQCam();
    const text = pendingProblemText;
    if (!text) return;
    const req = ++matchReqRef.current;
    setBankHit(null);
    setBuiltinHit(null);
    // 1) 公共题目题库同题精确匹配：命中直接播放并告知无需生成。
    const bank = await fetchProblemBankMatch(text);
    if (req !== matchReqRef.current) return;
    if (bank?.hit && bank.turn_id) {
      setBankHit({
        turnId: bank.turn_id,
        title: bank.title || "",
        subject: bank.subject,
        durationS: bank.duration_s,
        text,
        message: bank.message,
      });
      setPreview(null);
      return;
    }
    // 2) 未命中再按知识点内置微课询问（保留原有行为）。
    try {
      const r = await fetch(
        `/api/knowledge-cards/builtin-lessons/match?q=${encodeURIComponent(text.slice(0, 400))}`,
      );
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = (await r.json()) as { hit?: boolean; turn_id?: string; title?: string };
      if (req !== matchReqRef.current) return;
      if (d?.hit && d.turn_id) {
        setBuiltinHit({ turnId: d.turn_id, title: d.title || "", text });
        return;
      }
    } catch {
      if (req !== matchReqRef.current) return;
    }
    if (req !== matchReqRef.current) return;
    gotoChatGenerate(text);
  };
  useEffect(() => {
    if (!dialogOpen) {
      matchReqRef.current += 1;
      setBankHit(null);
      setBuiltinHit(null);
    }
  }, [dialogOpen]);

  const gotoChatGenerate = (text: string) => {
    matchReqRef.current += 1;
    setBuiltinHit(null);
    // 统一指令（2026-12-11）：五个入口共用 lib/solve-modes 的同一份文案。
    // 这里原来自己拼一句"2-4 分钟…"，既和其他入口说法不一致，又没有
    // 「题目：」标记——后端因此剥不出干净题面，标题和缓存键都带着指令。
    setPendingPromptPayload({
      text: buildSolvePrompt("video_lesson", { text }),
      capability: "video_lesson",
      tools: [],
    });
    setDialogOpen(false);
    router.push("/tutor/chat");
  };
  const openBuiltinLesson = () => {
    if (!builtinHit) return;
    const turnId = builtinHit.turnId;
    setBuiltinHit(null);
    setDialogOpen(false);
    router.push(`/tutor/courseware/player?turn=${encodeURIComponent(turnId)}`);
  };
  const openBankLesson = () => {
    if (!bankHit) return;
    const turnId = bankHit.turnId;
    setBankHit(null);
    setDialogOpen(false);
    router.push(`/tutor/courseware/player?turn=${encodeURIComponent(turnId)}`);
  };

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
        <Loader2 size={16} className="animate-spin" /> {t("Loading lessons…")}
      </div>
    );
  }

  return (
    <div className="lt-page lt-scroll">
      <ContentTabs />
      {loadError ? (
        <div className="mb-3 flex items-center justify-between gap-3 rounded-xl border border-[rgba(225,91,56,0.25)] bg-[rgba(225,91,56,0.07)] px-3.5 py-2.5 text-[12px] text-[#8a3a2a]">
          <span>{loadError}</span>
          <button type="button" className="shrink-0 underline" onClick={() => window.location.reload()}>刷新</button>
        </div>
      ) : null}
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">{t("Problem lessons")}</p>
          <h1 className="lt-h1 mt-1">{t("Turn one problem into one lesson")}</h1>
          <p className="lt-sub">已有课件可以直接打开。新建时先选题、看预览，再决定要不要在线生成。</p>
          {stats && stats.total > 0 ? (
            <p className="mt-1 text-[10.5px] text-[var(--lt-muted)]">
              {t("Last {{n}} runs · success rate ", { n: stats.total })}
              {stats.success_rate == null ? "—" : `${Math.round(stats.success_rate * 100)}%`}
              {stats.avg_duration_s ? t(" · {{n}}s on average", { n: Math.round(stats.avg_duration_s) }) : ""}
              {stats.p90_duration_s ? t(" · 90% within {{n}}s", { n: Math.round(stats.p90_duration_s) }) : ""}
            </p>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
          <span className="lt-chip lt-chip-lg" data-tone="indigo">{t("{{count}} lessons", { count: problemLessons.length })}</span>
          <button type="button" onClick={() => setDialogOpen(true)} className="lt-btn lt-btn-primary">
            <Plus size={14} strokeWidth={2.2} />
            {t("Generate a lesson")}
          </button>
        </div>
      </header>

      {jobs.length > 0 ? (
        <section className="lt-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <h2 className="text-[12.5px] font-semibold">{t("Recent generations")}</h2>
              <p className="text-[10.5px] text-[var(--lt-muted)]">
                {t("Only status is recorded locally; question text is not stored.")}
              </p>
            </div>
            <button type="button" onClick={loadJobs} className="lt-btn lt-btn-soft lt-btn-sm">
              <RefreshCw size={12} strokeWidth={2} /> {t("Refresh")}
            </button>
          </div>
          <ul className="mt-2 divide-y">
            {jobs.map((job) => {
              const label = JOB_LABEL[job.status] ?? "Done";
              const progress = Math.max(0, Math.min(1, Number(job.progress) || 0));
              const duration =
                job.status === "done" && typeof job.duration_s === "number"
                  ? `${Math.round(job.duration_s)}s`
                  : "";
              const detail =
                (job.status === "failed" || job.status === "interrupted" ? job.error : "") ||
                job.message ||
                duration ||
                job.turn_id ||
                job.id;
              return (
                <li key={job.id} className="flex items-center gap-2.5 py-2">
                  <span className="lt-chip shrink-0" data-tone={jobTone(job.status)}>{t(label)}</span>
                  <span className="min-w-0 flex-1 truncate text-[11px] text-[var(--lt-muted)]" title={detail}>
                    {detail}
                  </span>
                  {job.status === "running" || job.status === "queued" ? (
                    <span className="block h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-[var(--lt-line)]">
                      <span
                        className="block h-full rounded-full bg-[var(--lt-coral)] transition-all"
                        style={{ width: `${Math.round(progress * 100)}%` }}
                      />
                    </span>
                  ) : null}
                  <span className="shrink-0 text-[10px] text-[var(--lt-muted)]">
                    {fmtDate(job.updated_at, "datetime", i18n.language)}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}

      {problemLessons.length === 0 ? (
        <div className="lt-empty">
          <span className="lt-empty-icon"><Clapperboard size={22} /></span>
          <div className="text-[14px] font-semibold">{t("No lessons yet")}</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
            {t("Pick a problem from the notebook or paste one in; you get a lesson with an intro and a step-by-step walkthrough.")}
          </p>
          <button type="button" onClick={() => setDialogOpen(true)} className="lt-btn lt-btn-primary lt-btn-sm mt-1">
            {t("Generate your first lesson")}
          </button>
        </div>
      ) : (
        <>
          <div className="lk-library">
            <label><Search size={17}/><input type="search" aria-label="搜索课件" placeholder="搜索标题、题干或学科" value={query} onChange={e=>setQuery(e.target.value)} /></label>
            {featureFlags.knowledgeMicroLessons && <Link className="lt-link" href="/tutor/knowledge-lessons">{t("Knowledge micro-lessons")} →</Link>}
          </div>
          {groups.length > 1 && <div className="lt-seg self-start" role="group" aria-label="筛选学科">
            <button type="button" className="lt-seg-btn" aria-pressed={filter === "all"} onClick={()=>setFilter("all")}>{t("All")} {problemLessons.length}</button>
            {groups.map(g => <button key={g.id} type="button" className="lt-seg-btn" aria-pressed={filter===g.id} onClick={()=>setFilter(filter===g.id?"all":g.id)}>{t(g.label)} {g.items.length}</button>)}
          </div>}
          {!visibleGroups.length && <div className="lt-empty" role="status">
            <strong>没有匹配的课件</strong>
            <button type="button" className="lt-btn lt-btn-soft" onClick={()=>{setFilter("all");setQuery("")}}>清除搜索和筛选</button>
          </div>}
              {visibleGroups.map((group) => (
            <section key={group.id}>
              <div className="lt-section-head">
                <h2 className="lt-section-title">
                  <i className="h-2 w-2 rounded-full" style={{ background: subjectColor(group.id) }} />
                  {t(group.label)}
                  {/* 不能复用 "{{count}} items" —— 那个词条中文是「项」，这里是「个」 */}
                  <span className="ml-1 text-[11px] font-normal text-[var(--lt-muted)]">{t("{{count}} lessons in this subject", { count: group.items.length })}</span>
                </h2>
                <button type="button" onClick={() => setDialogOpen(true)} className="lt-link inline-flex items-center gap-1">
                  <Plus size={11} /> {t("New")}
                </button>
              </div>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {group.items.map((lesson) => (
                  <Link
                    key={lesson.turn_id}
                    href={`/tutor/courseware/player?turn=${encodeURIComponent(lesson.turn_id)}`}
                    className="lt-video-card group"
                  >
                    <div className="lt-video-cover" style={{["--cover" as string]: subjectColor(group.id)}}>
                      <span className="lt-play transition-transform group-hover:scale-105">
                        <Play size={18} strokeWidth={2.2} className="ml-0.5" />
                      </span>
                      <span className="absolute bottom-2.5 left-3 z-10 rounded-full bg-black/35 px-2 py-0.5 text-[10px] font-medium text-white/90 backdrop-blur">
                        {lesson.duration_s
                          ? t("~{{n}} min", { n: Math.max(1, Math.round(lesson.duration_s / 60)) })
                          : t("Open to review")}
                      </span>
                      {lesson.builtin ? (
                        <span className="absolute left-3 top-3 z-10 rounded-full bg-emerald-600/90 px-2 py-0.5 text-[10px] font-semibold text-white">
                          {t("Built-in")}
                        </span>
                      ) : null}
                      <span
                        className="absolute right-3 top-3 z-10 rounded-full bg-white/90 px-2 py-0.5 text-[10px] font-semibold"
                        style={{ color: subjectColor(group.id) }}
                      >
                        {t(group.label)}
                      </span>
                    </div>
                    <div className="p-4">
                      <div className="line-clamp-2 text-[13.5px] font-semibold leading-snug">{lessonTitle(lesson.title) || t("Untitled lesson")}</div>
                      <div className="mt-1.5 flex items-center gap-2 text-[10.5px] text-[var(--lt-muted)]">
                        <span>{fmtDate(lesson.mtime, "full", i18n.language)}</span>
                        {lesson.duration_s ? (
                          <span className="inline-flex items-center gap-0.5"><Clock3 size={10} /> {t("{{n}} min", { n: Math.max(1, Math.round(lesson.duration_s / 60)) })}</span>
                        ) : null}
                      </div>
                    </div>
                  </Link>
                ))}
              </div>
            </section>
          ))}
        </>
      )}

      {dialogOpen ? (
        <div className="lt-dialog-backdrop fixed inset-0 z-50 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label={t("Generate a video explanation")}>
          <div className="lt-card w-full max-w-[560px] max-h-[90dvh] overflow-y-auto">
            <div className="flex items-start gap-3 px-5 pt-5">
              <span className="grid h-9 w-9 flex-none place-items-center rounded-xl bg-[rgba(225,91,56,0.12)] text-[var(--lt-coral)]">
                <Sparkles size={17} strokeWidth={1.9} />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="text-[16px] font-semibold">{t("Generate a video lesson")}</h2>
                <p className="mt-0.5 text-[11.5px] text-[var(--lt-muted)]">{t("Pick a mistake or paste a problem; you get a narrated video with an intro.")}</p>
              </div>
              <button type="button" aria-label={t("Close")} onClick={closeDialog} className="grid h-7 w-7 place-items-center rounded-md text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]">
                <X size={14} />
              </button>
            </div>

            <div className="lt-seg mx-5 mt-4">
              <button type="button" className="lt-seg-btn" aria-pressed={tab === "mistake"} onClick={() => setTab("mistake")}>{t("From the notebook")}</button>
              <button type="button" className="lt-seg-btn" aria-pressed={tab === "custom"} onClick={() => setTab("custom")}>{t("Type it in")}</button>
            </div>

            {tab === "mistake" ? (
              <div className="mx-5 mt-3 max-h-[280px] space-y-1.5 overflow-y-auto lt-scroll">
                {mistakes.length === 0 ? (
                  <p className="rounded-xl bg-[var(--lt-surface-2)] px-3 py-4 text-center text-[12px] text-[var(--lt-muted)]">
                    {t('No problems in the notebook yet. Use "Type it in" instead.')}
                  </p>
                ) : (
                  mistakes.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setPicked(m.id)}
                      className={`flex w-full items-start gap-2.5 rounded-xl border px-3 py-2.5 text-left transition-colors ${
                        picked === m.id
                          ? "border-[rgba(225,91,56,0.45)] bg-[rgba(225,91,56,0.06)]"
                          : "border-[var(--lt-line)] bg-[var(--lt-surface-2)] hover:border-[rgba(225,91,56,0.3)]"
                      }`}
                    >
                      <span className="lt-chip mt-0.5 shrink-0" data-tone={subjectTone(m.subject)}>{subjectLabel(m.subject, t)}</span>
                      <span className="min-w-0 flex-1">
                        <span className="line-clamp-2 block text-[12.5px] leading-relaxed">
                          <RichInlineMarkdown content={m.question_text} />
                        </span>
                      </span>
                    </button>
                  ))
                )}
              </div>
            ) : (
              <div className="mx-5 mt-3">
                {qCameraOn ? (
                  <div className="relative overflow-hidden rounded-xl bg-black">
                    {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
                    <video ref={qVideoRef} className="max-h-[36vh] w-full object-contain" muted playsInline />
                    <button
                      type="button"
                      aria-label={t("Close camera")}
                      onClick={stopQCam}
                      className="absolute right-2 top-2 grid h-7 w-7 place-items-center rounded-full bg-black/60 text-white"
                    >
                      <X size={14} />
                    </button>
                    <div className="flex flex-wrap items-center justify-center gap-2 p-2">
                      <CameraDevicePicker
                        devices={qDevices}
                        deviceId={qDeviceId}
                        starting={qCameraStarting}
                        onChange={(id) => {
                          setQDeviceId(id);
                          void openQCam(id);
                        }}
                      />
                      <button type="button" onClick={snapQ} className="lt-btn lt-btn-primary lt-btn-sm">
                        <Camera size={13} strokeWidth={2} />
                        {t("Capture the problem")}
                      </button>
                    </div>
                  </div>
                ) : qImage ? (
                  <div>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={qImage}
                      alt={t("Problem photo")}
                      className="max-h-[34vh] w-full rounded-xl border border-[var(--lt-line)] bg-white object-contain"
                    />
                    <div className="mt-2 flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => setQCropSrc(qImage)}
                        className="lt-btn lt-btn-soft lt-btn-sm"
                      >
                        <Crop size={12} strokeWidth={2} />
                        {t("Crop one problem")}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setQImage("");
                          setQCropSrc("");
                          setQError("");
                          setQNote("");
                        }}
                        className="lt-btn lt-btn-soft lt-btn-sm"
                      >
                        <RefreshCw size={12} strokeWidth={2} />
                        {t("Choose again")}
                      </button>
                      <button
                        type="button"
                        onClick={() => void recognizeQuestion()}
                        disabled={qBusy}
                        className="lt-btn lt-btn-primary lt-btn-sm"
                      >
                        {qBusy ? <Loader2 size={12} className="animate-spin" /> : null}
                        {qBusy ? t("Recognizing…") : t("Recognize problem")}
                      </button>
                    </div>
                    <p className="mt-2 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
                      {t('Crop one problem if you only want that one; reading the whole page pulls in every problem on it.')}
                    </p>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-center gap-2">
                    <button type="button" onClick={() => void openQCam()} className="lt-btn lt-btn-soft lt-btn-sm">
                      <Camera size={13} strokeWidth={1.9} />
                      {t("Take a photo")}
                    </button>
                    <button type="button" onClick={() => qFileRef.current?.click()} className="lt-btn lt-btn-soft lt-btn-sm">
                      <ImagePlus size={13} strokeWidth={1.9} />
                      {t("Upload a photo")}
                    </button>
                    <span className="text-[10.5px] text-[var(--lt-muted)]">{t("Formulas are easier to photograph than to type.")}</span>
                  </div>
                )}
                {qCameraError ? <p className="mt-2 text-[11.5px] text-[#b23a2c]">{qCameraError}</p> : null}
                {qError ? <p className="mt-2 text-[11.5px] text-[#b23a2c]">{qError}</p> : null}
                {qNote ? <p className="mt-2 text-[11.5px] text-[var(--lt-teal)]">{qNote}</p> : null}
                <textarea data-voice="off"
                  value={custom}
                  onChange={(e) => setCustom(e.target.value)}
                  rows={4}
                  placeholder={t("The recognized problem appears here; you can also paste one, or add a line about what to focus on.")}
                  className="mt-2 w-full resize-none rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2.5 text-[12.5px] leading-relaxed outline-none focus:border-[var(--lt-coral)]"
                />
                <TutorInputAssist
                  className="mt-1.5"
                  compact
                  showPhoto={false}
                  onText={(text) => setCustom((prev) => `${prev}${prev ? "\n" : ""}${text}`)}
                />
              </div>
            )}

            {previewBusy ? (
              <div className="mx-5 mt-3 flex items-center gap-2 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2.5 text-[11.5px] text-[var(--lt-muted)]">
                <Loader2 size={13} className="animate-spin" />
                {t("正在识别题目并生成讲解预览…")}
              </div>
            ) : previewError && previewError.length > 0 ? (
              <div className="mx-5 mt-3 rounded-xl border border-[rgba(225,91,56,0.35)] bg-[rgba(225,91,56,0.06)] px-3 py-2.5">
                <p className="text-[11.5px] text-[#8a3a2a]">
                  {needsModel ? previewError : "暂时无法预览，请检查网络后重试。"}
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <button type="button" onClick={() => void startPreview()} className="lt-btn lt-btn-soft lt-btn-sm">
                    <RefreshCw size={11} strokeWidth={2} /> {t("重试预览")}
                  </button>
                  {needsModel ? <Link className="lt-btn lt-btn-soft lt-btn-sm" href="/tutor/settings">去设置</Link> : (
                  <button
                    type="button"
                    onClick={() => void confirmGenerate()}
                    disabled={tab === "mistake" ? !picked : !custom.trim()}
                    className="lt-btn lt-btn-primary lt-btn-sm"
                  >
                    <Clapperboard size={12} strokeWidth={2} /> {t("直接生成视频")}
                  </button> )}
                </div>
              </div>
            ) : preview && preview.text === pendingProblemText && !builtinHit && !bankHit ? (
              <div className="mx-5 mt-3 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)]/70 p-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[11.5px] font-semibold text-[var(--lt-ink)]">
                    {t("讲解预览")}
                  </span>
                  <span className="lt-chip" data-tone="indigo">{t("题目讲解")}</span>
                  {preview.data.subject ? (
                    <span className="lt-chip" data-tone="neutral">
                      {subjectLabel(preview.data.subject, t)}
                    </span>
                  ) : null}
                  {preview.data.grade_band ? (
                    <span className="lt-chip" data-tone="neutral">{preview.data.grade_band}</span>
                  ) : null}
                  {preview.data.question_type ? (
                    <span className="lt-chip" data-tone="neutral">
                      {preview.data.question_type}
                    </span>
                  ) : null}
                  {preview.data.kp_title ? (
                    <Link
                      href={`/tutor/kp/${encodeURIComponent(preview.data.kp_id)}`}
                      className="ml-auto text-[10.5px] text-[var(--lt-coral)] hover:underline"
                    >
                      {preview.data.kp_title} →
                    </Link>
                  ) : null}
                </div>
                {extractAnswerSteps(preview.data.board_text || "").length >= 2 ? (
                  <div className="mt-2">
                    <BoardLesson
                      question={preview.data.question || pendingProblemText}
                      steps={extractAnswerSteps(preview.data.board_text || "")}
                      title={t("板书预览")}
                    />
                  </div>
                ) : (
                  <p className="mt-2 line-clamp-3 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
                    {preview.data.board_text || t("将按题型自动选择讲解模板。")}
                  </p>
                )}
                <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[10.5px] text-[var(--lt-muted)]">
                    {t("预览不启动完整生成；确认后才开始制作 1–3 分钟视频。")}
                  </span>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => setPreview(null)}
                      className="lt-btn lt-btn-ghost lt-btn-sm"
                    >
                      {t("修改题目")}
                    </button>
                    <button type="button" onClick={() => void confirmGenerate()} className="lt-btn lt-btn-primary lt-btn-sm">
                      <Clapperboard size={12} strokeWidth={2} /> {t("确认生成视频")}
                    </button>
                  </div>
                </div>
              </div>
            ) : null}

            {bankHit && bankHit.text === pendingProblemText ? (
              <div className="mx-5 mt-3 rounded-xl border border-[rgba(225,91,56,0.35)] bg-[rgba(225,91,56,0.06)] px-3 py-2.5">
                <p className="text-[11.5px] font-semibold text-[var(--lt-ink)]">
                  {t("题库已有同题视频课件，无需重新生成")}
                </p>
                <p className="mt-0.5 line-clamp-2 text-[11px] text-[var(--lt-muted)]">
                  {[
                    bankHit.subject ? subjectLabel(bankHit.subject, t) : "",
                    bankHit.title,
                    bankHit.durationS ? `${bankHit.durationS}s` : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <button type="button" onClick={openBankLesson} className="lt-btn lt-btn-primary lt-btn-sm">
                    <Play size={11} strokeWidth={2.2} /> {t("直接观看同题课件")}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setBankHit(null);
                      setPreview(null);
                    }}
                    className="lt-btn lt-btn-soft lt-btn-sm"
                  >
                    {t("修改题目")}
                  </button>
                </div>
              </div>
            ) : null}

            {builtinHit && builtinHit.text === pendingProblemText ? (
              <div className="mx-5 mt-3 rounded-xl border border-[rgba(225,91,56,0.35)] bg-[rgba(225,91,56,0.06)] px-3 py-2.5">
                <p className="text-[11.5px] font-semibold">
                  {t("This problem has a related knowledge lesson. Which one do you want?")}
                </p>
                {builtinHit.title ? (
                  <p className="mt-0.5 line-clamp-2 text-[11px] text-[var(--lt-muted)]">{builtinHit.title}</p>
                ) : null}
                <div className="mt-2 flex flex-wrap gap-2">
                  <button type="button" onClick={openBuiltinLesson} className="lt-btn lt-btn-soft lt-btn-sm">
                    <Play size={11} strokeWidth={2.2} /> {t("Watch the knowledge lesson")}
                  </button>
                  <button
                    type="button"
                    onClick={() => gotoChatGenerate(builtinHit.text)}
                    className="lt-btn lt-btn-primary lt-btn-sm"
                  >
                    <Clapperboard size={12} strokeWidth={2} /> {t("Make a lesson for this problem")}
                  </button>
                </div>
              </div>
            ) : null}

            <div className="mx-5 mt-3 rounded-xl bg-[rgba(221,154,46,0.08)] px-3 py-2 text-[10.5px] leading-relaxed text-[#8a6a24]">
              {t('Generation usually takes 1–3 minutes and shows progress on the chat page. Come back here to watch the result.')}
            </div>

            <input
              ref={qFileRef}
              type="file"
              accept="image/*"
              hidden
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) void onQFile(file);
              }}
            />

            <div className="mt-4 flex items-center justify-end gap-2 border-t border-[var(--lt-line)] px-5 py-3.5">
              <button type="button" onClick={closeDialog} className="lt-btn lt-btn-ghost">{t("Cancel")}</button>
              <button
                type="button"
                disabled={(tab === "mistake" ? !picked : !custom.trim()) || previewBusy}
                onClick={() => void startPreview()}
                className="lt-btn lt-btn-primary"
              >
                {previewBusy ? <Loader2 size={13} className="animate-spin" /> : <Clapperboard size={13} strokeWidth={2} />}
                {previewBusy
                  ? t("正在准备预览…")
                  : preview && preview.text === pendingProblemText
                    ? t("重新预览")
                    : t("Preview before generating")}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      <PhotoCropDialog
        open={Boolean(qCropSrc)}
        src={qCropSrc}
        title={t("Crop the problem to explain")}
        hint={t("Include the question and its options; the video covers only this problem.")}
        onCancel={() => setQCropSrc("")}
        onConfirm={(cropped) => {
          const next = cropped || qCropSrc;
          setQImage(next);
          setQCropSrc("");
          // 确认框选后直接识别这张图，避免用户再点一次“识别题目”时又用整页。
          void recognizeQuestion(next);
        }}
      />
    </div>
  );
}

export default function TutorCoursewarePage() {
  const flags = useFeatureFlags();
  if (!flags.problemVideoLessonUi) {
    return (
      <FeatureDisabled
        title="视频讲题 / 课件入口已隐藏"
        description="当前为本地精简模式，已隐藏独立视频讲题入口；本地基于解题的视频课件生成后端能力仍保留，可通过 linkey_features.json 或环境开关随时恢复。"
      />
    );
  }
  return <TutorCoursewarePageInner />;
}
