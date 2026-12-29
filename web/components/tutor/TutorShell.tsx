"use client";
/**
 * LinkTutor 壳（2026-11-18，学习作战台视觉改版）。
 *
 * 墨色侧栏 + 彩色图标砖 + 珊瑚橙激活胶囊：给初高中生更明确的“进入学习状态”
 * 的仪式感，同时保持克制的间距和字号，不做低龄化装饰。
 * 左侧导航默认展开，可收起为图标轨；展开状态记忆在 localStorage。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  ArrowLeft,
  Bell,
  BookMarked,
  BookOpen,
  BookX,
  CalendarCheck,
  ChevronRight,
  Clapperboard,
  Dumbbell,
  FlaskConical,
  History,
  Library,
  LibraryBig,
  ListChecks,
  Loader2,
  Map,
  MessageSquareText,
  Mic,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRight,
  PenLine,
  Search,
  Settings,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import Tooltip from "@/shared/ui/Tooltip";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import { listMistakes } from "@/lib/homework-api";
import { startAskQuestion } from "@/lib/ask-question";
import { PROFILE_COLORS } from "@/lib/tutor-subject";
import {
  markTaskSeen,
  unreadTasks,
  TASKS_EVENT,
  type LocalTask,
} from "@/lib/task-table";
import { readSessionRole, useSessionRole } from "@/lib/session-role";
import TutorCommandPalette from "@/components/tutor/TutorCommandPalette";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { PageGuide } from "./PageGuide";
import { Reminder } from "@/components/tutor/CoachPreferences";
import { Capture } from '@/components/tutor/NotebookCapture';
import TutorCompanionPanel from "@/components/tutor/TutorCompanionPanel";

/**
 * 导航第二列是 i18n key（key 即英文源文案，见 i18n/init.ts 的 keySeparator:false）。
 * 渲染时经 t() 取词；新增/改文案改字典，不动组件。
 */
/**
 * 导航按学习闭环收敛为 3 组（2026-12-21 再整理）：
 *
 * 1) 学习闭环：今日学习 → 问一道题 → 错题本 → 今日训练；
 * 2) 知识与资料：微课（启用时）、知识地图、试卷库、资料架；
 *    去掉此前只有「知识地图」一项的独立「学习内容」分组；
 * 3) 学习记录：对话历史。设置固定在底部，不参与分组。
 *
 * 「微课」入口指向知识点微课库，页内再切到题目课件；
 * 旧的 /tutor/courseware 仍可直达，左侧高亮仍归在「微课」下。
 */
const NAV_GROUPS: Array<{
  key: string;
  title: string;
  items: Array<{
    href: string;
    label: string;
    icon: typeof MessageSquareText;
    tone: string;
  }>;
}> = [
  { key: "direct", title: "", items: [
      { href: "/tutor", label: "Today's study", icon: CalendarCheck, tone: "#f0a07a" },
      { href: "/tutor/chat", label: "Ask this question", icon: MessageSquareText, tone: "#e15b38" },
  ] },
  { key: "practice", title: "练习与错题", items: [
      { href: "/tutor/training", label: "Today's training", icon: Dumbbell, tone: "#8b9bf0" },
      { href: "/tutor/mistakes", label: "Mistake notebook", icon: BookX, tone: "#e5839f" },
      { href: "/tutor/practice", label: "Practice center", icon: ListChecks, tone: "#5fb7a3" },
      { href: "/tutor/papers", label: "Test papers", icon: Library, tone: "#5fb7a3" },
  ] },
  { key: "learn", title: "我的学习", items: [
      { href: "/tutor/plan", label: "Study plan", icon: Map, tone: "#d9a441" },
      { href: "/tutor/calendar", label: "学习日历", icon: CalendarCheck, tone: "#078779" },
      { href: "/tutor/knowledge-map", label: "Knowledge map", icon: Network, tone: "#5fb7a3" },
      { href: "/tutor/knowledge-lessons", label: "Micro lessons", icon: Clapperboard, tone: "#c79be8" },
      { href: "/tutor/courseware", label: "Problem lessons", icon: Clapperboard, tone: "#c79be8" },
      { href: "/tutor/experiments", label: "Do experiments", icon: FlaskConical, tone: "#e5a53a" },
      { href: "/tutor/offline", label: "微课与实验", icon: FlaskConical, tone: "#078779" },
      { href: "/tutor/writing", label: "Writing", icon: PenLine, tone: "#e5839f" },
  ] },
  { key: "resources", title: "我的资料", items: [
      { href: "/tutor/materials", label: "Material shelf", icon: LibraryBig, tone: "#6aa84f" },
      { href: "/tutor/notebook", label: "笔记与复习", icon: BookMarked, tone: "#078779" },
      { href: "/tutor/books", label: "Review books", icon: BookOpen, tone: "#8b9bf0" },
      { href: "/tutor/reading", label: "Reading", icon: BookMarked, tone: "#6aa84f" },
      { href: "/tutor/history", label: "Chat history", icon: History, tone: "#a99b88" },
  ] },
];

