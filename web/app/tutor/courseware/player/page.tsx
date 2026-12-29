"use client";

import {readTeaching} from "@/lib/read-teaching";
import {SyncBar} from "./SyncBar";
import { useLessonAnswers } from "@/components/video-lesson/useLessonAnswers";
import LessonRepair from "@/components/video-lesson/LessonRepair";
import LessonMp4Export from "@/components/video-lesson/LessonMp4Export";
/**
 * LinkTutor · 视频课件播放器（2026-11-26，2026-12-16 增补课程上下文）。
 *
 * Gauth 式课程播放器壳：
 * - 主播放器 + 章节缩略图；
 * - 知识点微课：右侧课程目录（章节树 + 观看进度）、下一节、本知识点题目；
 * - 题目课件：对应题目 + 解答步骤（可折叠/与章节联动）+ 知识点与关联微课；
 * - 明确的「内容由 AI 生成」标识；
 * - 章节通过 lesson.html?frame=N 跳到对应画面，播放器仍可继续播放。
 */

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  BookX,
  Clock3,
  Info,
  Loader2,
  Maximize,
  MessageCircleQuestion,
  Minimize,
  Play,
} from "lucide-react";
import { leaveLesson } from "@/lib/lesson-bridge";
import { apiFetch, apiUrl } from "@/lib/api";
import { listMistakes } from "@/lib/homework-api";
import { bestTextMatch, questionBody } from "@/lib/lesson-match";
import { scopedUrl } from "@/lib/workspace-scope";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import LessonSelfCheck from "@/components/video-lesson/LessonSelfCheck";
import LessonFeedback from "@/components/video-lesson/LessonFeedback";
import LessonOutline from "@/components/video-lesson/LessonOutline";
import LessonCheckpoints, {
  type LessonCheckpoint,
} from "@/components/video-lesson/LessonCheckpoints";
import LessonLongImageExport from "@/components/video-lesson/LessonLongImageExport";
import LessonInteractiveFigure from "@/components/video-lesson/LessonInteractiveFigure";
import {
  fetchLessonContext,
  saveLessonProgress,
  type LessonContextPayload,
  type LessonInteractiveFigure as InteractiveFigurePayload,
  type LessonProgressRecord,
  type RelatedLesson,
} from "@/lib/lesson-context-api";

interface Chapter {
  index: number;
  title: string;
  start_s: number;
  frame: number;
}

interface Citation {
  source_id?: string;
  kb_name?: string;
  title?: string;
  locator?: string;
  snippet?: string;
}

interface LessonDetail {
  ok: boolean;
  turn_id: string;
  title: string;
  question: string;
  summary: string;
  subject: string;
  duration_s: number;
  model_limits: string[];
  url: string;
  chapters: Chapter[];
  checkpoints?: LessonCheckpoint[];
  citations?: Citation[];
  interactive_figure?: InteractiveFigurePayload | null;
  ai_generated: boolean;
  builtin?: boolean;
  cloud?: boolean;
  card_id?: string;
  kp_ids?: string[];
  grade?: string;
  chapter?: string;
  question_type?: string;
  content_type?: string;
  level?: string;
  purposes?: string[];
  primary_kp?: string;
  variant_of?: string;
  lesson_version?: number;
  scene_count?: number;
  error?: string;
}

const SUBJECT_LABELS: Record<string, string> = {
  math: "数学",
  physics: "物理",
  chemistry: "化学",
  biology: "生物",
};

function chapterTitle(title: string): string {
  const first = String(title || "").split(/[，,]/)[0].trim();
  const value = first || String(title || "").trim();
  return value.length > 26 ? `${value.slice(0, 25)}…` : value;
}

