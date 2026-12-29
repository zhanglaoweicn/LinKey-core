"use client";
/**
 * LinkTutor 全局快捷搜索（Ctrl/Cmd+K）。
 *
 * 参考 AI 家教总览的顶栏搜索：把「页面入口 + 常用动作」收进一个输入框，
 * 支持中英文关键词、图标化条目与键盘上下选择。只做客户端导航，不发请求。
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  BookX,
  CalendarCheck,
  Camera,
  Clapperboard,
  CornerDownLeft,
  Dumbbell,
  FileText,
  FlaskConical,
  History,
  Library,
  LibraryBig,
  Medal,
  MessageSquareText,
  Network,
  Search,
  Settings,
  X,
} from "lucide-react";
import { startAskQuestion } from "@/lib/ask-question";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";

interface PaletteRow {
  id: string;
  label: string;
  detail?: string;
  keywords: string;
  icon: React.ReactNode;
  run: () => void;
}

const glyph = (Icon: typeof Search) => <Icon size={15} strokeWidth={1.9} />;

export default function TutorCommandPalette({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const featureFlags = useFeatureFlags();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const trigger = document.activeElement;
    const timer = window.setTimeout(() => inputRef.current?.focus(), 20);
    return () => {
      window.clearTimeout(timer);
      if (trigger instanceof HTMLElement && trigger.isConnected && document.activeElement === document.body) {
        trigger.focus({ preventScroll: true });
      }
    };
  }, [open]);

  const rows = useMemo(() => {
    const go = (href: string) => () => router.push(href);
    const page = (
      id: string,
      label: string,
      href: string,
      icon: typeof Search,
      keywords: string,
    ): PaletteRow => ({
      id: `page:${id}`,
      label: t(label),
      keywords: `${label} ${keywords} ${href}`,
      icon: glyph(icon),
      run: go(href),
    });
    const pages: PaletteRow[] = [
      page("today", "Today's study", "/tutor", CalendarCheck, "首页 今日 总览 学习 today home dashboard"),
      page("chat", "Ask this question", "/tutor/chat", MessageSquareText, "问 讲题 对话 题目 chat ask tutor"),
      page("mistakes", "Mistake notebook", "/tutor/mistakes", BookX, "错题 错题本 错因 mistakes notebook wrong"),
      page("training", "Today's training", "/tutor/training", Dumbbell, "训练 复习 练习 training review"),
      page("practice", "Practice center", "/tutor/practice", Dumbbell, "题库 练习 出题 变式 刷题 practice bank quiz"),
      page("notebook", "笔记与复习", "/tutor/notebook", FileText, "摘录 自测 批改 笔记 notebook review"),
      page("calendar", "学习日历", "/tutor/calendar", CalendarCheck, "排期 到期 复习 calendar"),
      page("daily", "学习日报", "/tutor/calendar?panel=daily", FileText, "日报 实测 成绩"),
      page("coach", "伙伴记忆与提醒", "/tutor/calendar?panel=coach", Settings, "提醒 通知 记忆 偏好"),
      page("plan", "Study plan", "/tutor/plan", Network, "学习计划 掌握 路径 跳过已掌握 plan mastery"),
      page("lessons", "Micro lessons", "/tutor/knowledge-lessons", Clapperboard, "微课 知识点 视频课 lessons micro"),
      page("courseware", "Problem lessons", "/tutor/courseware", Clapperboard, "题目课件 解题课件 生成课件 problem lessons courseware"),
      page("experiments", "Do experiments", "/tutor/experiments", FlaskConical, "做实验 实验 探究 互动实验 experiments lab"),
      page("map", "Knowledge map", "/tutor/knowledge-map", Network, "知识图谱 知识地图 先修 map graph"),
      page("papers", "Test papers", "/tutor/papers", Library, "试卷 卷子 题库 papers exam"),
      page("materials", "Material shelf", "/tutor/materials", LibraryBig, "资料 教材 书架 materials books shelf"),
      page("books", "Review books", "/tutor/books", LibraryBig, "复习书 错题书 讲义 books review"),
      page("reading", "Reading", "/tutor/reading", LibraryBig, "阅读 读书 朗读 reading"),
      page("writing", "Writing", "/tutor/writing", FileText, "写作 作文 批改 润色 writing"),
      page("history", "Chat history", "/tutor/history", History, "历史 对话记录 chat history"),
      page("capture", "Capture a full page", "/tutor/capture", Camera, "拍照 导入 试卷 上传 capture import photo"),
      page("worksheet", "Practice sheet", "/tutor/worksheet", FileText, "练习卷 组卷 打印 worksheet print"),
      page("badges", "Growth badges", "/tutor/badges", Medal, "徽章 成就 打卡 badges achievement"),
      page("parent", "Parent view", "/tutor/parent", CalendarCheck, "家长 视图 确认 parent"),
      page("report", "Parent report", "/tutor/report", FileText, "学情 报告 周报 report"),
      page("settings", "Settings", "/tutor/settings", Settings, "设置 模型 配置 settings model config"),
    ];
    const actions: PaletteRow[] = [
      {
        id: "action:ask",
        label: t("Ask about a problem"),
        detail: t("Ask this question"),
        keywords: "问一道题 提问 语音 拍照 ask question voice",
        icon: glyph(MessageSquareText),
        run: () => {
          startAskQuestion();
          router.push("/tutor/chat");
        },
      },
      {
        id: "action:capture",
        label: t("Capture a full page / import a paper"),
        detail: t("Capture a full page"),
        keywords: "拍照 上传 导入试卷 拍整页 capture import paper",
        icon: glyph(Camera),
        run: go("/tutor/capture"),
      },
      {
        id: "action:worksheet",
        label: t("Build a practice sheet"),
        detail: t("Practice sheet"),
        keywords: "组卷 练习卷 打印 薄弱 错题 worksheet practice",
        icon: glyph(FileText),
        run: go("/tutor/worksheet?plan=weak&count=12"),
      },
    ];
    const visiblePages = pages.filter((row) => {
      if (row.id === "page:lessons") return featureFlags.knowledgeMicroLessons;
      if (row.id === "page:courseware") {
        return featureFlags.problemVideoLessonUi && !featureFlags.knowledgeMicroLessons;
      }
      if (row.id === "page:experiments") return featureFlags.tutorExperiments;
      if (row.id === "page:materials") return featureFlags.tutorMaterials;
      if (row.id === "page:practice") return featureFlags.tutorPracticeCenter;
      if (row.id === "page:plan") return featureFlags.tutorLearningPlan;
      if (row.id === "page:books") return featureFlags.tutorBooks;
      if (row.id === "page:reading") return featureFlags.tutorReadingCenter;
      if (row.id === "page:writing") return featureFlags.tutorWriting;
      return true;
    });
    return { pages: visiblePages, actions };
  }, [
    router,
    t,
    featureFlags.knowledgeMicroLessons,
    featureFlags.problemVideoLessonUi,
    featureFlags.tutorPracticeCenter,
    featureFlags.tutorLearningPlan,
    featureFlags.tutorBooks,
    featureFlags.tutorReadingCenter,
    featureFlags.tutorWriting,
    featureFlags.tutorExperiments,
    featureFlags.tutorMaterials,
  ]);

  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const match = (row: PaletteRow) =>
      !q || `${row.label} ${row.detail ?? ""} ${row.keywords}`.toLowerCase().includes(q);
    return [
      { key: "actions", title: t("Quick actions"), items: rows.actions.filter(match) },
      { key: "pages", title: t("Pages"), items: rows.pages.filter(match) },
    ].filter((group) => group.items.length > 0);
  }, [query, rows, t]);

  const flat = useMemo(() => groups.flatMap((group) => group.items), [groups]);
  const current = Math.min(active, Math.max(0, flat.length - 1));

  useEffect(() => {
    listRef.current
      ?.querySelector(`[data-index="${current}"]`)
      ?.scrollIntoView?.({ block: "nearest" });
  }, [current]);

  const run = (row: PaletteRow | undefined) => {
    if (!row) return;
    onClose();
    row.run();
  };

  if (!open || typeof document === "undefined") return null;

  let index = -1;
  return createPortal(
    <div
      className="lt-app lt-palette-backdrop"
      onPointerDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("Search knowledge points, lessons or features…")}
        className="lt-palette"
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
          if (event.key === "Escape") {
            event.preventDefault();
            onClose();
          } else if (event.key === "Tab") {
            event.preventDefault();
            const input = inputRef.current;
            const close = event.currentTarget.querySelector<HTMLButtonElement>(".lt-palette-esc");
            (document.activeElement === input ? close : input)?.focus();
          }
        }}
      >
        <div className="lt-palette-field">
          <Search size={16} strokeWidth={1.9} className="shrink-0 opacity-55" />
          <input
            ref={inputRef}
            value={query}
            role="combobox"
            aria-label={t("Search knowledge points, lessons or features…")}
            aria-expanded
            aria-controls="lt-palette-results"
            aria-activedescendant={flat[current] ? `lt-palette-${current}` : undefined}
            placeholder={t("Search knowledge points, lessons or features…")}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
            }}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
              if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                event.preventDefault();
                if (!flat.length) return;
                const step = event.key === "ArrowDown" ? 1 : -1;
                setActive((current + step + flat.length) % flat.length);
              } else if (event.key === "Enter") {
                event.preventDefault();
                run(flat[current]);
              }
            }}
          />
          <button
            type="button"
            onClick={onClose}
            aria-label={t("Close")}
            className="lt-palette-esc"
          >
            <X size={13} />
          </button>
        </div>
        <div ref={listRef} id="lt-palette-results" role="listbox" className="lt-palette-results">
          {groups.map((group) => (
            <div key={group.key} role="group" aria-label={group.title}>
              <div className="lt-palette-group">{group.title}</div>
              {group.items.map((row) => {
                index += 1;
                const position = index;
                return (
                  <button
                    key={row.id}
                    id={`lt-palette-${position}`}
                    data-index={position}
                    data-active={position === current ? "true" : "false"}
                    type="button"
                    role="option"
                    tabIndex={-1}
                    aria-selected={position === current}
                    onPointerMove={() => {
                      if (position !== current) setActive(position);
                    }}
                    onClick={() => run(row)}
                    className="lt-palette-item"
                  >
                    <span className="lt-palette-icon">{row.icon}</span>
                    <span className="min-w-0 flex-1 text-left">
                      <span className="block truncate text-[12.5px] font-medium text-[var(--lt-ink)]">{row.label}</span>
                      {row.detail && row.detail.trim() !== row.label.trim() ? (
                        <span className="block truncate text-[10.5px] text-[var(--lt-muted)]">{row.detail}</span>
                      ) : null}
                    </span>
                    {position === current ? (
                      <CornerDownLeft size={13} strokeWidth={1.8} className="shrink-0 opacity-45" />
                    ) : null}
                  </button>
                );
              })}
            </div>
          ))}
          {!flat.length ? (
            <p className="lt-palette-empty">{t("Nothing matches")}</p>
          ) : null}
        </div>
        <div className="lt-palette-hints" aria-hidden="true">
          <span><kbd>↑</kbd><kbd>↓</kbd> {t("navigation.paletteSelect")}</span>
          <span><kbd>↵</kbd> {t("navigation.paletteOpen")}</span>
          <span><kbd>esc</kbd> {t("navigation.paletteClose")}</span>
        </div>
      </div>
    </div>,
    document.body,
  );
}