const TITLES: Array<[string, string]> = [
  ["/tutor/chat", "Problem walkthrough"],
  ["/tutor/parent", "Parent view"],
  ["/tutor/canvas/print", "Print paper"],
  ["/tutor/settings/help", "Help"],
  ["/tutor/history", "Chat history"],
  ["/tutor/capture", "Capture a full page"],
  ["/tutor/paper", "Question list"],
  ["/tutor/papers", "Test papers"],
  // 导航入口已移除，但页面仍可通过直达链接访问，标题沿用旧名。
  ["/tutor/materials", "Material shelf"],
  ["/tutor/knowledge", "教材库"],
  ["/tutor/material-links", "资料与学情"],
  ["/tutor/offline", "微课与实验"],
  ["/tutor/knowledge-map", "知识地图"],
  ["/tutor/knowledge-lessons", "Micro lessons"],
  ["/tutor/kp", "Knowledge point"],
  ["/tutor/badges", "Growth badges"],
  ["/tutor/canvas", "Whole paper"],
  ["/tutor/mistakes", "Mistake notebook"],
  ["/tutor/boost", "Weak spot boost"],
  ["/tutor/worksheet", "Practice sheet"],
  ["/tutor/training", "Today's training"],
  ["/tutor/practice", "Practice center"],
  ["/tutor/calendar", "学习日历"],
  ["/tutor/notebook", "笔记与复习"],
  ["/tutor/plan", "Study plan"],
  ["/tutor/books", "Review books"],
  ["/tutor/reading", "Reading"],
  ["/tutor/writing", "Writing"],
  ["/tutor/courseware/player", "Lesson player"],
  ["/tutor/courseware", "Problem lessons"],
  ["/tutor/experiments", "Do experiments"],
  ["/tutor/report", "Parent report"],
  ["/tutor/settings", "Settings"],
  ["/tutor", "Today's study"],
];

