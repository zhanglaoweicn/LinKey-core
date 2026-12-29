/**
 * K12 study closure API — course profiles, evidence ledger, daily sessions and
 * daily learning report. All endpoints are additive; existing mistake/micro
 * lesson routes stay unchanged.
 */

import { apiFetch, apiUrl } from "@/shared/api/client";
import { getActiveChildId } from "@/lib/tutor-profile-api";

export type StudyMode = "full" | "light" | "free";

export interface StudyStep {
  key: string;
  label: string;
  state: "done" | "current" | "todo";
}

export interface StudyEvent {
  id: number;
  session_id: string;
  child_id: string;
  kind: string;
  node_id: string;
  subject: string;
  payload: Record<string, unknown>;
  created_at: number;
}

export interface StudySession {
  id: string;
  child_id: string;
  date: string;
  mode: StudyMode;
  mode_label: string;
  status: "active" | "completed" | "abandoned";
  subject: string;
  node_id: string;
  node_title: string;
  stage: string;
  stage_label: string;
  budget_min: number;
  started_at: number;
  ended_at: number | null;
  steps: StudyStep[];
  current_step: string | null;
  next_step: { stage: string; label: string } | null;
  events?: StudyEvent[];
  is_today?: boolean;
  resumed?: boolean;
}

export interface DailyReport {
  kind: "daily";
  child_id: string;
  child_name: string;
  date: string;
  has_data: boolean;
  summary: string;
  parent_note: string;
  highlights: Array<{ text: string; basis: string }>;
  time: {
    minutes: number | null;
    detail_available: boolean;
    by_subject: Array<{ subject: string; minutes: number | null; answers: number }>;
  };
  knowledge: {
    touched_today: Array<Record<string, unknown>>;
    verified: Array<Record<string, unknown>>;
    pending: Array<Record<string, unknown>>;
    counts: Record<string, unknown>;
  };
  learning: {
    ask_count: number;
    answer_count: number;
    self_reported_answers?: number;
    practice_problems?: number;
    independent_correct: number;
    hinted_completed: number;
    retell: { full: number; partial: number; none: number };
    aha_count: number;
    stuck_count: number;
  };
  next_steps: Array<{ action: string; why: string; material: string }>;
  warnings: string[];
  source_counts: Record<string, unknown>;
}

export interface CourseProfile {
  subject: string;
  discipline: string;
  profile_status: string;
  authorization: "authoritative" | "advisory";
  default_assessment_blueprint: {
    total: number;
    mix: Record<string, number>;
    variants?: Record<string, unknown>;
  };
  scoring_model: Record<string, { kind: string; counts_as_evidence: boolean; manual_confirm: boolean }>;
  evidence_requirements: {
    min_items: number;
    min_accuracy: number;
    require_retell: boolean;
    manual_confirm_modes: string[];
  };
  error_taxonomy?: { core?: string[] };
  validation_errors?: string[];
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(apiUrl(path), init);
  let data: Record<string, unknown> = {};
  try {
    data = (await res.json()) as Record<string, unknown>;
  } catch {
    data = {};
  }
  if (!res.ok || data?.ok === false) {
    const detail = data?.detail ?? data?.error ?? data?.message;
    throw new Error(typeof detail === "string" && detail ? detail : `HTTP ${res.status}`);
  }
  return data as T;
}

export async function fetchCurrentStudySession(childId?: string): Promise<StudySession | null> {
  const id = childId || getActiveChildId();
  const data = await requestJson<{ session: StudySession | null }>(
    `/api/learning/sessions/current?child_id=${encodeURIComponent(id)}`,
  );
  return data.session ?? null;
}

export async function createStudySession(input: {
  child_id?: string;
  mode: StudyMode;
  subject?: string;
  node_id?: string;
  node_title?: string;
  budget_min?: number;
}): Promise<StudySession> {
  const child = input.child_id || getActiveChildId();
  const data = await requestJson<{ session: StudySession }>("/api/learning/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...input, child_id: child }),
  });
  return data.session;
}

