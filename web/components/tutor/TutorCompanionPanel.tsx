"use client";
import {TodayReviews} from "@/components/tutor/ReviewTools";
/**
 * 学习教练侧栏（2026-12-18，参考同类学习平台常驻 AI 助手栏的交互）。
 *
 * 与 StudyFetch 的右侧聊天面板同构：任何学习页面都能看到、点击建议问题或
 * 自己输入，然后带着上下文跳到 /tutor/chat。这里不直接聊天，只负责“把问题
 * 交接给讲题页”，避免每个页面各写一套 AI 入口。
 */

import { useMemo, useState, type FormEvent } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  History,
  Lightbulb,
  ListTodo,
  MessageSquareText,
  Sparkles,
  Target,
  X,
} from "lucide-react";
import { setPendingPromptPayload } from "@/lib/pending-prompt";
import Tooltip from "@/shared/ui/Tooltip";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";

type CompanionIcon = typeof Sparkles;

interface CompanionSuggestion {
  labelKey: string;
  promptKey: string;
  tone: string;
  icon: CompanionIcon;
}

interface CompanionContextDef {
  nameKey: string;
  titleKey: string;
  subKey: string;
  match: (pathname: string) => boolean;
  suggestions: CompanionSuggestion[];
}

const TONES = {
  lilac: "#c58ce0",
  lemon: "#c9b44a",
  lime: "#6f9c3a",
  aqua: "#4d9da8",
  coral: "#e15b38",
  indigo: "#6b7de0",
};