function fmtTime(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function lessonFrameUrl(url: string, frame: number, review = false): string {
  if (!url) return "";
  let next = frame > 0 ? `${url}${url.includes("?") ? "&" : "?"}frame=${Math.round(frame)}` : url;
  if (review) next += `${next.includes("?") ? "&" : "?"}review=1`;
  return next;
}

function relatedHref(item: RelatedLesson): string {
  return item.has_lesson
    ? `/tutor/courseware/player?turn=${encodeURIComponent(item.turn_id)}`
    : `/tutor/kp/${encodeURIComponent(item.id)}`;
}

function PlayerInner() {
  const params = useSearchParams();
  const flags = useFeatureFlags();
  const turnId = params.get("turn") || "";
  const reviewMode = params.get("review") === "1" && flags.teacherReviewMode;
  // 云端题目课件（cloud_problem_<hash>）属于题目讲解，不是知识点微课。
  const isKnowledgeLesson =
    !turnId.startsWith("cloud_problem_") &&
    (turnId.startsWith("builtin_") || turnId.startsWith("cloud_"));
  const backHref = isKnowledgeLesson ? "/tutor/knowledge-lessons" : "/tutor/courseware";
  const backLabel = isKnowledgeLesson ? "微课" : "题目课件";
  const stepParam = Number(params.get("step") || 0);
  const { activeProfile } = useTutorProfile();
  const childId = activeProfile?.id || "default";
  const [detail, setDetail] = useState<LessonDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  // Keep the navigation target independent of live playback. Updating the
  // iframe src on a frame event would reload the video on every chapter.
  const [frame, setFrame] = useState(0);
  const [focus, setFocus] = useState<{ start: number; line: string } | null>(null);
  const [playerKey, setPlayerKey] = useState(0);
  const [detailsOpen, setDetailsOpen] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);
  // 反向入口：这段课件对应的错题（2026-11-26）
  const [mistakeId, setMistakeId] = useState("");
  // 课程上下文：目录 / 下一节 / 知识点 / 本知识点题目（2026-12-16）
  const [context, setContext] = useState<LessonContextPayload | null>(null);
  const [contextLoading, setContextLoading] = useState(false);
  const playerShellRef = useRef<HTMLDivElement>(null);
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const interactedRef = useRef(false);
  const advice = useLessonAnswers(iframeRef, reviewMode ? "" : detail?.url || "", childId, activeProfile?.grade_band);

  useEffect(() => {
    if (!reviewMode || !turnId) return;
    const storageKey = `lk-review:${turnId}`;
    const sendInit = (source: Window | null) => {
      if (!source) return;
      let comments: unknown = [];
      try {
        const raw = window.localStorage.getItem(storageKey);
        const parsed = raw ? JSON.parse(raw) : [];
        if (Array.isArray(parsed)) comments = parsed;
      } catch {
        comments = [];
      }
      source.postMessage({ type: "lk-review:init", lessonId: turnId, comments }, "*");
    };
    const onMessage = (event: MessageEvent) => {
      const frameWindow = iframeRef.current?.contentWindow;
      if (!frameWindow || event.source !== frameWindow) return;
      const data = event.data as
        | { type?: string; lessonId?: string; comments?: unknown }
        | null;
      if (!data || typeof data !== "object") return;
      if (data.type === "lk-review:hello") {
        sendInit(frameWindow);
        return;
      }
      if (data.type === "lk-review:save" && Array.isArray(data.comments)) {
        try {
          window.localStorage.setItem(storageKey, JSON.stringify(data.comments));
        } catch {
          /* storage unavailable */
        }
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [reviewMode, turnId]);

  useEffect(() => {
    const sync = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);

  const exitFullscreen = useCallback(async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
    } catch {
      /* WebView 不支持时保持页面内播放 */
    }
  }, []);

  const toggleFullscreen = useCallback(async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await playerShellRef.current?.requestFullscreen();
      }
    } catch {
      /* WebView 不支持时保持页面内播放 */
    }
  }, []);

  const [retry,requestAgain]=useState(0);
  useEffect(() => {
    if (!turnId) {
      setError("这个课件的链接不完整。");
      setLoading(false);
      return;
    }
    let alive = true;
    setLoading(true);
    setError("");
    setDetail(null);
    setFocus(null);
    setFrame(0);
    setPlayerKey(0);
    setMistakeId("");
    const controller=new AbortController();
    readTeaching<LessonDetail>(apiUrl(`/api/homework/video-lessons/${encodeURIComponent(turnId)}`),controller.signal)
      .then((d: LessonDetail) => {
        if (!alive) return;
        if (!d?.ok) {
          setError(d?.error || "课件读取失败。");
          return;
        }
        setDetail(d);
      })
      .catch(() => {
        if (alive) setError("课件没能打开。请回到课件列表，重新选择这一课。");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;controller.abort();
    };
  }, [turnId,childId,retry]);

  useEffect(() => {
    if (!turnId) {
      setContext(null);
      setContextLoading(false);
      return;
    }
    let alive = true;
    setContext(null);
    setContextLoading(true);
    fetchLessonContext({ turnId, childId })
      .then((ctx) => {
        if (alive) setContext(ctx);
      })
      .finally(() => {
        if (alive) setContextLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [turnId, childId]);

  const chapters = useMemo(() => detail?.chapters ?? [], [detail?.chapters]);
  useEffect(() => {
    const receive = (event: MessageEvent) => {
      if (!iframeRef.current || event.source !== iframeRef.current.contentWindow) return;
      const data = event.data;
      if (data?.type !== "lk-lesson:focus" || !Number.isSafeInteger(data.start)) return;
      if (!chapters.some((c) => c.frame === data.start)) return;
      const line = typeof data.line === "string" ? data.line.slice(0, 320).replace(/\s+/g, " ").trim() : "";
      setFocus({ start: data.start, line });
    };
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [chapters]);

  const activeFrame = focus?.start ?? frame;
  const currentChapter = useMemo(() => {
    // Latest chapter whose frame is <= current frame. On equal frames
    // (duration_s=0 makes every chapter frame 0) keep the first chapter,
    // not the last one.
    let best: Chapter | undefined = chapters.find((chapter) => chapter.frame <= activeFrame);
    for (const chapter of chapters) {
      if (chapter.frame <= activeFrame && (!best || chapter.frame > best.frame)) best = chapter;
    }
    return best;
  }, [chapters, activeFrame]);

  const jumpTo = useCallback((chapter: Chapter) => {
    interactedRef.current = true;
    setFocus(null);
    setFrame(chapter.frame);
    setPlayerKey((n) => n + 1);
  }, []);

  // 深链 ?step=N：从答案第 N 步跳进课件第 N 段（2026-11-26 step 协议）
  useEffect(() => {
    if (!detail || !Number.isFinite(stepParam) || stepParam <= 0) return;
    const target = (detail.chapters ?? []).find((chapter) => chapter.index === stepParam);
    if (target) {
      setFocus(null);
      setFrame(target.frame);
      setPlayerKey((n) => n + 1);
    }
    // 只在课件加载完成时定位一次，之后用户自己点章节不被打断
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail]);

  useEffect(() => {
    const question = detail?.question;
    // 知识点微课不对应某道错题；题目课件按当前学习档案自己的错题本匹配。
    if (!question || isKnowledgeLesson) {
      setMistakeId("");
      return;
    }
    let alive = true;
    listMistakes(activeProfile?.id)
      .then((mistakes) => {
        if (!alive) return;
        const hit = bestTextMatch(question, mistakes, (m) => m.question_text || "");
        if (hit?.id) setMistakeId(hit.id);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [detail?.question, isKnowledgeLesson, activeProfile?.id]);

  // 观看进度（仅接触记录）：打开记一次，页面可见且点了播放后累计秒数，
  // 达到 min(45s, 60% 时长) 标记已看。掌握度仍以练习/复述证据为准。
  const applyProgressRecord = useCallback((rec: LessonProgressRecord) => {
    setContext((prev) => {
      if (!prev) return prev;
      const outline = prev.outline.map((group) => ({
        ...group,
        items: group.items.map((item) => {
          const match =
            rec.turn_id === item.turn_id &&
            (rec.turn_id.startsWith("builtin_") || rec.turn_id.startsWith("cloud_"));
          if (!match) return item;
          return {
            ...item,
            watched: true,
            completed: Boolean(rec.completed || item.completed),
          };
        }),
      }));
      const items = outline.flatMap((group) => group.items);
      return {
        ...prev,
        outline,
        progress_summary: {
          ...prev.progress_summary,
          watched: items.filter((item) => item.watched).length,
          completed: items.filter((item) => item.completed).length,
        },
        progress: rec,
      };
    });
  }, []);

  useEffect(() => {
    if (!detail) return;
    const tid = turnId;
    const cardId = detail.card_id || context?.card_id || "";
    const durationS = detail.duration_s || 0;
    const threshold = durationS > 0 ? Math.min(Math.max(durationS * 0.6, 8), 45) : 30;
    let activeSeconds = 0;
    let visibleSeconds = 0;
    let lastSent = 0;
    let stopped = false;
    let done = Boolean(
      context?.progress?.completed && context.progress.turn_id === tid,
    );
    interactedRef.current = false;

    void saveLessonProgress({
      turnId: tid,
      cardId,
      action: "open",
      durationS,
      childId,
    });

    const iframeEl = iframeRef.current;
    let boundDoc: Document | null = null;
    let crossOrigin = false;
    const markStarted = () => {
      interactedRef.current = true;
    };
    const bind = () => {
      if (!iframeEl) return;
      try {
        const doc = iframeEl.contentWindow?.document;
        if (!doc) return;
        boundDoc = doc;
        doc.addEventListener("pointerdown", markStarted, true);
        doc.addEventListener("keydown", markStarted, true);
        crossOrigin = false;
      } catch {
        crossOrigin = true;
      }
    };
    const onLoad = () => {
      bind();
      if (!boundDoc) crossOrigin = true;
    };
    bind();
    iframeEl?.addEventListener("load", onLoad);

    const timer = window.setInterval(() => {
      if (stopped || document.visibilityState !== "visible") return;
      visibleSeconds += 1;
      if (crossOrigin && visibleSeconds >= 2) interactedRef.current = true;
      if (!interactedRef.current) return;
      activeSeconds += 1;
      if (done) return;
      if (activeSeconds >= threshold) {
        done = true;
        lastSent = activeSeconds;
        void saveLessonProgress({
          turnId: tid,
          cardId,
          action: "complete",
          positionS: activeSeconds,
          durationS,
          completed: true,
          childId,
        }).then((rec) => {
          if (rec) applyProgressRecord(rec);
        });
        return;
      }
      if (activeSeconds - lastSent >= 10) {
        lastSent = activeSeconds;
        const position = activeSeconds;
        void saveLessonProgress({
          turnId: tid,
          cardId,
          action: "progress",
          positionS: position,
          durationS,
          childId,
        }).then((rec) => {
          if (rec?.completed) {
            done = true;
            applyProgressRecord(rec);
          }
        });
      }
    }, 1000);

    return () => {
      stopped = true;
      window.clearInterval(timer);
      iframeEl?.removeEventListener("load", onLoad);
      if (boundDoc) {
        boundDoc.removeEventListener("pointerdown", markStarted, true);
        boundDoc.removeEventListener("keydown", markStarted, true);
      }
      if (activeSeconds > 0 && !done) {
        void saveLessonProgress({
          turnId: tid,
          cardId,
          action: "progress",
          positionS: activeSeconds,
          durationS,
          childId,
        });
      }
    };
  }, [
    turnId,
    detail,
    childId,
    context?.card_id,
    context?.progress?.completed,
    context?.progress?.turn_id,
    applyProgressRecord,
  ]);

  const [bridgeError,bridgeFail]=useState(false);
  const askThisStep = useCallback((mode:"hint"|"draw"|"try"="hint") => {
    if (!currentChapter) return;
    const token=leaveLesson(childId,turnId,currentChapter.index,
      `我在课件《${detail?.title || "这段课"}》的第 ${currentChapter.index} 步「${chapterTitle(currentChapter.title)}」没听懂。` +
        (detail?.question ? "\n原题：" + detail.question.slice(0, 1800) : "") +
        (focus?.line ? "\n我看到的板书：" + focus.line : "") +
        (mode==="draw"?"\n请画图讲清这一步，用标注说明与上一步的关系。":mode==="try"?"\n请出一道只练这一步的变式题，先不要给答案，等我作答。":"\n请只解释这一步和上一步的联系，先给一个提示，再让我试一次。"),
    );
    if(!token){bridgeFail(true);return}
    window.location.assign(scopedUrl("/tutor/chat?lessonBridge="+token));
  }, [childId,turnId,currentChapter, detail?.title, detail?.question, focus?.line]);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
        <Loader2 size={16} className="animate-spin" /> 正在打开课件…
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
        <p className="text-[13px] text-[var(--muted-foreground)]">{error || "课件不存在。"}</p>
        {turnId && <button type="button" className="lt-btn" onClick={()=>requestAgain(n=>n+1)}>重新读取课件</button>}
        <Link href={backHref} className="lt-btn lt-btn-soft lt-btn-sm">
          返回{backLabel}
        </Link>
      </div>
    );
  }

  const breadcrumb = [
    SUBJECT_LABELS[detail.subject] || detail.subject,
    context?.kp.grade || detail.grade,
    context?.kp.chapter || detail.chapter,
  ]
    .filter(Boolean)
    .join(" · ");

  const sidebarContent = (
    <div className="space-y-4">
      {isKnowledgeLesson ? (
        context ? (
          <>
            <LessonOutline context={context} />
            <div className="border-t border-[var(--lt-line)]" />
          </>
        ) : contextLoading ? (
          <p className="flex items-center gap-1.5 text-[11.5px] text-[var(--lt-muted)]">
            <Loader2 size={12} className="animate-spin" /> 正在加载课程目录…
          </p>
        ) : null
      ) : null}
      <Details
        detail={detail}
        context={context}
        chapters={chapters}
        currentChapter={currentChapter}
        onJumpChapter={jumpTo}
        isKnowledgeLesson={isKnowledgeLesson}
      />
    </div>
  );

  return (
    <div className="flex h-full flex-col bg-[var(--lt-bg)] text-[var(--lt-ink)]">
      <header className="flex flex-none flex-wrap items-center gap-3 border-b border-[var(--lt-line)] bg-[var(--lt-surface)] px-4 py-3">
        <Link
          href={backHref}
          className="inline-flex items-center gap-1.5 text-[12px] text-[var(--lt-muted)] hover:text-[var(--lt-coral)]"
        >
          <ArrowLeft size={13} /> {backLabel}
        </Link>
        {breadcrumb ? (
          <span className="hidden max-w-[36%] truncate text-[11px] text-[var(--lt-muted)] xl:inline">
            {breadcrumb}
          </span>
        ) : null}
        <span className="min-w-0 flex-1 truncate text-[14px] font-semibold">{detail.title}</span>
        <span className="rounded-full bg-[rgba(221,154,46,0.12)] px-2 py-0.5 text-[10px] font-medium text-[#8a6a24]">
          内容由 AI 生成
        </span>
        <LessonMp4Export url={detail.url} title={detail.title} />
        <LessonLongImageExport
          lesson={{
            title: detail.title,
            question: detail.question,
            summary: detail.summary,
            subject: detail.subject,
            duration_s: detail.duration_s,
            model_limits: detail.model_limits,
          }}
          chapters={chapters}
        />
        <button
          type="button"
          onClick={() => void toggleFullscreen()}
          className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11.5px] text-[var(--lt-muted)] hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
          aria-label={isFullscreen ? "退出全屏" : "全屏播放"}
        >
          {isFullscreen ? <Minimize size={12} /> : <Maximize size={12} />}
          {isFullscreen ? "退出全屏" : "全屏"}
        </button>
        <button
          type="button"
          onClick={() => setDetailsOpen((open) => !open)}
          className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11.5px] text-[var(--lt-muted)] hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
          aria-pressed={detailsOpen}
        >
          <Info size={12} /> {detailsOpen ? "收起详情" : "详情"}
        </button>
      </header>

      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row">
        <main className="min-w-0 flex-1 p-4">
          <div className="mx-auto w-full max-w-[1100px]">
            <div
              ref={playerShellRef}
              onPointerDown={() => {
                interactedRef.current = true;
              }}
              className={`relative overflow-hidden rounded-2xl border border-[var(--lt-line)] bg-black shadow-[0_20px_50px_-30px_rgba(50,30,14,0.65)] ${
                isFullscreen ? "flex h-full items-center justify-center" : ""
              }`}
            >
              <iframe
                key={childId + ":" + playerKey}
                ref={iframeRef}
                title={detail.title}
                src={lessonFrameUrl(detail.url, frame, reviewMode)}
                className="aspect-video w-full border-0 bg-black"
                sandbox="allow-scripts allow-same-origin"
                allow="fullscreen; autoplay"
                allowFullScreen
              />
              {/* 全屏后页头被盖住，退出按钮必须放在全屏元素内部。 */}
              {isFullscreen ? (
                <button
                  type="button"
                  onClick={() => void exitFullscreen()}
                  className="absolute right-3 top-3 z-10 inline-flex items-center gap-1 rounded-full bg-black/60 px-3 py-1.5 text-[11.5px] text-white/90 backdrop-blur transition-colors hover:bg-black/80"
                  aria-label="退出全屏"
                >
                  <Minimize size={12} /> 退出全屏
                </button>
              ) : null}
            </div>

            {!reviewMode && currentChapter && <SyncBar key={childId+":"+playerKey+":"+detail.url+":"+currentChapter.index}
              chapters={chapters} current={currentChapter} line={focus?.line}
              source={()=>iframeRef.current?.contentWindow} jump={jumpTo} clear={start=>setFocus({start,line:""})}/>}
            <LessonRepair key={childId + detail.url} url={detail.url} initial={currentChapter?.index ?? 1} />
            <div className="mt-4 flex flex-wrap items-end justify-between gap-2">
              <div className="min-w-0">
                <p className="text-[11px] font-semibold tracking-[0.12em] text-[var(--lt-coral)]">
                  {isKnowledgeLesson ? "知识点微课" : "章节"}
                </p>
                <h1 className="mt-1 text-[16px] font-semibold">
                  {isKnowledgeLesson
                    ? detail.title
                    : chapterTitle(currentChapter?.title || detail.title)}
                </h1>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={()=>askThisStep()}
                  disabled={!currentChapter}
                  className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11.5px] text-[var(--lt-muted)] transition-colors hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)] disabled:opacity-45"
                >
                  <MessageCircleQuestion size={12} /> {focus?.line ? "问这行板书" : "问这一步"}
                </button>
                {currentChapter && !reviewMode && <>
                  <button className="lt-btn lt-btn-sm" type="button" onClick={()=>askThisStep("draw")}>请画这一步</button>
                  <button className="lt-btn lt-btn-sm" type="button" onClick={()=>askThisStep("try")}>练这一步</button>
                  {bridgeError&&<span role="alert">无法暂存问题，请检查本机会话存储。</span>}
                </>}
                {mistakeId ? (
                  <Link
                    href={`/tutor/mistakes?focus=${encodeURIComponent(mistakeId)}`}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11.5px] text-[var(--lt-muted)] transition-colors hover:border-[var(--lt-teal)]/45 hover:text-[var(--lt-teal)]"
                  >
                    <BookX size={12} /> 这道题在错题本
                  </Link>
                ) : null}
                <span className="inline-flex items-center gap-1 text-[11px] text-[var(--lt-muted)]">
                  <Clock3 size={12} /> 约 {Math.max(1, Math.round((detail.duration_s || 0) / 60))} 分钟
                </span>
              </div>
            </div>

            <div className="lt-scroll mt-3 flex gap-3 overflow-x-auto pb-2">
              {chapters.map((chapter) => {
                const active = currentChapter?.index === chapter.index;
                return (
                  <button
                    key={chapter.index}
                    type="button"
                    onClick={() => jumpTo(chapter)}
                    className={`w-[190px] flex-none overflow-hidden rounded-xl border bg-[var(--lt-surface)] text-left transition-colors ${
                      active
                        ? "border-[var(--lt-coral)] ring-2 ring-[rgba(225,91,56,0.12)]"
                        : "border-[var(--lt-line)] hover:border-[var(--lt-coral)]/50"
                    }`}
                  >
                    <div className="relative aspect-video overflow-hidden bg-[#ece4d6]">
                      {/* 用同一课件渲染章节首帧；缩略图只读，不抢点击。 */}
                      <iframe
                        title=""
                        aria-hidden="true"
                        tabIndex={-1}
                        loading="lazy"
                        src={lessonFrameUrl(detail.url, chapter.frame)}
                        className="pointer-events-none absolute left-0 top-0 border-0"
                        style={{
                          width: "300%",
                          height: "300%",
                          transform: "scale(0.3333)",
                          transformOrigin: "top left",
                        }}
                        sandbox="allow-scripts allow-same-origin"
                      />
                      <span className="absolute inset-0 grid place-items-center bg-black/10">
                        <span className="grid h-8 w-8 place-items-center rounded-full bg-white/90 text-[var(--lt-coral)] shadow">
                          <Play size={14} className="ml-0.5" fill="currentColor" />
                        </span>
                      </span>
                      <span className="absolute bottom-1.5 right-1.5 rounded bg-black/55 px-1.5 py-0.5 text-[9.5px] text-white">
                        第 {chapter.index} 步 · {fmtTime(chapter.start_s)}
                      </span>
                    </div>
                    <div className="p-2.5">
                      <div className="line-clamp-2 text-[11.5px] font-medium leading-snug">
                        {chapterTitle(chapter.title)}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>

            {advice && <p role="status" className="mt-3 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-900">{advice}</p>}
            {detail.checkpoints?.length ? (
              <LessonCheckpoints
                key={childId + ":" + turnId}
                gradeBand={activeProfile?.grade_band}
                checkpoints={detail.checkpoints}
                turnId={turnId}
                childId={childId}
                onJump={(targetFrame) => {
                  interactedRef.current = true;
                  setFocus(null);
                  setFrame(Math.max(0, Math.round(Number(targetFrame) || 0)));
                  setPlayerKey((n) => n + 1);
                }}
              />
            ) : null}

            {flags.tutorExperiments ? (
              <LessonInteractiveFigure figure={detail.interactive_figure ?? null} />
            ) : null}

            {isKnowledgeLesson && context && (context.next || context.prev?.has_lesson) ? (
              <div className="mt-4 flex flex-wrap gap-2">
                {context.prev?.has_lesson ? (
                  <Link
                    href={relatedHref(context.prev)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[11.5px] text-[var(--lt-muted)] transition-colors hover:border-[var(--lt-coral)]/50 hover:text-[var(--lt-ink)]"
                  >
                    <ArrowLeft size={12} /> 上一节
                  </Link>
                ) : null}
                {context.next ? (
                  <Link
                    href={relatedHref(context.next)}
                    className="flex min-w-0 flex-1 items-center gap-3 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3.5 py-2.5 transition-colors hover:border-[var(--lt-coral)]/60"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">
                        下一节
                      </span>
                      <span className="mt-0.5 flex items-center gap-2 text-[12.5px] font-medium text-[var(--lt-ink)]">
                        <span className="line-clamp-2">{context.next.title}</span>
                        <span className="ml-auto shrink-0 text-[10.5px] font-normal text-[var(--lt-muted)]">
                          {context.next.has_lesson
                            ? context.next.duration_s > 0
                              ? fmtTime(context.next.duration_s)
                              : "播放"
                            : "待生成"}
                        </span>
                      </span>
                    </span>
                    <ArrowRight size={14} className="flex-none text-[var(--lt-muted)]" />
                  </Link>
                ) : null}
              </div>
            ) : null}

            <LessonSelfCheck turnId={turnId} />

            <LessonFeedback turnId={turnId} title={detail.title} />

            <p className="mt-3 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
              内容由 AI 生成，仅作学习参考；以老师讲解和教材为准。
            </p>

            {detailsOpen ? (
              <section className="mt-4 rounded-2xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-4 lg:hidden">
                {sidebarContent}
              </section>
            ) : null}
          </div>
        </main>

        {detailsOpen ? (
          <aside className="hidden w-[320px] flex-none overflow-y-auto border-l border-[var(--lt-line)] bg-[var(--lt-surface)] p-4 lg:block">
            {sidebarContent}
          </aside>
        ) : null}
      </div>
    </div>
  );
}

function RelatedLessons({ context }: { context: LessonContextPayload }) {
  const rows = useMemo(() => {
    const seen = new Set<string>();
    const out: { item: RelatedLesson; label: string }[] = [];
    for (const item of context.related.prerequisites) {
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      out.push({ item, label: "先修" });
    }
    for (const item of context.related.successors) {
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      out.push({ item, label: "后续" });
    }
    return out.slice(0, 5);
  }, [context]);
  if (!rows.length) return null;
  return (
    <div>
      <p className="text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">关联微课</p>
      <div className="mt-1.5 space-y-1.5">
        {rows.map(({ item, label }) => (
          <Link
            key={item.id}
            href={relatedHref(item)}
            className="flex items-center gap-2 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-background)]/40 px-2.5 py-2 transition-colors hover:border-[var(--lt-coral)]/50"
          >
            <span className="flex-none rounded bg-[var(--lt-surface-2)] px-1.5 py-0.5 text-[9.5px] text-[var(--lt-muted)]">
              {label}
            </span>
            <span className="min-w-0 flex-1 truncate text-[11.5px] text-[var(--lt-ink-2)]">
              {item.title}
            </span>
            <span className="flex-none text-[10px] text-[var(--lt-muted)]">
              {item.has_lesson
                ? item.duration_s > 0
                  ? fmtTime(item.duration_s)
                  : "播放"
                : "待生成"}
            </span>
          </Link>
        ))}
      </div>
    </div>
  );
}

function KpQuestions({ context }: { context: LessonContextPayload }) {
  const { questions, mistakes, kp } = context;
  if (!questions.length && !mistakes.length) return null;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">
          本知识点的题目
        </p>
        <Link
          href={`/tutor/kp/${encodeURIComponent(kp.id)}`}
          className="text-[10.5px] text-[var(--lt-muted)] hover:text-[var(--lt-coral)]"
        >
          查看全部 →
        </Link>
      </div>
      <div className="mt-1.5 space-y-1.5">
        {questions.slice(0, 3).map((item) => (
          <Link
            key={item.turn_id}
            href={`/tutor/courseware/player?turn=${encodeURIComponent(item.turn_id)}`}
            className="flex items-start gap-2 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-background)]/40 px-2.5 py-2 transition-colors hover:border-[var(--lt-coral)]/50"
          >
            <Play size={12} className="mt-0.5 flex-none text-[var(--lt-coral)]" />
            <span className="min-w-0 flex-1">
              <span className="line-clamp-2 text-[11.5px] leading-snug text-[var(--lt-ink-2)]">
                {item.question || item.title}
              </span>
              <span className="mt-0.5 block text-[10px] text-[var(--lt-muted)]">
                {[
                  "视频讲解",
                  item.question_type,
                  item.duration_s > 0 ? fmtTime(item.duration_s) : "",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            </span>
          </Link>
        ))}
        {mistakes.slice(0, 3).map((item) => (
          <Link
            key={item.id}
            href={`/tutor/mistakes?focus=${encodeURIComponent(item.id)}`}
            className="flex items-start gap-2 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-background)]/40 px-2.5 py-2 transition-colors hover:border-[var(--lt-coral)]/50"
          >
            <BookX size={12} className="mt-0.5 flex-none text-[var(--lt-muted)]" />
            <span className="min-w-0 flex-1">
              <span className="line-clamp-2 text-[11.5px] leading-snug text-[var(--lt-ink-2)]">
                {item.question_text}
              </span>
              <span className="mt-0.5 block text-[10px] text-[var(--lt-muted)]">
                {item.status === "active" ? "错题 · 待订正" : "错题 · 已过关"}
              </span>
            </span>
          </Link>
        ))}
      </div>
    </div>
  );
}

function Details({
  detail,
  context,
  chapters,
  currentChapter,
  onJumpChapter,
  isKnowledgeLesson,
}: {
  detail: LessonDetail;
  context: LessonContextPayload | null;
  chapters: Chapter[];
  currentChapter?: Chapter;
  onJumpChapter: (chapter: Chapter) => void;
  isKnowledgeLesson: boolean;
}) {
  const [questionExpanded, setQuestionExpanded] = useState(false);
  const question = questionBody(detail.question || "");
  const canExpand = question.length > 150;
  return (
    <div className="space-y-4">
      <div>
        <p className="text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">本课内容</p>
        <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-ink-2)]">
          {detail.summary || detail.title}
        </p>
        {detail.content_type || detail.level || (detail.purposes?.length ?? 0) > 0 ? (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {detail.content_type ? (
              <span className="lt-chip" data-tone="indigo">
                {detail.content_type === "knowledge" ? "知识点讲解" : "题目讲解"}
              </span>
            ) : null}
            {detail.level ? (
              <span className="lt-chip" data-tone="amber">{detail.level}</span>
            ) : null}
            {(detail.purposes ?? []).map((purpose) => (
              <span key={purpose} className="lt-chip" data-tone="neutral">{purpose}</span>
            ))}
          </div>
        ) : null}
      </div>

      {context ? (
        <div>
          <p className="text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">知识点</p>
          <Link
            href={`/tutor/kp/${encodeURIComponent(context.kp.id)}`}
            className="mt-1 flex items-center gap-2 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-background)]/40 px-3 py-2 transition-colors hover:border-[var(--lt-coral)]/50"
          >
            <BookOpen size={13} className="flex-none text-[var(--lt-coral)]" />
            <span className="min-w-0 flex-1">
              <span className="line-clamp-2 text-[12px] font-medium text-[var(--lt-ink)]">
                {context.kp.title}
              </span>
              <span className="mt-0.5 block text-[10px] text-[var(--lt-muted)]">
                {[context.kp.grade, context.kp.chapter].filter(Boolean).join(" · ")}
              </span>
            </span>
            <ArrowRight size={12} className="flex-none text-[var(--lt-muted)]" />
          </Link>
        </div>
      ) : null}

      {!isKnowledgeLesson && detail.question ? (
        <div>
          <p className="text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">对应题目</p>
          <p
            className={`mt-1 text-[11.5px] leading-relaxed text-[var(--lt-ink-2)] ${
              questionExpanded ? "" : "line-clamp-6"
            }`}
          >
            {question}
          </p>
          {canExpand ? (
            <button
              type="button"
              onClick={() => setQuestionExpanded((open) => !open)}
              className="mt-1 text-[10.5px] text-[var(--lt-coral)] hover:underline"
            >
              {questionExpanded ? "收起题目" : "展开完整题目"}
            </button>
          ) : null}
        </div>
      ) : null}

      {!isKnowledgeLesson && chapters.length > 1 ? (
        <div>
          <p className="text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">分步讲解</p>
          <ol className="mt-1.5 space-y-1">
            {chapters.map((chapter) => {
              const active = currentChapter?.index === chapter.index;
              return (
                <li key={chapter.index}>
                  <button
                    type="button"
                    onClick={() => onJumpChapter(chapter)}
                    className={`flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left transition-colors ${
                      active
                        ? "bg-[rgba(225,91,56,0.08)] text-[var(--lt-ink)]"
                        : "text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]/70"
                    }`}
                  >
                    <span
                      className={`mt-0.5 grid h-[18px] w-[18px] flex-none place-items-center rounded-full text-[10px] font-semibold ${
                        active
                          ? "bg-[var(--lt-coral)] text-white"
                          : "bg-[var(--lt-surface-2)] text-[var(--lt-muted)]"
                      }`}
                    >
                      {chapter.index}
                    </span>
                    <span className={`min-w-0 flex-1 text-[11.5px] leading-snug ${active ? "font-semibold" : ""}`}>
                      {chapterTitle(chapter.title)}
                    </span>
                    <span className="flex-none text-[10px] text-[var(--lt-muted)]">
                      {fmtTime(chapter.start_s)}
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
        </div>
      ) : null}

      {context ? <RelatedLessons context={context} /> : null}
      {context ? <KpQuestions context={context} /> : null}

      {detail.citations?.length ? (
        <div>
          <p className="text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">参考资料</p>
          <ul className="mt-1 space-y-1.5 text-[11px] leading-relaxed text-[var(--lt-muted)]">
            {detail.citations.map((cite, index) => (
              <li key={`${cite.source_id || "cite"}-${index}`}>
                <span className="font-medium text-[var(--lt-ink-2)]">
                  [{cite.source_id || `M${index + 1}`}] {cite.title || cite.kb_name || "教材库"}
                </span>
                {cite.locator ? <span> · {cite.locator}</span> : null}
                {cite.snippet ? <span className="mt-0.5 line-clamp-3 block">{cite.snippet}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {detail.model_limits?.length ? (
        <div>
          <p className="text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">这节课做了哪些简化</p>
          <ul className="mt-1 space-y-1 text-[11px] leading-relaxed text-[var(--lt-muted)]">
            {detail.model_limits.map((limit) => (
              <li key={limit}>· {limit}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="rounded-xl bg-[rgba(221,154,46,0.08)] px-3 py-2 text-[10.5px] leading-relaxed text-[#8a6a24]">
        本课件由 AI 生成，可能存在简化或表述差异，不能替代老师讲解与教材。
      </div>
    </div>
  );
}

export default function CoursewarePlayerPage() {
  const flags = useFeatureFlags();
  const enabled = flags.problemVideoLessonUi || flags.knowledgeMicroLessons;
  if (!enabled) {
    return (
      <FeatureDisabled
        title="课件播放器入口已隐藏"
        description="当前为本地精简模式，已隐藏视频讲题/微课播放入口；后端与本地生成能力仍保留在开关之后。"
      />
    );
  }
  return (
    <Suspense
      fallback={
        <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
          <Loader2 size={16} className="animate-spin" /> 正在加载…
        </div>
      }
    >
      <PlayerInner />
    </Suspense>
  );
}
