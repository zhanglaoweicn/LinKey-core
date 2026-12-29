/**
 * Lesson context & watch progress API (2026-12-16).
 *
 * - `fetchLessonContext`: chapter outline, prev/next lesson, related KPs,
 *   related question lessons + mistakes for a lesson / knowledge point.
 * - `fetchLessonProgress` / `saveLessonProgress`: local watch progress
 *   (接触记录 only; mastery stays in the K12 evidence ledger).
 */

import { apiFetch, apiUrl } from "@/shared/api/client";
import { getActiveChildId } from "@/lib/tutor-profile-api";

export interface OutlineLessonItem {
  id: string;
  title: string;
  chapter: string;
  has_lesson: boolean;
  turn_id: string;
  duration_s: number;
  source: string;
  current: boolean;
  watched: boolean;
  completed: boolean;
  last_at: number;
}

export interface OutlineGroup {
  chapter: string;
  items: OutlineLessonItem[];
}

export interface RelatedLesson {
  id: string;
  title: string;
  subject: string;
  grade: string;
  chapter: string;
  has_lesson: boolean;
  turn_id: string;
  duration_s: number;
  source: string;
}

export interface KpQuestionLesson {
  turn_id: string;
  title: string;
  question: string;
  duration_s: number;
  question_type: string;
  subject: string;
  created_at: number;
}

export interface KpMistakeItem {
  id: string;
  question_text: string;
  status: string;
  error_tags: string[];
  created_at: number;
}

export interface LessonProgressRecord {
  turn_id: string;
  card_id: string;
  opened_at: number;
  last_at: number;
  last_position_s: number;
  max_position_s: number;
  duration_s: number;
  plays: number;
  completed: boolean;
  completed_at: number;
}

export interface LessonInteractiveFigure {
  id: string;
  title: string;
  subject?: string;
  grade?: string;
  description?: string;
  model?: string;
  controls?: string[];
  license?: string;
  source_url?: string;
  attribution?: string;
  html_url: string;
}

export interface LessonContextPayload {
  ok: boolean;
  error?: string;
  turn_id: string;
  card_id: string;
  interactive_figure?: LessonInteractiveFigure | null;
  kp: {
    id: string;
    title: string;
    subject: string;
    grade: string;
    chapter: string;
  };
  outline: OutlineGroup[];
  progress_summary: {
    total: number;
    with_lesson: number;
    watched: number;
    completed: number;
  };
  prev: RelatedLesson | null;
  next: RelatedLesson | null;
  related: {
    prerequisites: RelatedLesson[];
    successors: RelatedLesson[];
  };
  questions: KpQuestionLesson[];
  mistakes: KpMistakeItem[];
  progress: LessonProgressRecord | null;
}

export type LessonProgressMap = Record<string, LessonProgressRecord>;

export async function fetchLessonContext(input: {
  turnId?: string;
  cardId?: string;
  childId?: string;
}): Promise<LessonContextPayload | null> {
  const child = input.childId || getActiveChildId();
  const query = new URLSearchParams();
  if (input.turnId) query.set("turn_id", input.turnId);
  if (input.cardId) query.set("card_id", input.cardId);
  query.set("child_id", child);
  try {
    const res = await apiFetch(apiUrl(`/api/homework/lesson-context?${query.toString()}`));
    if (!res.ok) return null;
    const data = (await res.json()) as LessonContextPayload;
    return data?.ok ? data : null;
  } catch {
    return null;
  }
}

export async function fetchLessonProgress(childId?: string): Promise<LessonProgressMap> {
  const child = childId || getActiveChildId();
  try {
    const res = await apiFetch(
      apiUrl(`/api/homework/video-lessons/progress?child_id=${encodeURIComponent(child)}`),
    );
    if (!res.ok) return {};
    const data = (await res.json()) as { ok?: boolean; lessons?: LessonProgressMap };
    return data?.ok && data.lessons ? data.lessons : {};
  } catch {
    return {};
  }
}

export async function saveLessonProgress(input: {
  turnId: string;
  cardId?: string;
  action?: "open" | "progress" | "complete";
  positionS?: number;
  durationS?: number;
  completed?: boolean;
  childId?: string;
}): Promise<LessonProgressRecord | null> {
  const child = input.childId || getActiveChildId();
  try {
    const res = await apiFetch(apiUrl("/api/homework/video-lessons/progress"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        turn_id: input.turnId,
        card_id: input.cardId || "",
        action: input.action || "progress",
        position_s: Math.max(0, input.positionS || 0),
        duration_s: Math.max(0, input.durationS || 0),
        completed: input.completed === true,
        child_id: child,
      }),
    });
    if (!res.ok) return null;
    const data = (await res.json()) as { ok?: boolean; record?: LessonProgressRecord };
    return data?.ok && data.record ? data.record : null;
  } catch {
    return null;
  }
}
