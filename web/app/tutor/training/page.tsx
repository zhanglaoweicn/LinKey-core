"use client";
/**
 * LinkTutor · 今日训练（2026-11-17，linktutor 分支）。
 * 数据：listTrainingQueue（到期/未排期错题）→ gradeMistakeReview（review_of 推进
 * SpacedRepetitionScheduler，连对 2 次毕业）。与旧训练页同一条后端链路。
 */

import { ReviewImage } from "./ReviewImage";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowRight, Camera, Check, Clapperboard, Crop, Dumbbell, ImagePlus, Loader2, RefreshCw, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { logSeedEvent } from "@/lib/seed-log";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import KgDiagnosisCard from "@/components/knowledge/KgDiagnosisCard";
import {
  errorTagLabels,
  gradeMistakeReview,
  listMistakes,
  listTrainingQueue,
  submitMistakeRetell,
  transcribeAnswer,
  type MistakeEntry,
  type MistakeReviewVerdict,
} from "@/lib/homework-api";
import { cameraErrorMessage, openCameraStream, readCameraDeviceId } from "@/lib/camera";
import { CameraDevicePicker } from "@/components/camera/CameraDevicePicker";
import PhotoCropDialog from "@/components/camera/PhotoCropDialog";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { findLessonForQuestion, type LessonLike } from "@/lib/lesson-match";
import { toJpeg, normalizeImage } from "@/lib/tutor-image";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";

/** 把「(1)…(2)…」型大题拆成小问；不足两问返回空数组（按单题处理）。 */
function splitSubQuestions(text: string): string[] {
  const raw = (text || "").trim();
  // 小问标记常在“计算：（1）…”这种中文冒号/逗号后面；只认空白和分号会漏掉
  // 第一问，整道大题又退回一个输入框（2026-11-18 真机复现）。
  const re = /(?:^|[\s；;。：:，,、）)])\s*[（(](\d{1,2})[）)]\s*/g;
  type Mark = { num: number; idx: number; len: number };
  // 同一题号可能出现两次：一次在“（1）（2）各 4 分”的评分说明里，一次是
  // 真正的作答区。保留最后一次；评分说明后面紧跟“各/题各/共/N分”的直接跳过，
  // 否则四个小问会被拆成五个输入框。
  const byNum = new Map<number, Mark>();
  let m: RegExpExecArray | null;
  while ((m = re.exec(raw))) {
    const num = Number(m[1]);
    const start = m.index + m[0].length;
    const tail = raw.slice(start, start + 10);
    if (/^(各|题各|共|分|\d+\s*分)/.test(tail)) continue;
    byNum.set(num, { num, idx: m.index, len: m[0].length });
  }
  const marks = [...byNum.values()].sort((a, b) => a.idx - b.idx);
  // 真正的题号从 1 开始；不在 1 起点的多半是题面里的引用，不拆。
  if (marks.length < 2 || marks[0].num !== 1) return [];
  const parts: string[] = [];
  for (let i = 0; i < marks.length; i += 1) {
    const start = marks[i].idx + marks[i].len;
    const end = i + 1 < marks.length ? marks[i + 1].idx : raw.length;
    const body = raw.slice(start, end).trim();
    if (body) parts.push(body);
  }
  return parts.length >= 2 ? parts : [];
}