const CONTEXTS: CompanionContextDef[] = [
  {
    nameKey: "学习日历", titleKey: "先复习哪一项？", subKey: "选择日期查看安排，练完后用自评调整下一次复习。",
    match: p => p === "/tutor/calendar",
    suggestions: [],
  },
  {
    nameKey: "笔记与复习", titleKey: "试着讲给我听", subKey: "打开笔记里的智能自测，答完再核对自己的理解。",
    match: p => p === "/tutor/notebook",
    suggestions: [{ labelKey:"练习复述",promptKey:"请先问我正在学的知识点，再引导我用自己的话复述。每次只问一个问题。",tone:TONES.aqua,icon:Target }],
  },
  {
    nameKey: "Today's study",
    titleKey: "What should we start with tonight?",
    subKey: "Tell me where you're stuck, or pick a direction below.",
    match: (p) => p === "/tutor" || p === "/tutor/",
    suggestions: [
      {
        labelKey: "Plan my 20 minutes",
        promptKey:
          "Please arrange a 20-minute study order for tonight based on my mistakes and due reviews, and explain why each step comes in that order.",
        tone: TONES.lilac,
        icon: ListTodo,
      },
      {
        labelKey: "Find my weak spots",
        promptKey:
          "Please analyze my recent mistakes, pick the two weak spots to tackle first, and give me one concrete practice suggestion.",
        tone: TONES.coral,
        icon: Target,
      },
      {
        labelKey: "Teach me a review method",
        promptKey:
          "Please explain a simple review method for a middle-school student in plain words, with one example.",
        tone: TONES.lime,
        icon: Lightbulb,
      },
      {
        labelKey: "Give me a similar problem",
        promptKey:
          "Based on my recent mistakes, give me one similar practice problem without the answer yet.",
        tone: TONES.aqua,
        icon: MessageSquareText,
      },
    ],
  },
  {
    nameKey: "Mistake notebook",
    titleKey: "Which mistake should we tackle first?",
    subKey: "I can pick the most valuable ones and walk through the method with you.",
    match: (p) => p.startsWith("/tutor/mistakes") || p.startsWith("/tutor/boost"),
    suggestions: [
      {
        labelKey: "Pick 3 for me",
        promptKey:
          "Pick the three mistakes I should tackle first, sorted by mastery from low to high, and explain why.",
        tone: TONES.coral,
        icon: Target,
      },
      {
        labelKey: "Spot the pattern",
        promptKey:
          "Summarize the error patterns that repeat in my recent mistakes in three points.",
        tone: TONES.indigo,
        icon: Sparkles,
      },
      {
        labelKey: "Make a variant",
        promptKey:
          "Create one variant problem for my weakest knowledge point without revealing the answer.",
        tone: TONES.lime,
        icon: MessageSquareText,
      },
    ],
  },
  {
    nameKey: "Today's training",
    titleKey: "Stuck? Let's think it through together.",
    subKey: "Tell me what you've tried; I'll only give the next step.",
    match: (p) => p.startsWith("/tutor/training"),
    suggestions: [
      {
        labelKey: "Give me a hint",
        promptKey: "Give me only the first hint for this problem, not the answer.",
        tone: TONES.lemon,
        icon: Lightbulb,
      },
      {
        labelKey: "Check my step",
        promptKey:
          "Check whether my current step is on the right track and tell me what to do next.",
        tone: TONES.aqua,
        icon: MessageSquareText,
      },
    ],
  },
  {
    nameKey: "Material shelf",
    titleKey: "What would you like to read today?",
    subKey: "Open a material and I can summarize it, explain it, or make questions from it.",
    match: (p) => p.startsWith("/tutor/materials"),
    suggestions: [
      {
        labelKey: "Summarize this material",
        promptKey:
          "Summarize the core content of this material in three key points.",
        tone: TONES.lilac,
        icon: BookOpen,
      },
      {
        labelKey: "Make questions from it",
        promptKey:
          "Create three comprehension questions from this material without the answers yet.",
        tone: TONES.aqua,
        icon: MessageSquareText,
      },
    ],
  },
  {
    nameKey: "Test papers",
    titleKey: "Got a paper? Let's break it down.",
    subKey: "Upload or open a paper, and I'll help you go through each problem.",
    match: (p) =>
      p.startsWith("/tutor/papers") ||
      p.startsWith("/tutor/paper") ||
      p.startsWith("/tutor/canvas"),
    suggestions: [
      {
        labelKey: "Plan this paper",
        promptKey:
          "I have a test paper. Tell me which problems to start with and how to review them.",
        tone: TONES.lilac,
        icon: BookOpen,
      },
      {
        labelKey: "Explain a problem",
        promptKey:
          "I want to understand one mistake on my paper. Walk me through the method step by step.",
        tone: TONES.coral,
        icon: MessageSquareText,
      },
    ],
  },
  {
    nameKey: "Micro lessons",
    titleKey: "What would you like to understand today?",
    subKey: "Pick a topic; I can explain it, quiz you, or make a short plan.",
    match: (p) =>
      p.startsWith("/tutor/knowledge-lessons") ||
      p.startsWith("/tutor/knowledge-map") ||
      p.startsWith("/tutor/kp/") ||
      p.startsWith("/tutor/courseware"),
    suggestions: [
      {
        labelKey: "Explain a concept",
        promptKey: "Explain this knowledge point with an everyday example:",
        tone: TONES.lilac,
        icon: Lightbulb,
      },
      {
        labelKey: "Quiz me",
        promptKey:
          "Give me three questions on this knowledge point from easy to hard, without the answers yet.",
        tone: TONES.aqua,
        icon: MessageSquareText,
      },
      {
        labelKey: "Learning path",
        promptKey:
          "Plan a learning order for this knowledge point, with one small goal for each step.",
        tone: TONES.lime,
        icon: ListTodo,
      },
    ],
  },
];

const GENERIC_CONTEXT: CompanionContextDef = {
  nameKey: "Today's study",
  titleKey: "How can I help you learn today?",
  subKey: "Ask me to plan, explain, or quiz you on anything you're studying.",
  match: () => true,
  suggestions: [
    {
      labelKey: "Make a study plan",
      promptKey:
        "Make a 20-minute study plan for today and tell me what to do first.",
      tone: TONES.lilac,
      icon: ListTodo,
    },
    {
      labelKey: "Find my weak spots",
      promptKey:
        "Please analyze my recent mistakes, pick the two weak spots to tackle first, and give me one concrete practice suggestion.",
      tone: TONES.coral,
      icon: Target,
    },
  ],
};

function CompanionMascot() {
  return (
    <svg viewBox="0 0 64 64" className="h-full w-full" aria-hidden="true">
      <ellipse cx="32" cy="55" rx="17" ry="3.6" fill="#bcf887" opacity="0.85" />
      <path
        d="M32 9.5 L37.2 22.4 L51.2 23 L40.4 32.2 L44.1 45.8 L32 37.4 L19.9 45.8 L23.6 32.2 L12.8 23 L26.8 22.4 Z"
        fill="#fffdf7"
        stroke="#241f1a"
        strokeWidth="2.1"
        strokeLinejoin="round"
      />
      <circle cx="27.2" cy="28.3" r="1.8" fill="#241f1a" />
      <circle cx="36.8" cy="28.3" r="1.8" fill="#241f1a" />
      <path
        d="M28.6 33.1 Q32 36 35.4 33.1"
        fill="none"
        stroke="#241f1a"
        strokeWidth="1.9"
        strokeLinecap="round"
      />
      <path
        d="M52 11.5 L53.8 15.2 L57.5 17 L53.8 18.8 L52 22.5 L50.2 18.8 L46.5 17 L50.2 15.2 Z"
        fill="#e15b38"
        opacity="0.82"
      />
    </svg>
  );
}

