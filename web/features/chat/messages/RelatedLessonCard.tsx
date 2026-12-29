"use client";
/**
 * 解题后的“现成课件”关联卡。
 *
 * 对话解题完成后，匹配云端公共题目题库里的**同题视频课件**：
 *   - 命中：末尾展示「本题视频课件」入口，秒开云端播放器；
 *   - 未命中：若有知识点微课则展示「相关微课」；两者都没有时不渲染。
 *
 * “生成课件”只在消息操作行（ChatMessageList 的生成课件按钮）出现一处；
 * 这里不再重复放置生成入口，避免同一动作出现两个按钮。
 *
 * 数据来源：
 *   - /api/homework/video-lessons/question-bank/match?q=<题干>（同题精确匹配）
 *   - /api/knowledge-cards/builtin-lessons/match?q=<题干>（相关知识微课，兜底）
 * 只在最后一条完成的助手消息上挂载（ChatMessageList 控制），滚动历史不触发请求。
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { Clapperboard, Zap } from "lucide-react";
import { apiFetch } from "@/shared/api/client";
import { visibleQuestionText } from "@/lib/visible-user-content";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";

interface MatchResult {
  hit: boolean;
  card_id?: string;
  title?: string;
  subject?: string;
  grade?: string;
  turn_id?: string;
  url?: string;
}

interface ProblemMatchResult {
  hit: boolean;
  turn_id?: string;
  lesson_id?: string;
  title?: string;
  subject?: string;
  grade?: string;
  duration_s?: number;
  url?: string;
  message?: string;
}

interface CardState {
  q: string;
  problem: ProblemMatchResult | null;
  knowledge: MatchResult | null;
  loaded: boolean;
}

// 模块级缓存：同一题干在会话里重复出现（重试/切页签回看）不再重复请求。
const knowledgeCache = new Map<string, MatchResult>();
const problemCache = new Map<string, ProblemMatchResult | null>();

function cachedState(q: string): CardState {
  if (!q) return { q, problem: null, knowledge: null, loaded: false };
  if (problemCache.has(q)) {
    const problem = problemCache.get(q) ?? null;
    if (problem?.hit) {
      return { q, problem, knowledge: null, loaded: true };
    }
    if (knowledgeCache.has(q)) {
      const cachedKnowledge = knowledgeCache.get(q) ?? null;
      return {
        q,
        problem: null,
        knowledge: cachedKnowledge?.hit ? cachedKnowledge : null,
        loaded: true,
      };
    }
  }
  return { q, problem: null, knowledge: null, loaded: false };
}

function formatMinutes(seconds?: number): string {
  const value = Number(seconds || 0);
  if (!Number.isFinite(value) || value <= 0) return "";
  const minutes = Math.max(1, Math.round(value / 60));
  return `约 ${minutes} 分钟`;
}

export default function RelatedLessonCard({ question }: { question: string }) {
  // 画图/视频轮次交接的 user 消息带整段提示词（“请用图示…不要擅自改成余角…题目：…”）；
  // 必须只取真题面，否则提示词里的学科词会把微课匹配到别的科（2026-12-15 真机：
  // 碳化硅晶体题被提示词里的“余角”配到数学《余角与补角》）。
  const raw = String(question || "").trim();
  const q = visibleQuestionText(raw) || raw;
  const flags = useFeatureFlags();
  const microEnabled = flags.knowledgeMicroLessons;
  const videoEnabled = flags.problemVideoLessonUi;
  const [state, setState] = useState<CardState>(() => cachedState(q));
  const current = state.q === q ? state : cachedState(q);

  useEffect(() => {
    if (!q || (!microEnabled && !videoEnabled)) return;
    const cachedProblem = problemCache.has(q) ? (problemCache.get(q) ?? null) : undefined;
    if (cachedProblem?.hit) {
      setState({ q, problem: cachedProblem, knowledge: null, loaded: true });
      return;
    }
    if (cachedProblem === null && knowledgeCache.has(q)) {
      const cachedKnowledge = knowledgeCache.get(q) ?? null;
      setState({
        q,
        problem: null,
        knowledge: cachedKnowledge?.hit ? cachedKnowledge : null,
        loaded: true,
      });
      return;
    }
    let alive = true;
    void (async () => {
      let problem: ProblemMatchResult | null = videoEnabled ? (cachedProblem ?? null) : null;
      if (videoEnabled && cachedProblem === undefined) {
        try {
          const res = await apiFetch(
            `/api/homework/video-lessons/question-bank/match?q=${encodeURIComponent(q.slice(0, 4000))}`,
          );
          if (res.ok) {
            const data = (await res.json()) as ProblemMatchResult;
            if (data?.hit && data.turn_id) problem = data;
          }
        } catch {
          problem = null;
        }
        problemCache.set(q, problem);
        if (!alive) return;
      }
      if (problem?.hit && problem.turn_id) {
        setState({ q, problem, knowledge: null, loaded: true });
        return;
      }
      let knowledge: MatchResult | null = microEnabled
        ? (knowledgeCache.get(q) ?? null)
        : null;
      if (microEnabled && !knowledge) {
        try {
          const res = await apiFetch(
            `/api/knowledge-cards/builtin-lessons/match?q=${encodeURIComponent(q.slice(0, 2000))}`,
          );
          if (res.ok) {
            const data = (await res.json()) as MatchResult | null;
            if (data) {
              knowledgeCache.set(q, data);
              knowledge = data.hit ? data : null;
            }
          }
        } catch {
          knowledge = null;
        }
      } else if (knowledge && !knowledge.hit) {
        knowledge = null;
      }
      if (!alive) return;
      setState({ q, problem: null, knowledge, loaded: true });
    })();
    return () => {
      alive = false;
    };
  }, [q, microEnabled, videoEnabled]);

  if (!q || !current.loaded || (!microEnabled && !videoEnabled)) return null;

  const problem = current.problem;
  if (videoEnabled && problem?.hit && problem.turn_id) {
    return (
      <Link
        href={`/tutor/courseware/player?turn=${encodeURIComponent(problem.turn_id)}`}
        className="group mt-2 inline-flex max-w-full items-center gap-2 rounded-xl border border-[var(--lt-teal)]/35 bg-[var(--lt-teal)]/8 px-3 py-2 text-[13px] leading-snug transition-colors hover:border-[var(--lt-teal)]/60 hover:bg-[var(--lt-teal)]/15"
      >
        <Clapperboard className="h-4 w-4 shrink-0 text-[var(--lt-teal)]" strokeWidth={2} />
        <span className="min-w-0 flex-1 truncate text-[var(--foreground)]">
          <span className="font-medium">视频解题：</span>
          {problem.title || "同题讲解"}
        </span>
        {formatMinutes(problem.duration_s) ? (
          <span className="shrink-0 text-[11px] text-[var(--muted-foreground)]">
            {formatMinutes(problem.duration_s)}
          </span>
        ) : null}
        <span className="inline-flex shrink-0 items-center gap-1 rounded-md bg-[var(--lt-teal)]/15 px-1.5 py-0.5 text-[11px] font-medium text-[var(--lt-teal)]">
          <Zap className="h-3 w-3" strokeWidth={2.4} />
          同题讲解 · 秒开
        </span>
      </Link>
    );
  }

  const knowledge = current.knowledge;

  if (microEnabled && knowledge?.hit && knowledge.turn_id) {
    return (
      <div className="mt-2 flex max-w-full flex-wrap items-center gap-2">
        <Link
          href={`/tutor/courseware/player?turn=${encodeURIComponent(knowledge.turn_id)}`}
          className="group inline-flex max-w-full items-center gap-2 rounded-xl border border-[var(--primary)]/30 bg-[var(--primary)]/8 px-3 py-2 text-[13px] leading-snug transition-colors hover:border-[var(--primary)]/60 hover:bg-[var(--primary)]/15"
        >
          <Clapperboard className="h-4 w-4 shrink-0 text-[var(--primary)]" strokeWidth={2} />
          <span className="min-w-0 flex-1 truncate text-[var(--foreground)]">
            <span className="font-medium">相关微课：</span>
            {knowledge.title || knowledge.card_id}
          </span>
          <span className="inline-flex shrink-0 items-center gap-1 rounded-md bg-[var(--primary)]/15 px-1.5 py-0.5 text-[11px] font-medium text-[var(--primary)]">
            <Zap className="h-3 w-3" strokeWidth={2.4} />
            秒开 · 免费
          </span>
        </Link>
      </div>
    );
  }

  return null;
}
