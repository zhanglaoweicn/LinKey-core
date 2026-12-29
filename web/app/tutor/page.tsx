"use client";
import { reviewOrder, reviewPrompt } from "@/components/tutor/learningPath";
import { localDay } from "@/components/tutor/reviewSchedule";
import { StartNote, noteHref } from "@/components/tutor/StudyLinks";
import { TodayReviews, useTodayReviews } from "@/components/tutor/ReviewTools";
/**
 * LinkTutor · 今日（2026-11-18 视觉改版「学习作战台」）。
 * 真实数据：错题存储 + 错题汇总 + 打卡 + 最近试卷会话。
 * 首屏先给「今晚先做哪一步」，再给数据与三件事，避免一上来就是四个数字。
 */

import { homeRead } from "@/lib/family-read";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  ArrowUpRight,
  BookX,
  Camera,
  Clapperboard,
  Dumbbell,
  Flame,
  ListTodo,
  Loader2,
  Medal,
  MessageSquareText,
  PenLine,
  Shapes,
  Sparkles,
  Timer,
  X,
} from "lucide-react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { listMistakes, listMistakeSummary, errorTagLabels, type MistakeEntry } from "@/lib/homework-api";
import {
  fetchCheckinStatus,
  doCheckin,
  saveCheckinNote,
  type CheckinStatus,
} from "@/lib/checkin-api";
import { setPendingPromptPayload } from "@/lib/pending-prompt";
import { applySolveMode, startSolveInChat, type SolveModeId } from "@/lib/solve-modes";

import { teachBackPrompt } from "@/lib/teach-back";
import { apiFetch, apiUrl } from "@/lib/api";
import TodayReview from "@/components/homework/TodayReview";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { fetchBadges, type BadgePayload, type TutorBadge } from "@/lib/badge-api";
import { BadgeGlyph } from "@/components/tutor/TutorBadges";
import StudyIllustration from "@/components/tutor/StudyIllustration";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import ReadingQuestions from "@/components/tutor/ReadingQuestions";
import StudyLauncher from "@/components/tutor/StudyLauncher";
import StudySessionCard from "@/components/tutor/StudySessionCard";
import { cleanPaperTitle } from "@/lib/paper-title";
import { subjectTone } from "@/lib/tutor-subject";
import { fmtDate } from "@/lib/tutor-format";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import TutorSpeakButton from "@/components/tutor/TutorSpeakButton";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { fetchAudioReviewScript, fetchToday, type TodayData } from "@/lib/tutor-study-api";

interface PaperArchive {
  id: string;
  name?: string;
  problem_count?: number;
  created_at?: number;
  reads?: number;
  pages?: number;
}

interface SummaryGroup {
  key?: string;
  structure_title?: string;
  count?: number;
  mistake_ids?: string[];
}

/** 按当前时段返回 i18n key，由调用方 t() 翻译（key 即英文源文案）。 */
function greetingKey(): string {
  const h = new Date().getHours();
  if (h < 6) return "Late night";
  if (h < 11) return "Good morning";
  if (h < 14) return "Good noon";
  if (h < 18) return "Good afternoon";
  return "Good evening";
}