export default function TutorCompanionPanel({ onClose }: { onClose: () => void }) {
  const pathname = usePathname() || "/tutor";
  const router = useRouter();
  const { t } = useTranslation();
  const [draft, setDraft] = useState("");

  const context = useMemo(
    () => CONTEXTS.find((item) => item.match(pathname)) ?? GENERIC_CONTEXT,
    [pathname],
  );

  const handoff = (prompt: string) => {
    const text = prompt.trim();
    if (!text) return;
    setPendingPromptPayload({
      text,
      capability: "chat",
      autoSend: true,
      tools: [],
    });
    router.push("/tutor/chat");
  };

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text) return;
    setDraft("");
    handoff(text);
  };

  return (
    <aside className="lt-companion lt-scroll" aria-label={t("Study coach")}>
      <div className="lt-companion-top">
        <span className="lt-companion-kicker">
          <Sparkles size={12} strokeWidth={2} />
          {t("Study coach")}
        </span>
        <div className="flex items-center gap-1">
          <Link href="/tutor/history" prefetch={false} className="lt-companion-history">
            <History size={12} strokeWidth={1.9} />
            {t("History")}
          </Link>
          <Tooltip label={t("Close study coach")} side="bottom">
            <button
              type="button"
              onClick={onClose}
              aria-label={t("Close study coach")}
              className="lt-companion-close"
            >
              <X size={14} strokeWidth={1.9} />
            </button>
          </Tooltip>
        </div>
      </div>

      {pathname !== "/tutor" && <TodayReviews compact/>}
      <div className="lt-companion-hero">
        <div className="lt-companion-avatar">
          <CompanionMascot />
        </div>
        <h2 className="lt-companion-title">{t(context.titleKey)}</h2>
        <p className="lt-companion-sub">{t(context.subKey)}</p>
      </div>

      <div className="lt-companion-suggestions">
        {(pathname === "/tutor/calendar" || pathname === "/tutor/notebook") && <>
          <Link className="lt-companion-chip" href="/tutor/calendar?panel=daily"><ListTodo size={16}/>查看学习日报</Link>
          <Link className="lt-companion-chip" href="/tutor/knowledge-map"><Target size={16}/>查看笔记掌握度</Link>
        </>}
        {context.suggestions.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.labelKey}
              type="button"
              onClick={() => handoff(t(item.promptKey))}
              className="lt-companion-chip"
            >
              <span
                className="lt-companion-chip-icon"
                style={{ ["--chip-tone" as string]: item.tone }}
              >
                <Icon size={13} strokeWidth={1.9} />
              </span>
              <span className="min-w-0 flex-1 text-left">{t(item.labelKey)}</span>
              <ArrowUpRight size={12} strokeWidth={1.8} className="lt-companion-chip-arrow" />
            </button>
          );
        })}
      </div>

      <div className="lt-companion-spacer" />

      <form className="lt-companion-composer" onSubmit={onSubmit}>
        <span className="lt-companion-context">
          <span className="lt-companion-context-dot" aria-hidden="true" />
          {t(context.nameKey)}
        </span>
        <div className="lt-companion-input-row">
          <input data-voice="off"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder={t("Ask your study coach anything…")}
            aria-label={t("Ask your study coach anything…")}
            className="lt-companion-input"
          />
          <Tooltip label={t("Send")} side="top">
            <button
              type="submit"
              disabled={!draft.trim()}
              aria-label={t("Send")}
              className="lt-companion-send"
            >
              <ArrowUp size={14} strokeWidth={2.2} />
            </button>
          </Tooltip>
        </div>
        <TutorInputAssist
          className="mt-1.5"
          compact
          onText={(text) => setDraft((prev) => `${prev}${prev ? " " : ""}${text}`)}
        />
      </form>
    </aside>
  );
}