export default function TutorTrainingPage() {
  const { t } = useTranslation();
  const featureFlags = useFeatureFlags();
  const searchParams = useSearchParams();
  const selectedId = searchParams.get("mistake")?.trim() || "";
  const focusParam = selectedId ? "" : (searchParams.get("kp") || "").trim();
  const sprintParam = !focusParam && searchParams.get("sprint") === "1";
  const [loading, setLoading] = useState(true);
  const [queue, setQueue] = useState<MistakeEntry[]>([]);
  const [sprintMode, setSprintMode] = useState(false);
  const [knowledgePoint, setKnowledgePoint] = useState("");
  const [idx, setIdx] = useState(0);
  const [answer, setAnswer] = useState("");
  const [partAnswers, setPartAnswers] = useState<string[]>([]);
  const [grading, setGrading] = useState(false);
  const [gradingSecs, setGradingSecs] = useState(0);
  // 已有视频课件：复习时可直接跳到讲解（2026-11-26）
  const [lessons, setLessons] = useState<LessonLike[]>([]);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [verdict, setVerdict] = useState<MistakeReviewVerdict | null>(null);
  const [usedHint, setUsedHint] = useState(false);
  const [showHint, setShowHint] = useState(false);
  const [retellBusy, setRetellBusy] = useState(false);
  const [retellError, setRetellError] = useState("");
  const [stats, setStats] = useState({ total: 0, correct: 0, graduated: 0 });
  const [answered, setAnswered] = useState(0);
  const [skipped, setSkipped] = useState(0);
  const [switching, setSwitching] = useState(false);
  const [photoNote, setPhotoNote] = useState("");
  const submittingRef = useRef(false);
  const switchingRef = useRef(false);
  // 手写作答拍照
  const [photoOpen, setPhotoOpen] = useState(false);
  const [cropSrc, setCropSrc] = useState("");
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraError, setCameraError] = useState("");
  const [cameraStarting, setCameraStarting] = useState(false);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState("");
  const [preview, setPreview] = useState("");
  const [photoBusy, setPhotoBusy] = useState(false);
  const [photoError, setPhotoError] = useState("");
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setLoadError("");
    setVerdict(null);
    setAnswer("");
    setPartAnswers([]);
    setPhotoNote("");
    setError("");
    setKnowledgePoint(focusParam);
    setSprintMode(sprintParam);
    const queueRequest = selectedId
      ? listMistakes().then(items => {
          const selected = items.find(item => item.id === selectedId && item.status === "active");
          if (!selected) throw new Error("这道错题已移除或已完成订正，请返回错题本。");
          return [selected];
        })
      : listTrainingQueue(undefined, focusParam);
    queueRequest
      .then((due) => {
        if (!alive) return;
        // 10 分钟冲刺只取队列前 3 道（后端已按掌握度从低到高排）。
        const tasks = sprintParam ? due.slice(0, 3) : due;
        setQueue(tasks);
        setIdx(0);
        setAnswered(0);
        setSkipped(0);
        setStats({ total: tasks.length, correct: 0, graduated: 0 });
      })
      // 旧实现把失败吞成空队列：后端没起来时会显示“今晚训练收工了”。
      .catch(() => {
        if (alive) setLoadError("训练加载失败，请稍后重试；一直失败就重启一下 LinKey。");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [reloadKey, focusParam, sprintParam, selectedId]);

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

  const current = queue[idx];
  const currentLessonTurn = useMemo(() => {
    if (!current) return null;
    // 直连优先：错题已对齐 card_id 且该卡有内置知识点微课时可直接看；
    // 未命中再按题干相似度回退用户生成的题目课件（与错题本一致）。
    const cardId = String(current.card_id || "");
    if (cardId && lessons.some((l) => l.turn_id === `builtin_${cardId}`)) {
      return `builtin_${cardId}`;
    }
    return current.question_text
      ? findLessonForQuestion(current.question_text, lessons)
      : null;
  }, [current, lessons]);
  const options = current?.options ?? {};
  const hasOptions = Object.keys(options).length > 0;
  const parts = useMemo(() => splitSubQuestions(current?.question_text || ""), [current?.question_text]);
  const isMultiPart = !hasOptions && parts.length >= 2;

  useEffect(() => {
    setPartAnswers(parts.map(() => ""));
    setUsedHint(false);
    setShowHint(false);
    setRetellError("");
  }, [current?.id, parts.length]);

  const hintText = useMemo(() => {
    if (!current) return "";
    const analysis = String(current.mistake_analysis || "").trim();
    if (analysis) return analysis;
    const tag = String(current.error_tags?.[0] || "");
    const byTag: Record<string, string> = {
      concept_confusion: "先举一个符合定义的例子，再说一个反例；看看题目用的是哪一个条件。",
      misread: "逐句圈出已知条件和问题，确认有没有漏看、看反。",
      reasoning_break: "从要求的结果往前推一步：这一步还缺什么？",
      modeling_failure: "把文字条件翻译成图或式子，检查比例和关系有没有画反。",
      calculation: "只检查容易算错的那一行：运算顺序、符号和单位。",
      expression_gap: "把结论和依据分开写，再合上答案讲一遍。",
      memory_decay: "先把要点分成两三组，回想每组的关键词，再试一次。",
      transfer_difficulty: "比一比这道题和上次那道题：哪些条件变了，哪些方法还成立？",
      hint_dependency: "先自己写出第一步，再对照之前的提示，不要直接看答案。",
      prerequisite_gap: "先找出这道题依赖的前置知识，确认那一步是否已经会了。",
      pretend_understand: "合上答案，用自己的话讲一遍关键步骤，讲不出的地方就是卡点。",
      attention_start: "先只做最容易的第一步，做完再决定下一步。",
    };
    return byTag[tag] || "先圈出题目问什么和已知条件，再想想第一步该做什么。";
  }, [current]);

  // 批改要等模型（选择题也可能十几秒），把等待时间显示出来，别让孩子以为点空了。
  useEffect(() => {
    if (!grading) {
      setGradingSecs(0);
      return;
    }
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      setGradingSecs(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [grading]);

  const composedAnswer = isMultiPart
    ? parts.map((_, i) => `（${i + 1}）${(partAnswers[i] || "").trim() || "（未作答）"}`).join(String.fromCharCode(10))
    : answer.trim();
  const canSubmit = isMultiPart ? partAnswers.some((a) => a.trim()) : Boolean(answer.trim());

  const submit = useCallback(
    async (value?: string) => {
      // 选项是“点一下就交”，连点两个选项/回车连按会各发一次 review_of；
      // 后端虽有到期闸门，前端也不该把两次判分都发出去。
      if (!current || submittingRef.current || switching) return;
      if (value === undefined && !canSubmit) return;
      const text = (value ?? (isMultiPart ? composedAnswer : answer)).trim();
      if (!text) return;
      submittingRef.current = true;
      const started = Date.now();
      logSeedEvent("training.submit.start", { subject: current.subject || "", multiPart: isMultiPart });
      setGrading(true);
      setError("");
      try {
        const v = await gradeMistakeReview({
          question_text: current.question_text,
          question_latex: current.question_latex,
          child_answer: text,
          review_of: current.id,
          subject: current.subject,
          hinted: usedHint,
          hints_level: usedHint ? 1 : 0,
        });
        if (!v.ok) {
          logSeedEvent("training.submit.error", { ms: Date.now() - started, message: (v.error || "").slice(0, 60) });
          setError(v.error || "批改失败，请重试");
          return;
        }
        logSeedEvent("training.submit", {
          ms: Date.now() - started,
          correct: v.correct === true,
          needsReview: Boolean(v.needs_review),
          mastered: Boolean(v.mastered),
        });
        setVerdict(v);
        // 侧栏“今日训练”徽标立即跟着到期数变化，不等换页。
        window.dispatchEvent(new Event("linkey-mistakes-changed"));
        setStats((s) => ({
          total: s.total,
          correct: s.correct + (v.correct === true ? 1 : 0),
          graduated: s.graduated + (v.mastered ? 1 : 0),
        }));
      } catch {
        logSeedEvent("training.submit.error", { ms: Date.now() - started, message: "exception" });
        setError("网络异常，请重试");
      } finally {
        submittingRef.current = false;
        setGrading(false);
      }
    },
    [answer, canSubmit, composedAnswer, current, isMultiPart, switching, usedHint],
  );

  const saveRetell = async (passed: boolean) => {
    if (!current || retellBusy) return;
    setRetellBusy(true);
    setRetellError("");
    try {
      const r = await submitMistakeRetell({ mistake_id: current.id, passed });
      if (!r.ok) {
        setRetellError(r.error || "复述记录失败，请重试");
        return;
      }
      setVerdict((prev) => (prev ? { ...prev, ...r } : prev));
      if (r.mastered && !verdict?.mastered) {
        setStats((s) => ({ ...s, graduated: s.graduated + 1 }));
      }
      window.dispatchEvent(new Event("linkey-mistakes-changed"));
    } catch {
      setRetellError("网络异常，稍后再试");
    } finally {
      setRetellBusy(false);
    }
  };

  const next = async () => {
    if (!current || switchingRef.current) return;
    switchingRef.current = true;
    const oldIdx = idx;
    setSwitching(true);
    setVerdict(null);
    setAnswer("");
    setPartAnswers([]);
    setPhotoNote("");
    setError("");
    setAnswered((n) => n + 1);
    logSeedEvent("training.next", { index: oldIdx, queue: queue.length });
    // 复习结果已推进调度：当前题会从新队列消失。不能直接更换 queue 再用
    // 旧下标——题会整体前移，既可能跳过下一题，也会让“第 N 题/总数”倒退。
    // 保留本次训练的稳定队列，只把指针移到“仍在待练集合里”的下一题。
    try {
      const fresh = await listTrainingQueue(undefined, knowledgePoint);
      const freshIds = new Set(fresh.map((m) => m.id));
      let nextIdx = oldIdx + 1;
      while (nextIdx < queue.length && !freshIds.has(queue[nextIdx].id)) nextIdx += 1;
      setIdx(nextIdx);
    } catch {
      // 拉队列失败时按本地顺序继续；不要停在刚答完的题上。
      setIdx(oldIdx + 1);
      setError("暂时连不上，先按本地进度继续。");
    } finally {
      switchingRef.current = false;
      setSwitching(false);
    }
  };

  /** 批改被拒（题已毕业/待确认/网络断）时不要把人锁死在这道题上。 */
  const skip = () => {
    if (switchingRef.current) return;
    setVerdict(null);
    setAnswer("");
    setPartAnswers([]);
    setPhotoNote("");
    setError("");
    setSkipped((n) => n + 1);
    setIdx((i) => Math.min(i + 1, queue.length));
  };

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach((tr) => tr.stop());
    streamRef.current = null;
    setCameraOn(false);
  }, []);

  useEffect(() => () => stopCamera(), [stopCamera]);

  const openPhoto = () => {
    if (switching || grading) return;
    setPhotoOpen(true);
    setPreview("");
    setPhotoError("");
    setCameraError("");
  };

  const closePhoto = () => {
    stopCamera();
    setPhotoOpen(false);
    setPreview("");
    setPhotoError("");
    setCameraError("");
  };

  const openCamera = async (preferredId?: string) => {
    setCameraError("");
    setPreview("");
    setCameraStarting(true);
    try {
      const result = await openCameraStream(preferredId ?? readCameraDeviceId());
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = result.stream;
      setDevices(result.devices);
      setDeviceId(result.deviceId);
      setCameraOn(true);
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = result.stream;
          void videoRef.current.play();
        }
      }, 50);
    } catch (err) {
      setCameraError(cameraErrorMessage(err, "没有可用的摄像头，请改用上传照片。"));
    } finally {
      setCameraStarting(false);
    }
  };

  const snap = () => {
    const video = videoRef.current;
    if (!video) return;
    const w = video.videoWidth;
    const h = video.videoHeight;
    if (!w || !h) {
      setCameraError("相机还没准备好，稍等一下再拍。");
      return;
    }
    setCameraError("");
    setPreview(toJpeg(video, w, h));
    stopCamera();
  };

  const onUpload = async (file: File) => {
    if (!file.type.startsWith("image/")) return;
    setPhotoError("");
    try {
      const dataUrl = await normalizeImage(file);
      stopCamera();
      setPreview(dataUrl);
    } catch (err) {
      setPhotoError(
        err instanceof Error && err.message === "too large"
          ? "照片超过 30MB，请压缩后再试。"
          : "这张图片无法读取（例如 HEIC），请换成 JPG / PNG。",
      );
    }
  };

  const recognize = async () => {
    if (!preview || !current || photoBusy) return;
    setPhotoBusy(true);
    setPhotoError("");
    try {
      const res = await transcribeAnswer({
        imageDataUrl: preview,
        questionText: current.question_text,
      });
      if (!res.ok) {
        setPhotoError(res.error || "识别失败，请重拍");
        return;
      }
      const text = (res.answerText || "").trim();
      if (!text) {
        setPhotoError("没有识别到作答，请确认照片里能看清手写内容");
        return;
      }
      if (isMultiPart) {
        const parsed = splitSubQuestions(text);
        if (parsed.length >= 2) {
          setPartAnswers(parts.map((_, i) => parsed[i] || ""));
          setPhotoNote(`已识别 ${parsed.length} 个小问的作答，请核对后再提交。`);
        } else {
          const next = parts.map(() => "");
          next[0] = text;
          setPartAnswers(next);
          setPhotoNote("已识别作答，但没分清小问；先放在第 1 问，请手动调整后再提交。");
        }
      } else {
        setAnswer(text);
        setPhotoNote("已识别作答，请核对后再提交。");
      }
      closePhoto();
    } catch {
      setPhotoError("识别失败，请重试");
    } finally {
      setPhotoBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
        <Loader2 size={16} className="animate-spin" /> 正在准备今日训练…
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <span className="lt-empty-icon"><Dumbbell size={22} /></span>
          <div className="text-[14px] font-semibold">训练队列暂时打不开</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">{loadError}</p>
          <div className="mt-1 flex gap-2">
            <button type="button" onClick={() => setReloadKey((n) => n + 1)} className="lt-btn lt-btn-primary lt-btn-sm">
              重试
            </button>
            <Link href="/tutor" className="lt-btn lt-btn-soft lt-btn-sm">回今日</Link>
          </div>
        </div>
      </div>
    );
  }

  if (queue.length === 0 || idx >= queue.length) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-card w-full max-w-[520px] p-8 text-center">
          <span className="mx-auto grid h-16 w-16 place-items-center rounded-2xl bg-[rgba(79,143,74,0.12)] text-[var(--lt-green)]">
            <Check size={28} strokeWidth={2.2} />
          </span>
          <h1 className="lt-h1 mt-4">
            {answered === 0
              ? skipped ? "这次先练到这里" : "今天没有到期的题"
              : knowledgePoint
              ? "专项训练完成"
              : sprintMode && answered > 0
                ? "10 分钟冲刺完成"
                : "这次训练完成了"}
          </h1>
          <p className="lt-sub">
            {answered > 0
              ? `完成 ${answered} 题 · 答对 ${stats.correct} 题 · 已过关 ${stats.graduated} 题${skipped ? ` · 跳过 ${skipped} 题` : ""}`
              : skipped > 0
                ? `这次跳过 ${skipped} 题，之后还会再练。`
                : knowledgePoint
                  ? "这个薄弱点今天没有要复习的题；可以回薄弱点页看分析。"
                  : "今天没有要复习的错题，明天再来。"}
          </p>
          <div className="mt-5 flex flex-wrap justify-center gap-2">
            {knowledgePoint ? (
              <>
                <Link
                  href={`/tutor/boost?kp=${encodeURIComponent(knowledgePoint)}`}
                  className="lt-btn lt-btn-primary"
                >
                  回到薄弱点
                </Link>
                <Link href="/tutor" className="lt-btn lt-btn-soft">返回今日</Link>
              </>
            ) : sprintMode ? (
              <>
                <a href="/tutor/training" className="lt-btn lt-btn-primary">继续完整训练</a>
                <Link href="/tutor" className="lt-btn lt-btn-soft">返回今日</Link>
              </>
            ) : (
              <>
                <Link href="/tutor" className="lt-btn lt-btn-primary">返回今日</Link>
                <Link href="/tutor/mistakes" className="lt-btn lt-btn-soft">看看错题本</Link>
              </>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="lt-page lt-page-narrow lt-scroll">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="lt-eyebrow">
            {knowledgePoint
              ? `薄弱点提升 · ${knowledgePoint}`
              : sprintMode
                ? "10 分钟冲刺"
                : "今日训练"}
          </p>
          <h1 className="lt-h1 mt-1">第 {idx + 1} 题 <span className="text-[16px] font-medium text-[var(--lt-muted)]">/ {queue.length}</span></h1>
          <p className="lt-sub">
            {knowledgePoint
              ? "自己连续答对两次，再讲一遍思路。复述通过后，回薄弱点页看看进步。"
              : sprintMode
                ? `先拿 ${queue.length} 道最该练的，约 10 分钟；做完可以继续完整训练。`
                : "自己连续答对两次，再用自己的话讲清楚思路，就完成了这道题的订正。"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!knowledgePoint && sprintMode ? (
            <a href="/tutor/training" className="lt-link">完整训练 →</a>
          ) : null}
          <div className="lt-chip lt-chip-lg" data-tone="indigo">
            <Dumbbell size={12} /> {knowledgePoint
              ? `专项 · ${queue.length} 题`
              : sprintMode
                ? `10 分钟 · ${queue.length} 道最该练`
                : selectedId ? "练习这道错题" : "今天要把该复习的错题过一遍"}
          </div>
        </div>
      </header>

      <div className="lt-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((idx / Math.max(1, queue.length)) * 100)} aria-label="训练进度">
        <i style={{ width: `${(idx / Math.max(1, queue.length)) * 100}%` }} />
      </div>

      <section className="lt-card lt-train-card">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="lt-chip" data-tone={current.subject === "math" ? "coral" : "neutral"}>{t(`subject.${current.subject}`)}</span>
          {current.needs_review ? (
            <span className="lt-chip" data-tone="amber">这次没判准 · 先当错题练</span>
          ) : null}
          {current.structure_title ? <span className="lt-chip" data-tone="indigo">{current.structure_title}</span> : null}
          {featureFlags.problemVideoLessonUi && currentLessonTurn ? (
            <Link
              href={`/tutor/courseware/player?turn=${encodeURIComponent(currentLessonTurn)}`}
              className="lt-chip inline-flex items-center gap-1"
              data-tone="teal"
              title="这道题已有视频讲解，可以直接看这一段"
            >
              <Clapperboard size={11} /> 视频讲解
            </Link>
          ) : null}
          {current.error_tags?.length ? <span className="lt-chip" data-tone="amber">上次错在：{errorTagLabels([current.error_tags[0]], t, " · ")}</span> : null}
        </div>
        <div className="mt-4 text-[15.5px] leading-[1.9]">
          <RichInlineMarkdown content={current.question_latex || current.question_text} />
          <ReviewImage key={current.id} item={current} />
        </div>

        {!verdict ? (
          <div className="mt-3">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setShowHint(true);
                  setUsedHint(true);
                }}
                disabled={grading || switching}
                className="lt-btn lt-btn-soft lt-btn-sm"
              >
                给个提示
              </button>
              {usedHint ? (
                <span className="text-[10.5px] text-[var(--lt-muted)]">这一轮用过提示，不计独立答对</span>
              ) : null}
            </div>
            {showHint ? (
              <p className="mt-2 rounded-xl border border-[rgba(221,154,46,0.3)] bg-[rgba(221,154,46,0.08)] px-3 py-2 text-[12px] leading-relaxed text-[var(--lt-ink-2)]">
                提示：{hintText}
              </p>
            ) : null}
          </div>
        ) : null}

        {hasOptions ? (
          <>
          <div className="mt-5 grid grid-cols-1 gap-2 sm:grid-cols-2">
            {Object.entries(options).map(([k, v]) => (
              <button
                key={k}
                type="button"
                disabled={grading || switching || Boolean(verdict)}
                data-selected={answer === k ? "true" : undefined}
                onClick={() => {
                  setAnswer(k);
                  void submit(k);
                }}
                className="lt-option"
              >
                <span className="lt-option-key">{k}</span>
                <span className="min-w-0 flex-1"><RichInlineMarkdown content={v} /></span>
              </button>
            ))}
          </div>
          {grading ? (
            <p className="lt-option-pending mt-2.5">
              <Loader2 size={12} className="animate-spin" />
              已选 {answer}，正在批改
              {gradingSecs >= 1 ? ` · ${gradingSecs} 秒` : "…"}
              <span className="text-[var(--lt-muted)]">（批改需要几秒到几十秒）</span>
            </p>
          ) : null}
          </>
        ) : isMultiPart ? (
          <div className="mt-5 space-y-2.5">
            <p className="text-[11px] text-[var(--lt-muted)]">
              这道题有 {parts.length} 个小问，请分别作答；可只填会的小问。
            </p>
            {parts.map((_, i) => (
              <div key={i} className="flex items-start gap-2.5">
                <span className="lt-serial mt-1.5 !h-6 !min-w-6 !text-[12px]">{i + 1}</span>
                <div className="min-w-0 flex-1">
                  <textarea data-voice="off"
                    value={partAnswers[i] || ""}
                    onChange={(e) =>
                      setPartAnswers((prev) => {
                        const next = [...prev];
                        next[i] = e.target.value;
                        return next;
                      })
                    }
                    disabled={grading || switching || Boolean(verdict)}
                    rows={2}
                    placeholder={`第 ${i + 1} 小问的答案`}
                    className="min-h-[48px] w-full resize-y rounded-xl border border-[var(--lt-line)] bg-white px-3 py-2 text-[13px] leading-relaxed outline-none focus:border-[var(--lt-coral)] disabled:opacity-60"
                  />
                  <TutorInputAssist
                    className="mt-1.5"
                    compact
                    disabled={grading || switching || Boolean(verdict)}
                    onText={(text) =>
                      setPartAnswers((prev) => {
                        const next = [...prev];
                        next[i] = `${next[i] || ""}${next[i] ? "\n" : ""}${text}`;
                        return next;
                      })
                    }
                  />
                </div>
              </div>
            ))}
            <div className="flex justify-end">
              <button
                type="button"
                disabled={grading || switching || !canSubmit || Boolean(verdict)}
                onClick={() => void submit()}
                className="lt-btn lt-btn-primary !h-10 px-5 disabled:opacity-45"
              >
                {grading ? "批改中…" : "提交全部小问"}
              </button>
            </div>
          </div>
        ) : (
          <div className="mt-5 space-y-1.5">
            <div className="flex gap-2">
              <input data-voice="off"
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !(e.nativeEvent as KeyboardEvent).isComposing) {
                    void submit();
                  }
                }}
                disabled={grading || switching || Boolean(verdict)}
                placeholder="写下你的答案"
                aria-label="写下你的答案"
                className="h-11 flex-1 rounded-xl border border-[var(--lt-line)] bg-white px-3.5 text-[13px] outline-none focus:border-[var(--lt-coral)] disabled:opacity-60"
              />
              <button
                type="button"
                disabled={grading || switching || !canSubmit || Boolean(verdict)}
                onClick={() => void submit()}
                className="lt-btn lt-btn-primary !h-11 px-5 disabled:opacity-45"
              >
                {grading ? "批改中…" : "提交"}
              </button>
            </div>
            <TutorInputAssist
              compact
              disabled={grading || switching || Boolean(verdict)}
              onText={(text) => setAnswer((prev) => `${prev}${prev ? " " : ""}${text}`)}
            />
          </div>
        )}

        {!hasOptions && !verdict ? (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button type="button" onClick={openPhoto} disabled={switching} className="lt-btn lt-btn-soft lt-btn-sm">
              <Camera size={13} strokeWidth={1.9} />
              手写作答 · 拍照批改
            </button>
            <span className="text-[10.5px] text-[var(--lt-muted)]">
              在纸上写好后拍下来，识别结果会填入输入框，可修改后再提交
            </span>
          </div>
        ) : null}
        {!verdict ? (
          <button
            type="button"
            onClick={skip}
            disabled={switching}
            className="mt-2 text-[11.5px] text-[var(--lt-muted)] underline-offset-2 hover:text-[var(--foreground)] hover:underline disabled:opacity-50"
          >
            {t("Not sure — skip for now")}
          </button>
        ) : null}
        {photoNote ? (
          <p className="mt-2 rounded-xl bg-[rgba(47,138,119,0.08)] px-3 py-2 text-[11.5px] leading-relaxed text-[var(--lt-teal)]">
            {photoNote}
          </p>
        ) : null}

        {error ? (
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <p className="text-[12px] text-[var(--red)]">{error}</p>
            {!verdict && !error.startsWith("暂时连不上") ? (
              <button type="button" onClick={skip} className="lt-btn lt-btn-ghost lt-btn-sm">
                跳过这题
              </button>
            ) : null}
          </div>
        ) : null}

        {verdict ? (
          <div
            className="lt-verdict mt-4 text-[12.5px] leading-relaxed"
            data-kind={verdict.correct === true ? "ok" : verdict.correct === false ? "bad" : "unknown"}
          >
            <div className="flex items-center gap-1.5 text-[13px] font-semibold">
              {verdict.correct === true ? (
                <>
                  <Check size={15} className="text-[var(--lt-green)]" /> 答对了
                  {verdict.correction_status === "corrected"
                    ? " · 已订正"
                    : verdict.mastered
                      ? " · 这题过关了"
                      : verdict.independent_streak
                        ? ` · 独立答对 ${verdict.independent_streak}/2${verdict.retell_passed ? " · 复述通过" : " · 待复述"}`
                        : verdict.master_streak
                          ? ` · 连对 ${verdict.master_streak}/2`
                          : ""}
                </>
              ) : verdict.correct === false ? (
                <>
                  <X size={15} className="text-[var(--lt-coral)]" /> 不对
                </>
              ) : (
                "这次没判准，等家长确认"
              )}
            </div>
            {verdict.explanation ? (
              <div className="mt-1.5 text-[var(--lt-ink-2)]">
                <RichInlineMarkdown content={verdict.explanation} />
              </div>
            ) : null}
            {verdict.partial_score ? (
              <div className="mt-2 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px] font-medium">
                  <span>按步骤采分：{verdict.partial_score.awarded}/{verdict.partial_score.total}</span>
                  <span className="text-[var(--lt-muted)]">得分率 {Math.round((verdict.partial_score.ratio || 0) * 100)}%</span>
                </div>
                {(verdict.step_scores ?? []).length ? (
                  <div className="mt-1.5 space-y-1">
                    {(verdict.step_scores ?? []).map((step, index) => (
                      <div key={step.id || index} className="flex flex-wrap gap-x-2 text-[11px] leading-relaxed">
                        <span className="font-medium">{step.id || `s${index + 1}`}：{step.awarded ?? 0}/{step.max ?? 0}</span>
                        <span className="text-[var(--lt-muted)]">{step.status || ""}</span>
                        {step.evidence ? <span className="text-[var(--lt-ink-2)]">{step.evidence}</span> : null}
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            ) : null}
            {verdict.correct !== true && verdict.diagnosis ? (
              <KgDiagnosisCard diagnosis={verdict.diagnosis} compact />
            ) : null}
            {verdict.correct === true &&
            verdict.correction_status !== "corrected" &&
            (verdict.independent_streak || 0) >= 1 &&
            !verdict.retell_passed ? (
              <div className="mt-3 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
                <p className="text-[12px] font-medium">合上答案，用自己的话讲一遍做法和依据。</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={retellBusy}
                    onClick={() => void saveRetell(true)}
                    className="lt-btn lt-btn-primary lt-btn-sm"
                  >
                    {retellBusy ? <Loader2 size={12} className="animate-spin" /> : null}
                    讲清了
                  </button>
                  <button
                    type="button"
                    disabled={retellBusy}
                    onClick={() => void saveRetell(false)}
                    className="lt-btn lt-btn-soft lt-btn-sm"
                  >
                    还没讲清
                  </button>
                </div>
                {retellError ? <p className="mt-2 text-[11.5px] text-[#b23a2c]">{retellError}</p> : null}
              </div>
            ) : null}
            {verdict.correct === true &&
            verdict.correction_status !== "corrected" &&
            verdict.retell_passed ? (
              <p className="mt-2 text-[11.5px] text-[var(--lt-teal)]">
                复述已通过；再独立答对一次就完成订正。
              </p>
            ) : null}
            {verdict.correct === false && current ? (
              <Link
                href={`/tutor/mistakes?practice=${encodeURIComponent(current.id)}`}
                className="lt-btn lt-btn-soft lt-btn-sm mt-3 mr-2"
              >
                错了练同类：3 道相似题
              </Link>
            ) : null}
            <button
              type="button"
              onClick={() => void next()}
              disabled={switching}
              className="lt-btn lt-btn-primary lt-btn-sm mt-3"
            >
              {switching ? "正在取下一题…" : "下一题"} <ArrowRight size={12} />
            </button>
          </div>
        ) : null}
      </section>

      {photoOpen ? (
        <div
          className="lt-dialog-backdrop fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label="手写作答"
        >
          <div className="lt-card w-full max-w-[600px] overflow-hidden">
            <div className="flex items-start gap-3 px-5 pt-5">
              <span className="grid h-9 w-9 flex-none place-items-center rounded-xl bg-[rgba(225,91,56,0.12)] text-[var(--lt-coral)]">
                <Camera size={17} strokeWidth={1.9} />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="text-[16px] font-semibold">手写作答 · 拍照批改</h2>
                <p className="mt-0.5 text-[11.5px] text-[var(--lt-muted)]">只识别你在纸上写的答案，不会替你解题；识别结果可修改后再提交。</p>
              </div>
              <button
                type="button"
                aria-label="关闭"
                onClick={closePhoto}
                disabled={photoBusy}
                className="grid h-7 w-7 place-items-center rounded-md text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)] disabled:opacity-40"
              >
                <X size={14} />
              </button>
            </div>

            <div className="px-5 pb-4 pt-4">
              {preview ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={preview} alt="手写作答照片" className="max-h-[46vh] w-full rounded-xl border border-[var(--lt-line)] bg-white object-contain" />
              ) : cameraOn ? (
                // eslint-disable-next-line jsx-a11y/media-has-caption
                <video ref={videoRef} className="max-h-[46vh] w-full rounded-xl bg-black object-contain" muted playsInline />
              ) : (
                <div className="grid gap-2.5 sm:grid-cols-2">
                  <button type="button" onClick={() => void openCamera()} className="lt-action-tile lt-tone-coral text-left">
                    <Camera size={18} strokeWidth={1.9} />
                    <span className="lt-action-tile-title">打开相机</span>
                    <span className="lt-action-tile-sub">高拍仪 / 摄像头对准作答</span>
                  </button>
                  <button type="button" onClick={() => fileRef.current?.click()} className="lt-action-tile lt-tone-teal text-left">
                    <ImagePlus size={18} strokeWidth={1.9} />
                    <span className="lt-action-tile-title">上传照片</span>
                    <span className="lt-action-tile-sub">已经拍好的作答照片</span>
                  </button>
                </div>
              )}

              <div className="mt-3 flex flex-wrap items-center gap-2">
                {cameraOn ? (
                  <>
                    <CameraDevicePicker
                      devices={devices}
                      deviceId={deviceId}
                      starting={cameraStarting}
                      onChange={(id) => {
                        setDeviceId(id);
                        void openCamera(id);
                      }}
                    />
                    <button type="button" onClick={snap} className="lt-btn lt-btn-primary">
                      <Camera size={13} strokeWidth={2} />
                      拍下这一页
                    </button>
                  </>
                ) : null}
                {preview ? (
                  <>
                    <button
                      type="button"
                      onClick={() => setCropSrc(preview)}
                      disabled={photoBusy}
                      className="lt-btn lt-btn-soft"
                    >
                      <Crop size={13} strokeWidth={2} />
                      框选答案区域
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        if (photoBusy) return;
                        stopCamera();
                        setPreview("");
                        setPhotoError("");
                      }}
                      disabled={photoBusy}
                      className="lt-btn lt-btn-soft"
                    >
                      <RefreshCw size={13} strokeWidth={2} />
                      重新选择
                    </button>
                    <button
                      type="button"
                      onClick={() => void recognize()}
                      disabled={photoBusy}
                      className="lt-btn lt-btn-primary"
                    >
                      {photoBusy ? <Loader2 size={13} className="animate-spin" /> : null}
                      {photoBusy ? "正在识别…" : "识别答案"}
                    </button>
                  </>
                ) : null}
              </div>

              {cameraError ? <p className="mt-2 text-[12px] text-[#b23a2c]">{cameraError}</p> : null}
              {photoError ? <p className="mt-2 text-[12px] text-[#b23a2c]">{photoError}</p> : null}
              <p className="mt-2 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
                写清楚最终答案和关键步骤；一道题有多个小问时，按（1）（2）分清楚拍进同一张照片。
              </p>
            </div>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) void onUpload(file);
            }}
          />
        </div>
      ) : null}

      <PhotoCropDialog
        open={Boolean(cropSrc)}
        src={cropSrc}
        title="框选你的作答区域"
        hint="只识别框里的手写内容；答案和关键步骤要一起框进来。"
        onCancel={() => setCropSrc("")}
        onConfirm={(cropped) => {
          if (cropped) setPreview(cropped);
          setCropSrc("");
        }}
      />
    </div>
  );
}