function isoDay(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** 列表连接符跟着语言走：中文「A、B」，英文「A, B」。 */
function joinList(items: string[], locale: string): string {
  return new Intl.ListFormat(locale || "zh", { type: "conjunction", style: "narrow" }).format(items);
}

/** 日期标签：中文「12月2日 星期三」，英文「Wednesday, December 2」。 */
function dateLabelOf(now: Date, locale: string): string {
  const day = now.toLocaleDateString(locale || "zh", { month: "long", day: "numeric" });
  const weekday = now.toLocaleDateString(locale || "zh", { weekday: "long" });
  return String(locale || "zh").toLowerCase().startsWith("zh") ? `${day} ${weekday}` : `${weekday}, ${day}`;
}

export default function TutorHomePage() {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const featureFlags = useFeatureFlags();
  const reviews = useTodayReviews();
  const { activeProfile, loading: profileLoading } = useTutorProfile();
  const [loading, setLoading] = useState(true);
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [summary, setSummary] = useState<{ groups: SummaryGroup[]; total: number }>({ groups: [], total: 0 });
  const [checkin, setCheckin] = useState<CheckinStatus | null>(null);
  const [latestPaper, setLatestPaper] = useState<PaperArchive | null>(null);
  const [checkinBusy, setCheckinBusy] = useState(false);
  const [checkinError, setCheckinError] = useState("");
  const [dataError, setDataError] = useState("");
  const [badges, setBadges] = useState<BadgePayload | null>(null);
  const [newBadgeIds, setNewBadgeIds] = useState<string[]>([]);
  const [llmConfigured, setLlmConfigured] = useState<boolean | null>(null);
  const [noteOpen, setNoteOpen] = useState(false);
  const [noteDraft, setNoteDraft] = useState("");
  const [noteBusy, setNoteBusy] = useState(false);
  const [agenda, setAgenda] = useState<TodayData | null>(null);
  const [audioScript, setAudioScript] = useState("");

  const loadId = useRef(0);
  const [retrying, setRetrying] = useState(false);
  const load = useCallback(async () => {
    const id = ++loadId.current;
    setRetrying(true);
    const [list, sum, st, archives, badgeData, settings, todayData, audioData] = await Promise.all([
      // null = 读取失败；空数组 = 真的没有错题。首页不能把 500 伪装成“清空”。
      homeRead(listMistakes()),
      homeRead(listMistakeSummary()),
      homeRead(fetchCheckinStatus()),
      homeRead(apiFetch(apiUrl(`/api/homework/sessions?child_id=${encodeURIComponent(getActiveChildId())}`))
        .then((r) => {
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          return r.json();
        })
        .then((d: { archives?: PaperArchive[] }) => d.archives ?? [])
      ),
      homeRead(fetchBadges()),
      homeRead(apiFetch(apiUrl("/api/settings"))
        .then((r) => {
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          return r.json();
        })
      ),
      homeRead(fetchToday()),
      homeRead(fetchAudioReviewScript()),
    ]);
    if (id !== loadId.current) return;
    setRetrying(false);
    setAgenda(todayData);
    setAudioScript(audioData?.text || "");
    setMistakes(list ?? []);
    setSummary({ groups: sum?.groups ?? [], total: sum?.total ?? 0 });
    const failed = [
      todayData === null ? "今日任务" : "",
      settings === null ? "AI 连接状态" : "",
      list === null ? t("Mistakes") : "",
      sum === null ? t("Weak spots") : "",
      archives === null ? t("Latest paper") : "",
      st === null ? t("Check-in") : "",
      badgeData === null ? t("Badges") : "",
    ].filter(Boolean);
    setDataError(
      failed.length
        ? t("{{parts}} data did not load; the 0s below may not be real zeros.", {
            parts: joinList(failed, i18n.language),
          })
        : "",
    );
    setCheckin(st);
    setLatestPaper(archives ? archives[0] ?? null : null);
    setBadges(badgeData);
    setNewBadgeIds(badgeData?.new ?? []);
    const llm = settings?.catalog?.services?.llm;
    setLlmConfigured(settings ? Boolean(llm?.active_profile_id) : null);
    setLoading(false);
  }, [t, i18n.language]);

  useEffect(() => {
    void load();
    return () => { loadId.current++; };
  }, [load]);

  // 首页的“待订正”只算 active：旧口径直接拿 summary.total，会把已毕业的
  // 错题也算进来（真机：18 vs active 16），首屏数字和训练队列对不上。
  const activeMistakes = useMemo(
    () => mistakes.filter((m) => m.status === "active"),
    [mistakes],
  );
  const activeCount = activeMistakes.length;

  // “今天该复习”必须真的到期：旧实现只排除待确认/已毕业，未来才到期的题
  // 也被算进今日训练数，和训练队列（只收到期/未排期）对不上。
  const due = useMemo(() => {
    const now = Date.now() / 1000;
    return activeMistakes.filter(
      (m) =>
        // 待确认也计入：家长没空判分不应阻塞孩子复习。
        (!m.repetition?.next_review_at || m.repetition.next_review_at <= now),
    );
  }, [activeMistakes]);
  // 今晚三件事只放“今天真的该复习”的题：已毕业的不该再当成任务，
  // 未来才到期的不必抢今天的注意力。排序与训练队列一致：掌握度低的先练。
  const tonight = useMemo(
    () =>
      [...due]
        .sort(
          (a, b) =>
            (a.mastery_probability ?? 0) - (b.mastery_probability ?? 0) ||
            (b.updated_at || b.created_at) - (a.updated_at || a.created_at),
        )
        .slice(0, 3),
    [due],
  );
  const pendingCount = useMemo(
    () => activeMistakes.filter((m) => m.needs_review).length,
    [activeMistakes],
  );
  // 薄弱点用 key（后端 summary 的新字段），并只保留 active 错题。
  // 旧代码读 structure_title，后端早已不返回，导致这里永远是 0。
  const weakGroups = useMemo(() => {
    const activeIds = new Set(activeMistakes.map((m) => m.id));
    return summary.groups
      .map((g) => {
        const title = String(g.key || g.structure_title || "").trim();
        const count = g.mistake_ids?.length
          ? g.mistake_ids.filter((id) => activeIds.has(id)).length
          : (g.count ?? 0);
        return { title, count };
      })
      .filter((g) => g.title && g.title !== "待归因" && g.count > 0)
      .sort((a, b) => b.count - a.count);
  }, [activeMistakes, summary.groups]);
  const weakTotal = weakGroups.length;
  const weak = weakGroups.slice(0, 3);
  const weakMax = Math.max(1, ...weak.map((g) => g.count));
  const badgeList = badges?.badges ?? [];
  const earnedBadges = badgeList.filter((b) => b.earned);
  const nextBadge = [...badgeList]
    .filter((b) => !b.earned)
    .sort((a, b) => b.current / Math.max(1, b.target) - a.current / Math.max(1, a.target))[0];
  const previewBadges = [...earnedBadges.slice(-2), nextBadge].filter(
    (b): b is TutorBadge => Boolean(b),
  );
  const newBadgeNames = newBadgeIds
    .map((id) => badgeList.find((b) => b.id === id)?.name || "")
    .filter(Boolean);

  // 统一走 solve-modes 交接：提示词、能力与“上一轮提示状态”清理都在那里，
  // 入口只管选哪道题、用哪种方式（deep_solve / visualize / video_lesson）。
  const explain = (m: MistakeEntry, mode: SolveModeId) => {
    startSolveInChat(
      { mode, text: m.question_text, subject: m.subject },
      (href) => router.push(href),
    );
  };

  const teachBack = (m: MistakeEntry) => {
    // “你来讲”是独立的教学脚本（不是五方式之一），保留它自己的提示词，
    // 但提示状态要和 guided 对齐。
    applySolveMode("guided", m.question_text);
    setPendingPromptPayload({
      text: teachBackPrompt(m.question_text),
      capability: "deep_solve",
      hintTopic: m.question_text,
      subject: m.subject,
    });
    router.push("/tutor/chat");
  };

  const openNote = () => {
    if (!checkin?.checked_today) return;
    setNoteDraft(checkin.today_note || "");
    setNoteOpen(true);
  };

  const onSaveNote = async () => {
    if (noteBusy) return;
    setNoteBusy(true);
    setCheckinError("");
    try {
      const res = await saveCheckinNote(noteDraft);
      setCheckin(res);
      setNoteOpen(false);
    } catch {
      setCheckinError(t("Could not save your note. Try again in a moment; if it keeps failing, restart LinKey."));
    } finally {
      setNoteBusy(false);
    }
  };

  const onCheckin = async () => {
    if (checkinBusy || checkin?.checked_today) return;
    setCheckinBusy(true);
    setCheckinError("");
    try {
      const res = await doCheckin();
      setCheckin(res);
      // 打卡完成的当下，顺势邀请留一句；不想写可以直接关掉。
      if (!res.today_note) {
        setNoteDraft("");
        setNoteOpen(true);
      }
      const badgeData = await fetchBadges().catch(() => null);
      if (badgeData) {
        setBadges(badgeData);
        setNewBadgeIds(badgeData.new);
      }
    } catch {
      setCheckinError(t("Could not check in. Try again in a moment; if it keeps failing, restart LinKey."));
    } finally {
      setCheckinBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="lt-page lt-scroll lk-home" role="status">
        <section className="lt-hero flex min-h-[200px] items-center">
          <StudyIllustration />
          <div className="relative z-10">
            <p className="lt-hero-eyebrow">{t(greetingKey())}</p>
            <p className="lt-hero-title">今日学习</p>
            <p className="lt-hero-sub mt-3 flex items-center gap-2">
              <Loader2 size={16} className="animate-spin" /> 正在整理学习进度…
            </p>
          </div>
        </section>
      </div>
    );
  }

  const streak = checkin?.streak ?? 0;
  const checkedDays = new Set(checkin?.recent_days ?? []);
  // 最近 7 个自然日（含今天），不是“最近 7 条打卡记录”；否则只打 3 天就只画 3 个格。
  const today = checkin?.today ? new Date(`${checkin.today}T12:00:00`) : new Date();
  const weekDays = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(today);
    d.setDate(today.getDate() - (6 - i));
    return isoDay(d);
  });
  const ringValue = Math.min(1, Math.max(0, streak / 7));
  const dateLabel = dateLabelOf(new Date(), i18n.language);

  const firstNote = !reviews.loading && reviews.pending[0];
  const resume = latestPaper && `/tutor/canvas?sid=${encodeURIComponent(latestPaper.id)}`;
  const prioritizeNote = firstNote && reviewOrder(firstNote, !!reviews.prefs.remember) === 3;
  const next = due.length && !prioritizeNote
    ? { title: "先复习一道错题", hint: `今天有 ${due.length} 道错题要复习，试着自己再做一遍。`, href: "/tutor/training", label: "开始复习" }
    : firstNote
    ? { title: "回顾一下学过的内容", hint: reviewPrompt(firstNote, !!reviews.prefs.remember, reviews.prefs.style), href: noteHref(firstNote.id), label: "复习笔记" }
    : featureFlags.tutorPracticeCenter && agenda?.due_practice
    ? { title: "做一道巩固练习", hint: `今天有 ${agenda.due_practice} 道练习到期。`, href: "/tutor/practice?tab=review", label: "开始练习" }
    : featureFlags.tutorLearningPlan && agenda?.next_objective?.title
    ? { title: "继续你的学习计划", hint: agenda.next_objective.title, href: "/tutor/plan", label: "查看计划" }
    : activeCount
    ? { title: "今天，弄懂一道错题", hint: `错题本里有 ${activeCount} 道题待订正。选一道试试吧。`, href: "/tutor/mistakes", label: "去订正" }
    : resume && latestPaper
    ? { title: "接着看上次的试卷", hint: cleanPaperTitle(latestPaper.name) || t("Untitled paper"), href: resume, label: "继续看卷" }
    : llmConfigured === false && featureFlags.tutorPracticeCenter
    ? { title: "先试一道练习吧", hint: "不用配置在线服务。填入一道课本题和正确答案，就能自己练习。", href: "/tutor/practice?add=1", label: "手动加题" }
    : null;

  return (
    <div className="lt-page lt-scroll lk-home">
      {!profileLoading && activeProfile.consent_requested && featureFlags.tutorReadingCenter && <Link className="lt-btn lt-btn-soft" href="/tutor/reading">阅读偏好有一条请求 · 由你决定</Link>}
      {!profileLoading && activeProfile.id && <ReadingQuestions home parent={false} owner={activeProfile.id} key={"inbox-"+activeProfile.id} name={activeProfile.name}/>}
      {/* 主视觉：先给行动，再给数据 */}
      <section className="lt-hero">
        <StudyIllustration />
        <div className="relative z-10 lk-today">
          <div className="min-w-0 flex-1">
            <p className="lt-hero-eyebrow">{t(greetingKey())} · {dateLabel}</p>
            <h1 className="lt-hero-title">
              {next?.title ?? "今天想弄懂什么？"}
            </h1>
            <p className="lt-hero-sub line-clamp-2 break-all">{next?.hint ?? "拍下题目，或者写下你卡在哪一步。比如“为什么这里要除以 2？”"}</p>
            <div className="mt-5 flex flex-wrap gap-2.5">
              {next && <Link className="lt-hero-btn" href={next.href}>{next.label}<ArrowRight size={15} /></Link>}
              <button type="button" className={next ? "lt-hero-btn-ghost" : "lt-hero-btn"}
                onClick={() => document.getElementById("lk-home-camera")?.click()}>
                <Camera size={15} />拍一道题
              </button>
              {!next && <button type="button" className="lt-hero-btn-ghost"
                onClick={() => document.getElementById("lk-home-question")?.focus()}>打字提问</button>}
            </div>
          </div>

          <div className="lt-streak">
            <div className="lt-ring" style={{ ["--p" as string]: ringValue }} role="img" aria-label={t("{{n}}-day check-in streak", { n: streak })}>
              <strong>{streak}</strong>
              <span>{t("Streak")}</span>
            </div>
            <div className="lt-week" aria-hidden="true">
              {weekDays.map((d) => (
                <i key={d} data-on={checkedDays.has(d) ? "true" : "false"} />
              ))}
            </div>
            {checkin?.checked_today ? (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/12 px-3 py-1.5 text-[11.5px] font-semibold text-[#ffe8d5]">
                <Flame size={12} /> {t("Checked in today")}
              </span>
            ) : (
              <button type="button" disabled={checkinBusy} onClick={() => void onCheckin()} className="lt-hero-btn">
                <Flame size={13} strokeWidth={2.2} />
                {t("Check in")}
              </button>
            )}
          </div>
        </div>
      </section>

      <nav className="lk-shortcuts" aria-label="学习快捷入口">
        <Link href="/tutor/calendar">学习日历</Link>
        <Link href="/tutor/notebook">我的笔记</Link>
        {resume && next?.href !== resume && <Link href={resume}>继续上次试卷</Link>}
        <Link href="/tutor/capture">导入整卷</Link>
      </nav>
      <TodayReviews />
      <StudyLauncher heroCamera key={activeProfile.id} profileId={profileLoading ? undefined : activeProfile.id}
        gradeBand={activeProfile.grade_band} newcomer={(!next || next.href === "/tutor/practice?add=1") && !streak && !reviews.finished} video={featureFlags.problemVideoLessonUi} configured={llmConfigured} />
      <StudySessionCard key={activeProfile.id} />

      {checkinError ? (
        <div role="alert" className="rounded-xl border border-[rgba(197,58,44,0.24)] bg-[rgba(197,58,44,0.07)] px-3.5 py-2.5 text-[12px] text-[#b23a2c]">
          {checkinError}
        </div>
      ) : null}

      {dataError ? (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-2 rounded-xl border border-[rgba(197,58,44,0.24)] bg-[rgba(197,58,44,0.07)] px-3.5 py-2.5 text-[12px] text-[#b23a2c]"
        >
          <span>{dataError}</span>
          <button
            type="button"
            disabled={retrying}
            onClick={() => void load()}
            className="ml-auto rounded-lg border border-current/25 px-2 py-1 text-[11px] font-medium"
          >
            {retrying ? "正在重试…" : t("Read again")}
          </button>
        </div>
      ) : null}

      {/* 打卡之后：一句自己的话，比数字更像“今天来过” */}
      {checkin?.checked_today ? (
        <section className="lt-card flex items-start gap-3 p-4">
          <span className="grid h-9 w-9 flex-none place-items-center rounded-xl bg-[rgba(225,91,56,0.1)] text-[var(--lt-coral)]">
            <PenLine size={16} strokeWidth={1.9} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <p className="text-[11px] font-semibold tracking-[0.08em] text-[var(--lt-muted)]">
                {t("Leave a line for today")}
              </p>
              <button
                type="button"
                onClick={openNote}
                className="ml-auto text-[10.5px] text-[var(--lt-muted)] underline-offset-2 hover:text-[var(--lt-coral)] hover:underline"
              >
                {checkin.today_note ? t("Edit it") : t("Write one")}
              </button>
            </div>
            {checkin.today_note ? (
              <p className="mt-1 text-[13.5px] leading-relaxed">“{checkin.today_note}”</p>
            ) : (
              <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-muted)]">
                {t("Which step went smoothly today? Which one is still stuck? Leave a line for tomorrow's you.")}
              </p>
            )}
          </div>
        </section>
      ) : null}

      {newBadgeNames.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-[rgba(221,154,46,0.35)] bg-[rgba(221,154,46,0.08)] px-4 py-3 text-[12.5px] text-[#8a6a24]">
          <Sparkles size={15} />
          {t("Newly unlocked: {{names}}", { names: joinList(newBadgeNames, i18n.language) })}
          <Link href="/tutor/badges" className="lt-link ml-auto !text-[#8a6a24] underline underline-offset-2">
            {t("See the badge book")} →
          </Link>
        </div>
      ) : null}

      <TodayReview />
      <details className="lk-fold lt-card">
        <summary>学习数据、计划与徽章</summary>
        <div className="grid gap-4 p-4">
      {/* 数据卡：四种颜色分工，数字用衬线体 */}
      <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Link href="/tutor/mistakes" className="lt-stat lt-stat-tile lt-tone-coral">
          <span className="lt-stat-icon"><BookX size={17} strokeWidth={1.9} /></span>
          <span className="lt-stat-body">
            <span className="lt-stat-num">{activeCount}</span>
            <span className="lt-stat-label">{t("Mistakes to correct")}</span>
            <span className="lt-stat-hint">
              {pendingCount > 0
                ? t("{{n}} awaiting guardian confirmation", { n: pendingCount })
                : activeCount === 0
                  ? t("Nothing to correct right now")
                  : due.length < activeCount
                    ? t("{{n}} due for review today", { n: due.length })
                    : t("All ready for review")}
            </span>
          </span>
        </Link>
        <Link href="/tutor/training" className="lt-stat lt-stat-tile lt-tone-indigo">
          <span className="lt-stat-icon"><Dumbbell size={17} strokeWidth={1.9} /></span>
          <span className="lt-stat-body">
            <span className="lt-stat-num">{due.length}</span>
            <span className="lt-stat-label">{t("Today's training")}</span>
            <span className="lt-stat-hint">{t("Problems to review · 2 correct in a row clears one")}</span>
          </span>
        </Link>
        <Link
          href={
            latestPaper
              ? `/tutor/canvas?sid=${encodeURIComponent(latestPaper.id)}`
              : "/tutor/capture"
          }
          className="lt-stat lt-stat-tile lt-tone-amber"
        >
          <span className="lt-stat-icon"><Camera size={17} strokeWidth={1.9} /></span>
          <span className="lt-stat-body">
            <span className="lt-stat-num">{latestPaper ? latestPaper.problem_count ?? 0 : 0}</span>
            <span className="lt-stat-label">{t("Problems in the latest paper")}</span>
            <span className="lt-stat-hint">
              {latestPaper
                ? `${fmtDate(latestPaper.created_at)} · ${t("{{count}} pages", { count: latestPaper.reads ?? latestPaper.pages ?? 0 })}`
                : t("Photo / image / PDF import")}
            </span>
          </span>
        </Link>
        <Link href="/tutor/mistakes" className="lt-stat lt-stat-tile lt-tone-teal">
          <span className="lt-stat-icon"><ListTodo size={17} strokeWidth={1.9} /></span>
          <span className="lt-stat-body">
            <span className="lt-stat-num">{weakTotal}</span>
            <span className="lt-stat-label">{t("Weak knowledge points")}</span>
            <span className="lt-stat-hint">{weak[0]?.title ? t("Most often wrong: {{topic}}", { topic: weak[0].title }) : t("Mistakes are analyzed automatically")}</span>
          </span>
        </Link>
      </section>


      {agenda ? (
        <section className="lt-card p-4">
          <div className="lt-section-head">
            <h2 className="lt-section-title">
              <Sparkles size={15} className="text-[var(--lt-coral)]" />
              {t("Today's learning plan")}
            </h2>
            <div className="flex items-center gap-2">
              {featureFlags.tutorAudioReview && audioScript ? (
                <TutorSpeakButton text={audioScript} label={t("Listen to today's review")} />
              ) : null}
              <Link href="/tutor/practice" className="lt-link">{t("Practice center")} →</Link>
            </div>
          </div>
          <div className="grid gap-2 md:grid-cols-3">
            <Link href="/tutor/practice" className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
              <div className="text-[10.5px] text-[var(--lt-muted)]">{t("Practice due")}</div>
              <div className="lt-stat-num !text-[22px]">{agenda.due_practice}</div>
              <div className="text-[10.5px] text-[var(--lt-muted)]">{t("From your question bank")}</div>
            </Link>
            <Link href="/tutor/plan" className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
              <div className="text-[10.5px] text-[var(--lt-muted)]">{t("Study plan next")}</div>
              <div className="mt-1 truncate text-[13px] font-semibold">
                {agenda.next_objective?.title || t("No active plan yet")}
              </div>
              <div className="text-[10.5px] text-[var(--lt-muted)]">
                {agenda.plan?.title || t("Create one from weak spots")}
              </div>
            </Link>
            {featureFlags.tutorBooks ? (
              <Link href="/tutor/books" className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
                <div className="text-[10.5px] text-[var(--lt-muted)]">{t("Review books")}</div>
                <div className="mt-1 text-[13px] font-semibold">{t("Turn mistakes into a book")}</div>
                <div className="text-[10.5px] text-[var(--lt-muted)]">
                  {t("Read, quiz and listen page by page")}
                </div>
              </Link>
            ) : null}
          </div>
          {agenda.actions?.length ? (
            <div className="mt-2 flex flex-wrap gap-2">
              {agenda.actions.map((action) => (
                <Link key={`${action.kind}-${action.href}`} href={action.href} className="lt-btn lt-btn-soft lt-btn-sm">
                  {action.title} →
                </Link>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      {badges ? (
        <section className="lt-card p-4">
          <div className="lt-section-head">
            <h2 className="lt-section-title">
              <Medal size={15} className="text-[var(--lt-amber)]" />
              {t("Growth badges")}
            </h2>
            <Link href="/tutor/badges" className="lt-link">{t("Badge book")} →</Link>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-baseline gap-1">
              <span className="lt-stat-num !text-[24px]">{badges.earned_count}</span>
              <span className="text-[11px] text-[var(--lt-muted)]">{t("/ {{total}} earned", { total: badges.total })}</span>
            </div>
            <div className="flex min-w-0 flex-1 flex-wrap gap-2">
              {previewBadges.map((b) => (
                <div
                  key={b.id}
                  className="flex items-center gap-2 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-2.5 py-1.5"
                >
                  <BadgeGlyph badge={b} size={30} />
                  <div className="min-w-0">
                    <div className="truncate text-[11.5px] font-medium">{b.name}</div>
                    <div className="text-[9.5px] text-[var(--lt-muted)]">
                      {b.earned
                        ? t("Unlocked")
                        : t("{{n}} {{unit}} to go", { n: Math.max(0, b.target - b.current), unit: b.unit })}
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <Link href="/tutor/badges" className="lt-btn lt-btn-soft lt-btn-sm">
              {t("Open badge book")}
            </Link>
          </div>
        </section>
      ) : null}

        </div>
      </details>
      {/* 继续上次的卷子 + 薄弱点 */}
      {latestPaper || weak.length ? (
      <section className="grid gap-3 lg:grid-cols-[1.35fr_1fr]">
        {latestPaper ? (
          <Link
            href={`/tutor/canvas?sid=${encodeURIComponent(latestPaper.id)}`}
            className="lt-card lt-card-hover flex items-center gap-4 p-4"
          >
            <span className="lt-paper-mini" aria-hidden="true">
              <span className="lt-paper-tab" style={{ ["--tone" as string]: "var(--lt-teal)" }} />
            </span>
            <span className="min-w-0 flex-1">
              <span className="lt-eyebrow">{t("Continue the last paper")}</span>
              <span className="mt-1 block truncate text-[14px] font-semibold">
                {cleanPaperTitle(latestPaper.name) || t("Untitled paper")}
              </span>
              <span className="mt-1 block text-[11.5px] text-[var(--lt-muted)]">
                {t("{{count}} problems", { count: latestPaper.problem_count ?? 0 })} · {fmtDate(latestPaper.created_at)} · {t("Tap to switch to the problem list")}
              </span>
            </span>
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[rgba(225,91,56,0.1)] text-[var(--lt-coral)]">
              <ArrowUpRight size={16} strokeWidth={2.1} />
            </span>
          </Link>
        ) : (
          <div className="lt-card flex items-center gap-3 p-5">
            <span className="flex-1 text-[12.5px] text-[var(--lt-muted)]">{t("No new paper captured today.")}</span>
            <Link href="/tutor/capture" className="lt-btn lt-btn-primary lt-btn-sm">{t("Start with a full page")}</Link>
          </div>
        )}

        <div className="lt-card p-5">
          <div className="flex items-center justify-between">
            <h2 className="lt-section-title"><Sparkles size={14} className="text-[var(--lt-teal)]" /> {t("Most frequent mistakes")}</h2>
            <Link href="/tutor/mistakes" className="lt-link">{t("All")} →</Link>
          </div>
          {weak.length === 0 ? (
            <p className="mt-4 text-[12px] text-[var(--lt-muted)]">{t("No weak spots yet — explain a few more problems and they will surface.")}</p>
          ) : (
            <div className="mt-4 space-y-3">
              {weak.map((g, i) => (
                <div key={g.title}>
                  <Link
                    href={`/tutor/boost?kp=${encodeURIComponent(g.title)}`}
                    className="group flex items-baseline justify-between gap-2"
                  >
                    <span className="truncate text-[12.5px] font-medium group-hover:text-[var(--lt-coral)] group-hover:underline">
                      {g.title}
                    </span>
                    <span className="shrink-0 text-[10.5px] text-[var(--lt-muted)]">
                      ×{g.count} · <span className="text-[var(--lt-coral)]">{t("Drill")} →</span>
                    </span>
                  </Link>
                  {i === 0 && <StartNote profile={activeProfile.id} label="记下这个难点，安排复习"
                    seed={{ quote: g.title, due: localDay(), body: "", source: "/tutor/mistakes", repeat: true }} />}
                  <div className="lt-progress mt-1.5" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((g.count / weakMax) * 100)} aria-label={t("Weak-spot mastery progress")}>
                    <i style={{ width: `${Math.round((g.count / weakMax) * 100)}%`, background: ["linear-gradient(90deg,#f7b07e,#e15b38)", "linear-gradient(90deg,#9fb0f5,#5b6ee1)", "linear-gradient(90deg,#7fd0bd,#2f8a77)"][i % 3] }} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      ) : null}

      {/* 今晚三件事 */}
      {activeCount > 0 && (
      <section>
        <div className="lt-section-head">
          <h2 className="lt-section-title"><ListTodo size={15} className="text-[var(--lt-coral)]" /> {t("Three things for tonight")}</h2>
          <div className="flex items-center gap-3">
            {due.length > 0 ? (
              <Link href="/tutor/training?sprint=1" className="lt-link inline-flex items-center gap-1">
                <Timer size={12} strokeWidth={1.9} />
                {t("10-minute sprint")} →
              </Link>
            ) : null}
            <Link href="/tutor/mistakes" className="lt-link">{t("All mistakes")} →</Link>
          </div>
        </div>
        {tonight.length === 0 ? (
            <div className="lt-empty">
              <span className="lt-empty-icon"><ListTodo size={22} /></span>
              <div className="text-[13.5px] font-semibold">{t("Nothing to review today")}</div>
              <p className="text-[12px] text-[var(--lt-muted)]">
                {t("There are still {{n}} mistakes to correct in the notebook. You can review early if you like — no need to wait for the schedule.", { n: activeCount })}
              </p>
              <Link href="/tutor/mistakes" className="lt-btn lt-btn-soft lt-btn-sm mt-1">{t("Go to the mistake notebook")}</Link>
            </div>
        ) : (
          <div className="grid gap-3 md:grid-cols-3">
            {tonight.map((m) => (
              <article key={m.id} className="lt-card lt-card-hover flex flex-col p-4">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className={`lt-chip`} data-tone={subjectTone(m.subject)}>{t(`subject.${m.subject}`)}</span>
                  {m.needs_review ? <span className="lt-chip" data-tone="amber">{t("Awaiting guardian confirmation")}</span> : null}
                  {m.structure_title ? <span className="lt-chip" data-tone="neutral">{m.structure_title}</span> : null}
                </div>
                <div className="mt-2.5 line-clamp-3 flex-1 text-[13px] leading-relaxed">
                  <RichInlineMarkdown content={m.question_text} />
                </div>
                <div className="mt-2 text-[10.5px] text-[var(--lt-muted)]">
                  {fmtDate(m.updated_at || m.created_at)}
                  {m.error_tags?.length ? ` · ${errorTagLabels(m.error_tags.slice(0, 2), t, " · ")}` : ""}
                </div>
                <div className="mt-3 flex items-center gap-1.5 border-t border-dashed border-[var(--lt-line)] pt-3">
                  <button
                    type="button"
                    onClick={() => explain(m, "deep_solve")}
                    className="lt-btn lt-btn-primary lt-btn-sm flex-1"
                  >
                    <MessageSquareText size={12} strokeWidth={2.2} />
                    {t("Explain this problem")}
                  </button>
                  <button
                    type="button"
                    onClick={() => explain(m, "visualize")}
                    className="lt-btn lt-btn-soft lt-btn-sm"
                    title={t("Explain with a drawing")}
                  >
                    <Shapes size={12} strokeWidth={2} />
                    {t("Draw it")}
                  </button>
                  {featureFlags.problemVideoLessonUi ? (
                    <button
                      type="button"
                      onClick={() => explain(m, "video_lesson")}
                      className="lt-btn lt-btn-soft lt-btn-sm"
                      title={t("Make a lesson video")}
                      aria-label={t("Make a lesson video")}
                    >
                      <Clapperboard size={12} strokeWidth={2} />
                    </button>
                  ) : null}
                </div>
                <button
                  type="button"
                  onClick={() => teachBack(m)}
                  className="mt-2 inline-flex items-center gap-1 self-start text-[10.5px] text-[var(--lt-muted)] underline-offset-2 hover:text-[var(--lt-coral)] hover:underline"
                >
                  <MessageSquareText size={11} /> {t("You explain it")}
                </button>
              </article>
            ))}
          </div>
        )}
      </section>

      )}

      {checkin?.checked_today && checkin.today_quote ? (
        <div className="flex items-start gap-2.5 rounded-2xl border border-[rgba(221,154,46,0.28)] bg-[rgba(221,154,46,0.08)] px-4 py-3 text-[12.5px] leading-relaxed">
          <Sparkles size={14} className="mt-0.5 shrink-0 text-[var(--lt-amber)]" />
          <span>{checkin.today_quote}</span>
        </div>
      ) : null}

      {noteOpen && typeof document !== "undefined"
        ? createPortal(
        <div
          className="lt-app lt-dialog-backdrop fixed inset-0 z-[70] flex items-end justify-center p-3 sm:items-center sm:p-6"
          onClick={() => setNoteOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="note-title"
            className="lt-card w-full max-w-[430px] p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="lt-eyebrow">{t("Check-in · one line for today")}</p>
                <h2 id="note-title" className="mt-1 text-[17px] font-semibold">
                  {t("Leave a line for tonight")}
                </h2>
              </div>
              <button
                type="button"
                aria-label={t("Close")}
                onClick={() => setNoteOpen(false)}
                className="grid h-7 w-7 place-items-center rounded-full text-[var(--lt-muted)] hover:bg-[rgba(122,100,70,0.08)]"
              >
                <X size={15} />
              </button>
            </div>
            <p className="mt-2 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
              {t("No need to write much — one line is enough. It is saved with today's check-in, on this computer only.")}
            </p>
            <textarea data-voice="off"
              autoFocus
              rows={3}
              maxLength={80}
              value={noteDraft}
              onChange={(e) => setNoteDraft(e.target.value)}
              placeholder={t("Which step went smoothly today? Which one is still stuck?")}
              className="mt-3 w-full resize-none rounded-2xl border border-[var(--lt-line)] bg-white/70 px-3 py-2.5 text-[13px] leading-relaxed outline-none focus:border-[rgba(225,91,56,0.45)]"
            />
            <TutorInputAssist
              className="mt-1.5"
              compact
              onText={(text) => setNoteDraft((prev) => `${prev}${prev ? " " : ""}${text}`.slice(0, 80))}
            />
            <div className="mt-1 flex items-center justify-between text-[10.5px] text-[var(--lt-muted)]">
              <span>{t("Saved on this computer only")}</span>
              <span>{noteDraft.length} / 80</span>
            </div>
            <div className="mt-4 flex gap-2">
              <button type="button" className="lt-btn lt-btn-ghost flex-1" onClick={() => setNoteOpen(false)}>
                {t("Not this time")}
              </button>
              <button
                type="button"
                className="lt-btn lt-btn-primary flex-1"
                disabled={noteBusy}
                onClick={() => void onSaveNote()}
              >
                {noteBusy ? t("Saving now…") : t("Save")}
              </button>
            </div>
          </div>
        </div>,
        document.body,
        )
        : null}
    </div>
  );
}