export async function advanceStudyStage(
  sessionId: string,
  body: { completed_stage?: string; next_stage?: string; summary?: string } = {},
): Promise<StudySession> {
  const data = await requestJson<{ session: StudySession }>(
    `/api/learning/sessions/${encodeURIComponent(sessionId)}/stage`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
  return data.session;
}

export async function logStudyEvent(
  sessionId: string,
  body: { kind: string; node_id?: string; subject?: string; payload?: Record<string, unknown> },
): Promise<StudyEvent> {
  const data = await requestJson<{ event: StudyEvent }>(
    `/api/learning/sessions/${encodeURIComponent(sessionId)}/events`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
  return data.event;
}

export async function fetchDailyReport(
  childId?: string,
  date?: string,
): Promise<{ report: DailyReport; html: string }> {
  const id = childId || getActiveChildId();
  const params = new URLSearchParams({ child_id: id, format: "json" });
  if (date) params.set("date", date);
  return requestJson<{ report: DailyReport; html: string }>(
    `/api/learning/report/daily?${params.toString()}`,
  );
}

export async function fetchCourseProfiles(): Promise<CourseProfile[]> {
  const data = await requestJson<{ profiles: CourseProfile[] }>("/api/learning/course-profiles");
  return data.profiles ?? [];
}

export interface LessonSelfCheck {
  id: string;
  kind: string;
  prompt: string;
  answer: string;
  explanation: string;
  hint: string;
}

export interface LessonRetell {
  prompt: string;
  reference: string;
  points: string[];
}

export interface LessonChecksPayload {
  ok: boolean;
  turn_id?: string;
  card_id?: string;
  title?: string;
  subject?: string;
  grade?: string;
  review?: string;
  checks: LessonSelfCheck[];
  retell?: LessonRetell | null;
  error?: string;
}

export interface LessonSelfCheckResult {
  ok: boolean;
  kind?: string;
  recorded?: boolean;
  via?: string;
  counted?: boolean;
  self_reported?: boolean;
  hint?: string;
  session_logged?: boolean;
  session_id?: string;
  node?: Record<string, unknown> | null;
  error?: string;
}

export async function fetchLessonChecks(turnId: string): Promise<LessonChecksPayload> {
  const res = await apiFetch(
    apiUrl(`/api/homework/video-lessons/${encodeURIComponent(turnId)}/checks`),
  );
  let data: Partial<LessonChecksPayload> = {};
  try {
    data = (await res.json()) as Partial<LessonChecksPayload>;
  } catch {
    data = {};
  }
  if (!res.ok) {
    throw new Error(typeof data?.error === "string" && data.error ? data.error : `HTTP ${res.status}`);
  }
  return {
    ok: Boolean(data?.ok),
    turn_id: data?.turn_id,
    card_id: data?.card_id,
    title: data?.title,
    subject: data?.subject,
    grade: data?.grade,
    review: data?.review,
    checks: Array.isArray(data?.checks) ? data.checks : [],
    retell: data?.retell ?? null,
    error: typeof data?.error === "string" ? data.error : undefined,
  };
}

export async function submitLessonSelfCheck(
  turnId: string,
  input: {
    kind: "check" | "retell";
    check_id?: string;
    correct?: boolean;
    hints_level?: number;
    quality?: "full" | "partial" | "none";
    text?: string;
    child_id?: string;
  },
): Promise<LessonSelfCheckResult> {
  const child = input.child_id || getActiveChildId();
  const res = await apiFetch(
    apiUrl(`/api/homework/video-lessons/${encodeURIComponent(turnId)}/self-check`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...input, child_id: child }),
    },
  );
  let data: Partial<LessonSelfCheckResult> = {};
  try {
    data = (await res.json()) as Partial<LessonSelfCheckResult>;
  } catch {
    data = {};
  }
  if (!res.ok || data?.ok === false) {
    throw new Error(
      typeof data?.error === "string" && data.error ? data.error : `HTTP ${res.status}`,
    );
  }
  return data as LessonSelfCheckResult;
}

export type ContentFeedbackCategory =
  | "wrong_content"
  | "wrong_answer"
  | "unclear"
  | "wrong_question"
  | "audio_issue"
  | "other";

export interface ContentFeedbackResult {
  ok: boolean;
  item?: {
    id: string;
    category: ContentFeedbackCategory;
    status: string;
    created_at_iso: string;
  };
  error?: string;
}

/** 提交内容反馈：只写本地 SQLite，不上传；用于种子期内容纠错与运营跟踪。 */
export async function submitContentFeedback(input: {
  target_type?: "video_lesson" | "knowledge_card" | "solution_card" | "other";
  target_id: string;
  card_id?: string;
  lesson_title?: string;
  category: ContentFeedbackCategory;
  message?: string;
  child_id?: string;
}): Promise<ContentFeedbackResult> {
  const child = input.child_id || getActiveChildId();
  const res = await apiFetch(apiUrl("/api/homework/content-feedback"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...input, child_id: child }),
  });
  let data: Partial<ContentFeedbackResult> = {};
  try {
    data = (await res.json()) as Partial<ContentFeedbackResult>;
  } catch {
    data = {};
  }
  if (!res.ok || data?.ok === false) {
    throw new Error(
      typeof data?.error === "string" && data.error ? data.error : `HTTP ${res.status}`,
    );
  }
  return data as ContentFeedbackResult;
}