export default function TutorShell({ children }: { children: React.ReactNode }) {
  const { t } = useTranslation();
  const router = useRouter();
  const pathname = usePathname();
  const role = useSessionRole();
  const [expanded, setExpanded] = useState(true);
  const [section, setSection] = useState<string | null>(null);
  useEffect(() => {
    setSection(null);
    if (window.innerWidth < 1120) setExpanded(false);
  }, [pathname]);
  const { activeProfile, loading: profileLoading } = useTutorProfile();
  const featureFlags = useFeatureFlags();
  const visibleNavGroups = useMemo(
    () =>
      NAV_GROUPS.map((group) => ({
        ...group,
        items: group.items.filter((item) => {
          if (item.href === "/tutor/knowledge-lessons") return featureFlags.knowledgeMicroLessons;
          if (item.href === "/tutor/courseware") {
            // 微课开启时题目课件入口在微课页内；微课关闭时单独保留本地题目课件库。
            return featureFlags.problemVideoLessonUi && !featureFlags.knowledgeMicroLessons;
          }
          if (item.href === "/tutor/experiments") return featureFlags.tutorExperiments;
          if (item.href === "/tutor/materials") return featureFlags.tutorMaterials;
          if (item.href === "/tutor/practice") return featureFlags.tutorPracticeCenter;
          if (item.href === "/tutor/plan") return featureFlags.tutorLearningPlan;
          if (item.href === "/tutor/books") return featureFlags.tutorBooks;
          if (item.href === "/tutor/reading") return featureFlags.tutorReadingCenter;
          if (item.href === "/tutor/writing") return featureFlags.tutorWriting;
          return true;
        }),
      })).filter((group) => group.items.length > 0),
    [
      featureFlags.knowledgeMicroLessons,
      featureFlags.problemVideoLessonUi,
      featureFlags.tutorPracticeCenter,
      featureFlags.tutorLearningPlan,
      featureFlags.tutorBooks,
      featureFlags.tutorReadingCenter,
      featureFlags.tutorWriting,
      featureFlags.tutorExperiments,
      featureFlags.tutorMaterials,
    ],
  );
  const [navCounts, setNavCounts] = useState({ due: 0, pending: 0, open: 0 });
  // 任务提示按"版本号"重算：初次与每次事件都只是把版本 +1，渲染期再去读本地
  // 存储。effect 体内直接 setTaskNotice 会多一次级联渲染（React Compiler 会
  // 因此跳过整个组件的优化）。
  const [tasksTick, setTasksTick] = useState(0);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [companionOpen, setCompanionOpen] = useState(false);
  useEffect(() => {
    try {
      if (localStorage.getItem("linktutor.companion") === "expanded") setCompanionOpen(true);
    } catch { /* The coach can still be opened for this visit. */ }
  }, []);
  const activeProfileId = activeProfile?.id;

  // 用 promise 链而不是 async/await：setState 落在 .then 里，effect 直接调用
  // 它就只是"发起请求"，不会被当成 effect 体内的同步 setState（那会多渲染一帧）。
  const loadNavCounts = useCallback(
    () =>
      listMistakes(activeProfileId)
        .then((list) => {
          const now = Date.now() / 1000;
          const active = list.filter((mistake) => mistake.status === "active");
          setNavCounts({
            due: active.filter(
              (mistake) =>
                !mistake.repetition?.next_review_at ||
                mistake.repetition.next_review_at <= now,
            ).length,
            pending: active.filter((mistake) => mistake.needs_review).length,
            // 错题本徽标与首页「待订正」统一：都指全部 active 错题。
            // 等家长确认的数量仍保留在 pending，供 aria/tooltip 细看。
            open: active.length,
          });
        })
        .catch(() => {
          /* 导航徽标失败不阻塞页面；保留上一次数字，避免闪成 0。 */
        }),
    [activeProfileId],
  );

  const isLock = pathname === "/tutor/lock";
  const isProfiles = pathname === "/tutor/profiles";
  // 未选身份也要放行的页面。门口那张「还差一步：接入模型」卡片直接链到
  // /tutor/settings（2026-12-10 用户实测「点了没反应」）：只放行 isLock 时，
  // 跳过去第一帧就被下面的守卫 replace 回 /tutor/lock，看起来像点不动。
  // 设置页只有模型 / OCR / 备份这些配置项，不含孩子数据，未选身份放行是安全的。
  const isConfigOnly = pathname?.startsWith("/tutor/settings") ?? false;
  const isBare = isLock || isProfiles;
  // 身份来自 sessionStorage：没身份时先出骨架，等上面的兜底 effect 送去锁屏。
  const ready = isLock || isConfigOnly || !!role;

  // 主题兜底（2026-11-18）：ThemeScript 已在首帧前按路径锁定，但客户端
  // 路由从产品其它页进入 /tutor 时脚本不会再跑；挂载时再校准一次。
  useEffect(() => {
    const d = document.documentElement;
    d.classList.remove("dark", "theme-glass", "theme-snow");
    d.setAttribute("data-lt-theme", "paper");
    d.style.colorScheme = "light";
  }, []);

  // 离开家长视图（包括整页刷新/直接改 URL）即降回孩子身份：
  // 家长页卸载钩子只能覆盖客户端路由，这里按路径兜底。
  useEffect(() => {
    if (!pathname) return;
    const parentArea = pathname === "/tutor/parent" || pathname === "/tutor/report";
    if (parentArea) return;
    if (sessionStorage.getItem("linkey-role") === "parent") {
      sessionStorage.setItem("linkey-role", "student");
    }
  }, [pathname]);

  // 导航徽标：今日训练显示“现在到期”，错题本显示 active 错题总数。
  // 每次换页/回到窗口刷新一次，避免训练完回到首页仍显示旧数字。
  useEffect(() => {
    if (isBare) return;
    void loadNavCounts();
    const refresh = () => void loadNavCounts();
    window.addEventListener("focus", refresh);
    window.addEventListener("linkey-mistakes-changed", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
      window.removeEventListener("linkey-mistakes-changed", refresh);
    };
  }, [isBare, loadNavCounts, pathname]);

  // 生成任务完成提示：变式等长任务不锁在弹窗里；完成/失败后右下角出现，
  // 点开跳到对应页面，已读后不再重复。
  useEffect(() => {
    if (isBare) return;
    const bump = () => setTasksTick((v) => v + 1);
    window.addEventListener(TASKS_EVENT, bump);
    window.addEventListener("storage", bump);
    window.addEventListener("focus", bump);
    return () => {
      window.removeEventListener(TASKS_EVENT, bump);
      window.removeEventListener("storage", bump);
      window.removeEventListener("focus", bump);
    };
  }, [isBare, pathname]);

  const taskNotice: LocalTask | null = useMemo(
    () => unreadTasks()[0] ?? null,
    // pathname 进依赖：换页也重算一次（与原先的"每次换页/回窗刷新"一致）
    [tasksTick, pathname],
  );

  // 全局快捷搜索：Ctrl/Cmd+K 与参考总览页一致；Esc 关闭。
  useEffect(() => {
    if (isBare) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing || event.keyCode === 229) return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      } else if (event.key === "Escape") {
        setPaletteOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isBare]);

  const toggleCompanion = () => {
    setCompanionOpen((value) => {
      const next = !value;
      try {
        localStorage.setItem("linktutor.companion", next ? "expanded" : "collapsed");
      } catch {
        /* 忽略 */
      }
      return next;
    });
  };

  useEffect(() => {
    if (isLock || isConfigOnly) return;
    // 直接读实时值：hydration 首帧的 role 还是服务端快照，不能拿它判断。
    if (!readSessionRole()) router.replace("/tutor/lock");
  }, [isLock, isConfigOnly, pathname, router]);

  // 窄窗自动折叠（2026-11-21 UI 评审 P1）：侧栏固定 204px、主题无宽度断点，
  // 窗口 <1120px 时内容区被挤到换行挤压（960px 下过程模式条实测）。窄窗
  // 自动收成图标轨，窗口恢复时按用户保存的偏好展开。
  useEffect(() => {
    const apply = () => {
      if (window.innerWidth < 1120) {
        setExpanded(false);
        return;
      }
      try {
        const saved = localStorage.getItem("linktutor.sidebar");
        setExpanded(saved !== "collapsed");
      } catch {
        setExpanded(true);
      }
    };
    apply();
    window.addEventListener("resize", apply);
    return () => window.removeEventListener("resize", apply);
  }, []);

  const toggle = () => {
    setExpanded((v) => {
      const next = !v;
      try {
        localStorage.setItem("linktutor.sidebar", next ? "expanded" : "collapsed");
      } catch {
        /* 忽略 */
      }
      return next;
    });
  };

  if (isBare) return <>{children}</>;

  if (!ready) {
    return (
      <div className="flex h-dvh items-center justify-center bg-[var(--background)]">
        <Loader2 size={18} className="animate-spin text-[var(--muted-foreground)]" />
      </div>
    );
  }

  const titleKey = TITLES.find(([href]) => pathname === href || pathname.startsWith(href + "/"))?.[1];
  const title = titleKey ? t(titleKey) : "LinKey";
  const companionExcluded = [
    "/tutor/chat",
    "/tutor/canvas",
    "/tutor/capture",
    "/tutor/parent",
    "/tutor/report",
    "/tutor/settings",
    "/tutor/lock",
    "/tutor/profiles",
    "/tutor/courseware/player",
    "/tutor/experiments",
  ].some((area) => pathname.startsWith(area));
  const showCompanion = role === "student" && !companionExcluded;

  const isCurrent = (href: string): boolean => {
    const aliases: Record<string, string[]> = {
      papers: ["paper", "canvas", "capture"],
      practice: ["worksheet", "boost"],
      plan: ["badges"],
    };
    if (aliases[href.slice(7)]?.includes(pathname.split("/")[2])) return true;
    // 资料架仍包含教材库子页；知识地图已上提为独立入口，不再算资料架子页。
    const shelfChild =
      href === "/tutor/materials" &&
      ["/tutor/knowledge", "/tutor/material-links"].some(
        (area) => pathname === area || pathname.startsWith(`${area}/`),
      );
    // 微课是一个栏目：知识点微课库 + 知识点详情 + 题目课件 + 播放器都归它高亮。
    const lessonChild =
      href === "/tutor/knowledge-lessons" &&
      ["/tutor/courseware", "/tutor/kp"].some(
        (area) => pathname === area || pathname.startsWith(`${area}/`),
      );
    return pathname === href ||
      (href !== "/tutor" && pathname.startsWith(href + "/")) ||
      shelfChild ||
      lessonChild;
  };
  const currentSection = visibleNavGroups.find(group => group.items.some(item => isCurrent(item.href)))?.key;
  const renderNav = ({ href, label, icon: Icon, tone }: (typeof NAV_GROUPS)[number]["items"][number]) => {
    const labelText = t(label);
    const active = isCurrent(href);
    // 错题本徽标 = active 错题总数，与首页「待订正」同口径；
    // 今日训练徽标 = 到期数，与首页「今日训练」同口径。
    const badge =
      href === "/tutor/training"
        ? navCounts.due
        : href === "/tutor/mistakes"
          ? navCounts.open
          : 0;
    const ariaLabel =
      badge > 0
        ? href === "/tutor/training"
          ? t("{{label}}, {{n}} due for review", { label: labelText, n: badge })
          : t("{{label}}, {{n}} mistakes to review", { label: labelText, n: badge })
        : labelText;
    const item = (
      <Link
        href={href}
        prefetch={false}
        aria-label={ariaLabel}
        aria-current={active ? "page" : undefined}
        data-active={active ? "true" : undefined}
        onClick={href === "/tutor/chat" ? () => startAskQuestion() : undefined}
        className={`lt-nav-btn ${expanded ? "w-full" : "w-[40px] justify-center px-0"}`}
      >
        <span className="lt-nav-tile relative" style={{ ["--tile" as string]: tone }}>
          <Icon size={15} strokeWidth={1.9} />
          {!expanded && badge > 0 ? (
            <span className="absolute -right-1.5 -top-1.5 grid h-[15px] min-w-[15px] place-items-center rounded-full bg-[#e15b38] px-1 text-[9px] font-bold leading-none text-white shadow">
              {badge > 99 ? "99+" : badge}
            </span>
          ) : null}
        </span>
        {expanded ? <span className="lt-nav-label">{labelText}</span> : null}
        {expanded && badge > 0 ? (
          <span className="ml-auto shrink-0 rounded-full bg-[rgba(240,125,79,0.18)] px-1.5 py-px text-[10px] font-semibold tabular-nums text-[#ffb08f]">
            {badge > 99 ? "99+" : badge}
          </span>
        ) : null}
      </Link>
    );
    return expanded ? (
      <div key={href}>{item}</div>
    ) : (
      <Tooltip key={href} label={ariaLabel} side="right">
        {item}
      </Tooltip>
    );
  };

  return (
    <div className="lt-app flex h-dvh w-full bg-[var(--background)] text-[var(--foreground)]">
      <a href="#lk-main" className="lk-skip">跳到主要内容</a>
      <nav
        aria-label={t("Study navigation")}
        className={`lt-sidebar flex flex-none flex-col py-3 transition-[width] duration-150 ${
          expanded ? "w-[204px] px-2.5" : "w-[58px] items-center"
        }`}
      >
        <div className={`mb-3 ${expanded ? "flex items-center gap-2 px-2" : "flex flex-col items-center gap-1.5"}`}>
          {expanded ? <Link href="/tutor" className="lt-brand-title min-w-0 flex-1" aria-label="LinKey 今日学习"><span className="lk-mark" aria-hidden="true"/>LinKey</Link> : null}
          <button
            type="button"
            onClick={toggle}
            aria-label={expanded ? t("Collapse navigation") : t("Expand navigation")}
            aria-expanded={expanded}
            title={expanded ? t("Collapse navigation") : t("Expand navigation")}
            className="grid h-7 w-7 shrink-0 place-items-center rounded-md text-[#a99b88] transition-colors hover:bg-white/10 hover:text-white"
          >
            {expanded ? <PanelLeftClose size={15} strokeWidth={1.8} /> : <PanelLeftOpen size={15} strokeWidth={1.8} />}
          </button>
        </div>

        <div className={`flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto lt-scroll ${expanded ? "" : "items-center"}`}>
          {visibleNavGroups.map(group => {
            if (group.key === "direct") return group.items.map(renderNav);
            if (!group.items.length) return null;
            const Icon = group.key === "practice" ? Dumbbell : group.key === "learn" ? BookOpen : LibraryBig;
            const open = expanded && (section ?? currentSection) === group.key;
            const title = t(group.title);
            return <div key={group.key} className="shrink-0">
              <button type="button" aria-label={title} title={title} aria-expanded={open}
                aria-controls={`nav-${group.key}`} data-active={currentSection === group.key && !open ? "true" : undefined}
                className={`lt-nav-btn ${expanded ? "w-full" : "w-[40px] justify-center px-0"}`}
                onClick={() => { setExpanded(true); setSection(open ? "" : group.key); }}>
                <span className="lt-nav-tile" style={{ "--tile": group.items[0].tone } as React.CSSProperties}><Icon size={17} /></span>
                {expanded && <><span className="lt-nav-label">{title}</span>
                  <ChevronRight size={14} className={`ml-auto transition-transform ${open ? "rotate-90" : ""}`} /></>}
              </button>
              <div hidden={!open} id={`nav-${group.key}`} className="lk-subnav">
                {open && group.items.map(renderNav)}
              </div>
            </div>;
          })}
        </div>

        <div className={`mt-2 flex flex-col gap-1 border-t border-[var(--lt-nav-line)] pt-2 ${expanded ? "" : "items-center"}`}>
          {role === "student" && renderNav({ href: "/tutor/lock", label: "家长入口", icon: PanelRight, tone: "#8edacb" })}
          {expanded ? (
            <>
              <Link
                href="/tutor/settings"
                prefetch={false}
                aria-label={t("Settings")}
                aria-current={pathname === "/tutor/settings" || pathname.startsWith("/tutor/settings/") ? "page" : undefined}
                data-active={pathname === "/tutor/settings" || pathname.startsWith("/tutor/settings/") ? "true" : undefined}
                className="lt-nav-btn w-full"
              >
                <span className="lt-nav-tile" style={{ ["--tile" as string]: "#a99b88" }}>
                  <Settings size={15} strokeWidth={1.9} />
                </span>
                <span className="lt-nav-label">{t("Settings")}</span>
              </Link>
              <Link href="/tutor/profiles" className="lt-nav-foot mt-2 block transition-colors hover:bg-white/10">
                <div className="flex items-center gap-2">
                  <span
                    className="grid h-7 w-7 flex-none place-items-center rounded-[9px] text-[12px] font-semibold text-white"
                    style={{ background: PROFILE_COLORS[activeProfile.color] || PROFILE_COLORS.coral }}
                  >
                    {activeProfile.name.slice(0, 1)}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[12px] font-semibold text-[#f3e8d7]">{activeProfile.name}</span>
                    <span className="block text-[10px] text-[rgba(239,230,216,0.5)]">{t("Switch learner profile")}</span>
                  </span>
                  <ChevronRight size={12} className="text-[rgba(239,230,216,0.4)]" />
                </div>
              </Link>
            </>
          ) : (
            <>
              <Tooltip label={t("Switch profile: {{name}}", { name: activeProfile.name })} side="right">
                <Link
                  href="/tutor/profiles"
                  prefetch={false}
                  aria-label={t("Switch profile: {{name}}", { name: activeProfile.name })}
                  className="lt-nav-btn mb-1 w-[40px] justify-center px-0"
                >
                  <span
                    className="grid h-[27px] w-[27px] place-items-center rounded-[9px] text-[12px] font-semibold text-white"
                    style={{ background: PROFILE_COLORS[activeProfile.color] || PROFILE_COLORS.coral }}
                  >
                    {activeProfile.name.slice(0, 1)}
                  </span>
                </Link>
              </Tooltip>
              <Tooltip label={t("Settings")} side="right">
                <Link href="/tutor/settings" prefetch={false} aria-label={t("Settings")} className="lt-nav-btn w-[40px] justify-center px-0">
                  <span className="lt-nav-tile" style={{ ["--tile" as string]: "#a99b88" }}>
                    <Settings size={15} strokeWidth={1.9} />
                  </span>
                </Link>
              </Tooltip>
            </>
          )}
        </div>
      </nav>

      <div className="flex min-w-0 flex-1">
        <div className="flex min-w-0 flex-1 flex-col">
        <header className="lt-topbar">
          {/* 全局返回（2026-11-21）：任何页面一步回上一页，不必绕左侧导航 */}
          <button
            type="button"
            aria-label={t("Back to previous page")}
            title={t("Back to previous page")}
            onClick={() => {
              if (typeof window !== "undefined" && window.history.length > 1) {
                router.back();
              } else {
                router.push("/tutor");
              }
            }}
            className="mr-2 grid h-7 w-7 flex-none place-items-center rounded-lg text-[var(--lt-muted)] transition-colors hover:bg-[var(--lt-surface-2)] hover:text-[var(--lt-ink)]"
          >
            <ArrowLeft size={15} strokeWidth={2} />
          </button>
          <span className="lt-topbar-title">{title}</span>
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            aria-label={t("Search knowledge points, lessons or features…")}
            title={t("Search knowledge points, lessons or features…")}
            className="lt-topbar-search"
          >
            <Search size={14} strokeWidth={1.9} className="shrink-0 opacity-60" />
            <span className="lt-topbar-search-text">{t("Search knowledge points, lessons or features…")}</span>
            <kbd className="lt-topbar-kbd">Ctrl K</kbd>
          </button>
          <span className="flex-1" />
          <PageGuide key={pathname} path={pathname} />
          <div className="lt-topbar-actions">
            {showCompanion ? (
              <Tooltip
                label={companionOpen ? t("Hide study coach") : t("Show study coach")}
                side="bottom"
              >
                <button
                  type="button"
                  aria-label={companionOpen ? t("Hide study coach") : t("Show study coach")}
                  aria-expanded={companionOpen}
                  onClick={toggleCompanion}
                  className="lt-topbar-icon-btn lt-companion-toggle"
                >
                  <PanelRight size={15} strokeWidth={1.9} />
                </button>
              </Tooltip>
            ) : null}
            <Tooltip label={t("Voice question")} side="bottom">
              <button
                type="button"
                aria-label={t("Voice question")}
                onClick={() => {
                  startAskQuestion();
                  router.push("/tutor/chat");
                }}
                className="lt-topbar-icon-btn"
              >
                <Mic size={15} strokeWidth={1.9} />
              </button>
            </Tooltip>
            <Tooltip
              label={
                navCounts.pending > 0
                  ? t("{{label}}, {{n}} pending confirmations", {
                      label: t("Mistake notebook"),
                      n: navCounts.pending,
                    })
                  : t("Mistake notebook")
              }
              side="bottom"
            >
              <Link
                href="/tutor/mistakes"
                prefetch={false}
                aria-label={
                  navCounts.pending > 0
                    ? t("{{label}}, {{n}} pending confirmations", {
                        label: t("Mistake notebook"),
                        n: navCounts.pending,
                      })
                    : t("Mistake notebook")
                }
                className="lt-topbar-icon-btn relative"
              >
                <Bell size={15} strokeWidth={1.9} />
                {navCounts.pending > 0 ? <span className="lt-topbar-dot" aria-hidden="true" /> : null}
              </Link>
            </Tooltip>
            <Tooltip label={t("Settings")} side="bottom">
              <Link href="/tutor/settings" prefetch={false} aria-label={t("Settings")} className="lt-topbar-icon-btn">
                <SlidersHorizontal size={15} strokeWidth={1.9} />
              </Link>
            </Tooltip>
            <Tooltip label={t("Switch learner profile")} side="bottom">
              <Link
                href="/tutor/profiles"
                prefetch={false}
                aria-label={t("Switch learner profile")}
                className="lt-topbar-avatar"
                style={{ background: PROFILE_COLORS[activeProfile.color] || PROFILE_COLORS.coral }}
              >
                {activeProfile.name.slice(0, 1)}
              </Link>
            </Tooltip>
          </div>
        </header>
        <main data-page={pathname.split("/")[2] || "home"} id="lk-main" tabIndex={-1} className="lt-bg relative min-h-0 flex-1 overflow-hidden">{children}{role === "student" && !profileLoading && <Reminder key={activeProfile.id} profile={activeProfile.id}/>}{!profileLoading && role === "student" && <Capture key={JSON.stringify([pathname,activeProfile.id])} profile={activeProfile.id}/>}</main>
        </div>
        {showCompanion && companionOpen ? (
          <TutorCompanionPanel onClose={toggleCompanion} />
        ) : null}
      </div>

      {paletteOpen ? (
        <TutorCommandPalette open onClose={() => setPaletteOpen(false)} />
      ) : null}

      {taskNotice ? (
        <button
          type="button"
          onClick={() => {
            markTaskSeen(taskNotice.id);
            if (taskNotice.kind === "variants" && taskNotice.ref) {
              // 变式页的 practice 弹窗只在首次挂载时打开；用整页跳转确保
              // 从任何页面点通知都能恢复，而不是被同位路由的 ref 挡住。
              window.location.assign(
                `/tutor/mistakes?practice=${encodeURIComponent(taskNotice.ref)}`,
              );
            } else {
              router.push("/tutor");
            }
          }}
          className="fixed bottom-4 right-4 z-[70] flex max-w-[min(360px,calc(100vw-24px))] items-center gap-2 rounded-2xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3.5 py-2.5 text-left shadow-[0_18px_44px_-24px_rgba(50,30,14,0.7)] transition-transform hover:-translate-y-0.5"
          aria-label={t("{{title}} {{status}}, tap to open", {
            title: taskNotice.title,
            status: t(taskNotice.status === "failed" ? "Generation failed" : "Ready"),
          })}
        >
          <span className={`grid h-8 w-8 flex-none place-items-center rounded-xl ${
            taskNotice.status === "failed"
              ? "bg-[rgba(197,58,44,0.1)] text-[var(--lt-coral)]"
              : "bg-[rgba(221,154,46,0.12)] text-[var(--lt-amber)]"
          }`}>
            <Sparkles size={15} />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[12px] font-medium text-[var(--lt-ink)]">
              {taskNotice.title}
            </span>
            <span className="block text-[10.5px] text-[var(--lt-muted)]">
              {taskNotice.status === "failed" ? t("Failed, tap to retry") : t("Done, tap to view")}
            </span>
          </span>
        </button>
      ) : null}
    </div>
  );
}
