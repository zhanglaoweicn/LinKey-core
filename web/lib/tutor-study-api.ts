/**
 * LinkTutor 学生壳 · 学习中心 API 封装（题库/计划/复习书/阅读/写作/今日画像）。
 *
 * 全部接口在 /api/tutor/*，后端按当前档案 child_id 隔离存储；
 * 只调用后端能力，不复用 DeepTutor 原有前端页面。
 */

import { apiFetch, apiUrl } from "@/shared/api/client";
import { getActiveChildId } from "@/lib/tutor-profile-api";

function withChild(path: string, childId?: string): string {
  const id = childId || getActiveChildId();
  const sep = path.includes("?") ? "&" : "?";
  return `${path}${sep}child_id=${encodeURIComponent(id)}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(apiUrl(path), init);
  const data = (await res.json().catch(() => null)) as (T & { detail?: string; error?: string }) | null;
  if (!res.ok) {
    const detail = data?.detail || data?.error || `请求失败 (${res.status})`;
    throw new Error(String(detail));
  }
  return (data || {}) as T;
}

function jsonInit(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export interface BankReview {
  due_at: number;
  interval_days: number;
  ease: number;
  streak: number;
  lapses: number;
  review_count: number;
  last_review_at: number | null;
  last_rating: string;
  version: number;
}

export interface BankEntry {
  id: string;
  child_id: string;
  question: string;
  question_latex?: string;
  options: Record<string, string>;
  correct_answer: string;
  explanation: string;
  question_type: string;
  subject: string;
  grade_band: string;
  kp_ids: string[];
  error_tags: string[];
  difficulty: string;
  source: string;
  source_ref: string;
  bookmarked: boolean;
  mastered: boolean;
  attempt_count: number;
  correct_count: number;
  last_result: string;
  accuracy: number | null;
  created_at: number;
  updated_at: number;
  review: BankReview | null;
  due_at: number | null;
  is_due: boolean;
  interval_days: number;
  streak: number;
}

export interface PracticeStats {
  total: number;
  mastered: number;
  bookmarked: number;
  due: number;
  attempts: number;
  correct: number;
  accuracy: number | null;
  by_source: Record<string, number>;
  by_subject: Record<string, number>;
}

export interface PracticeOverview {
  ok: boolean;
  stats: PracticeStats;
  due_count: number;
  queue_preview: BankEntry[];
  subjects: Record<string, { total: number; mastered: number; due: number }>;
}

export interface PlanObjective {
  id: string;
  plan_id: string;
  child_id: string;
  position: number;
  module_title: string;
  node_id: string;
  title: string;
  subject: string;
  knowledge_type: string;
  status: string;
  source: string;
  mastery_level?: number;
  created_at: number;
  updated_at: number;
}

export interface StudyPlan {
  id: string;
  child_id: string;
  title: string;
  goal: string;
  subject: string;
  grade_band: string;
  status: string;
  objective_count?: number;
  created_at: number;
  updated_at: number;
  objectives: PlanObjective[];
  summary?: {
    total: number;
    mastered: number;
    skipped: number;
    remaining: number;
    next_objective: PlanObjective | null;
    completed: boolean;
  };
}

export interface PlanNext {
  ok: boolean;
  plan: { id: string; title: string; goal: string; subject: string } | null;
  next: PlanObjective | null;
  remaining: number;
  mastered: number;
  skipped: number;
  completed?: boolean;
  message?: string;
}

export interface WeakKnowledgePoint {
  kp_id: string;
  title: string;
  subject: string;
  mistake_count: number;
  mastery_level: number;
  error_tags: string[];
}

export interface TutorProfileData {
  ok: boolean;
  child_id: string;
  name: string;
  grade_band: string;
  mistakes: {
    active: number;
    due: number;
    resolved: number;
    total: number;
    tags: Array<{ tag: string; label: string; count: number }>;
    weak_points: Array<{ kp: string; count: number }>;
    recent: Array<{ id: string; question: string; subject: string; error_tags: string[]; mastery_probability: number | null }>;
    due_items: Array<{
      id: string;
      question: string;
      question_latex: string;
      subject: string;
      error_tags: string[];
      mastery_probability: number | null;
      next_review_at: number | null;
    }>;
  };
  bank: PracticeStats;
  practice: { due_count: number; subjects: Record<string, { total: number; mastered: number; due: number }> };
  mastery: {
    counts: Record<string, number>;
    weak_nodes: Array<{ node_id: string; title: string; subject: string; mastery_level: number; next_review_at: number | null }>;
  };
  plan: PlanNext;
  weak_knowledge_points: WeakKnowledgePoint[];
}

export interface TodayAction {
  kind: string;
  title: string;
  href: string;
  priority: number;
}

export interface TodayData {
  ok: boolean;
  profile: TutorProfileData;
  due_mistakes: number;
  due_mistakes_preview: TutorProfileData["mistakes"]["due_items"];
  due_practice: number;
  practice_preview: BankEntry[];
  next_objective: PlanObjective | null;
  plan: { id: string; title: string; goal: string; subject: string } | null;
  active_mistakes: number;
  actions: TodayAction[];
}

export function fetchToday(childId?: string): Promise<TodayData> {
  return request<TodayData>(withChild("/api/tutor/today", childId), { cache: "no-store" });
}

export function fetchTutorProfile(childId?: string): Promise<TutorProfileData> {
  return request<TutorProfileData>(withChild("/api/tutor/profile", childId), { cache: "no-store" });
}

export async function fetchPracticeOverview(childId?: string): Promise<PracticeOverview> {
  return request<PracticeOverview>(withChild("/api/tutor/practice/overview", childId), { cache: "no-store" });
}

export async function listBankEntries(
  params: {
    childId?: string;
    source?: string;
    subject?: string;
    kp?: string;
    bookmarked?: boolean;
    dueOnly?: boolean;
    includeMastered?: boolean;
    q?: string;
    limit?: number;
    offset?: number;
  } = {},
): Promise<{ ok: boolean; items: BankEntry[]; total: number }> {
  const query = new URLSearchParams();
  const id = params.childId || getActiveChildId();
  query.set("child_id", id);
  if (params.source) query.set("source", params.source);
  if (params.subject) query.set("subject", params.subject);
  if (params.kp) query.set("kp", params.kp);
  if (params.bookmarked !== undefined) query.set("bookmarked", String(params.bookmarked));
  if (params.dueOnly) query.set("due_only", "true");
  if (params.includeMastered !== undefined) query.set("include_mastered", String(params.includeMastered));
  if (params.q) query.set("q", params.q);
  if (params.limit) query.set("limit", String(params.limit));
  if (params.offset) query.set("offset", String(params.offset));
  return request(`/api/tutor/practice/bank?${query.toString()}`, { cache: "no-store" });
}

export async function addBankEntry(payload: {
  child_id?: string;
  question: string;
  correct_answer: string;
  explanation?: string;
  question_latex?: string;
  options?: Record<string, string>;
  question_type?: string;
  subject?: string;
  grade_band?: string;
  kp_ids?: string[];
  error_tags?: string[];
  difficulty?: string;
  bookmarked?: boolean;
}): Promise<{ ok: boolean; entry: BankEntry }> {
  return request("/api/tutor/practice/bank", jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }));
}

export async function importMistakesToBank(payload: {
  child_id?: string;
  subject?: string;
  status?: string;
  limit?: number;
  include_variants?: boolean;
} = {}): Promise<{ ok: boolean; imported: number; skipped: number; entries: BankEntry[] }> {
  return request(
    "/api/tutor/practice/bank/import-mistakes",
    jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }),
  );
}

export async function generatePracticeQuestions(payload: {
  teaching_source?: string;
  child_id?: string;
  topic?: string;
  subject?: string;
  grade_band?: string;
  count?: number;
  difficulty?: string;
  error_tags?: string[];
  kp_ids?: string[];
}): Promise<{ ok: boolean; generated: number; rejected: number; teaching_sources?: {title:string;locator:string}[]; entries: BankEntry[]; rejected_items: Array<{ question: string; reason: string }> }> {
  return request(
    "/api/tutor/practice/generate",
    jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }),
  );
}

export async function updateBankEntry(
  entryId: string,
  patch: { bookmarked?: boolean; mastered?: boolean },
  childId?: string,
): Promise<{ ok: boolean; entry: BankEntry }> {
  return request(
    `/api/tutor/practice/bank/${encodeURIComponent(entryId)}`,
    jsonInit("PATCH", { ...patch, child_id: childId || getActiveChildId() }),
  );
}

export async function deleteBankEntry(entryId: string, childId?: string): Promise<{ ok: boolean }> {
  return request(withChild(`/api/tutor/practice/bank/${encodeURIComponent(entryId)}`, childId), {
    method: "DELETE",
  });
}

export async function fetchPracticeQueue(params: { childId?: string; limit?: number; subject?: string; kp?: string } = {}): Promise<{
  ok: boolean;
  queue: BankEntry[];
  due_count: number;
  total_available: number;
}> {
  const query = new URLSearchParams();
  query.set("child_id", params.childId || getActiveChildId());
  if (params.limit) query.set("limit", String(params.limit));
  if (params.subject) query.set("subject", params.subject);
  if (params.kp) query.set("kp", params.kp);
  return request(`/api/tutor/practice/queue?${query.toString()}`, { cache: "no-store" });
}

export async function answerPracticeQuestion(
  entryId: string,
  answer: string,
  options: { rating?: string; hints_level?: number; childId?: string } = {},
): Promise<{
  ok: boolean;
  entry: BankEntry;
  correct: boolean;
  ungraded?: boolean;
  message?: string;
  evidence_recorded: boolean;
  review_result?: { correct: boolean; user_answer: string; rating: string };
}> {
  return request(
    `/api/tutor/practice/bank/${encodeURIComponent(entryId)}/answer`,
    jsonInit("POST", {
      child_id: options.childId || getActiveChildId(),
      answer,
      rating: options.rating || "",
      hints_level: options.hints_level || 0,
    }),
  );
}

export async function listPlans(childId?: string, status = ""): Promise<{ ok: boolean; plans: StudyPlan[] }> {
  const query = new URLSearchParams();
  query.set("child_id", childId || getActiveChildId());
  if (status) query.set("status", status);
  return request(`/api/tutor/plans?${query.toString()}`, { cache: "no-store" });
}

export async function generatePlan(payload: {
  child_id?: string;
  goal?: string;
  subject?: string;
  title?: string;
  max_objectives?: number;
}): Promise<{ ok: boolean; plan: StudyPlan }> {
  return request("/api/tutor/plans/generate", jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }));
}

export async function getPlan(planId: string, childId?: string): Promise<{ ok: boolean; plan: StudyPlan }> {
  return request(withChild(`/api/tutor/plans/${encodeURIComponent(planId)}`, childId), { cache: "no-store" });
}

export async function deletePlan(planId: string, childId?: string): Promise<{ ok: boolean }> {
  return request(withChild(`/api/tutor/plans/${encodeURIComponent(planId)}`, childId), { method: "DELETE" });
}

export async function addPlanObjective(
  planId: string,
  payload: { title: string; subject?: string; knowledge_type?: string; node_id?: string; module_title?: string; child_id?: string },
): Promise<{ ok: boolean; objective: PlanObjective }> {
  return request(
    `/api/tutor/plans/${encodeURIComponent(planId)}/objectives`,
    jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }),
  );
}

export async function updatePlanObjective(
  objectiveId: string,
  status: string,
  childId?: string,
): Promise<{ ok: boolean; objective: PlanObjective }> {
  return request(
    `/api/tutor/plans/objectives/${encodeURIComponent(objectiveId)}`,
    jsonInit("PATCH", { status, child_id: childId || getActiveChildId() }),
  );
}

export async function fetchNextObjective(planId = "", childId?: string): Promise<PlanNext> {
  const query = new URLSearchParams();
  if (planId) query.set("plan_id", planId);
  query.set("child_id", childId || getActiveChildId());
  return request(`/api/tutor/plans/next?${query.toString()}`, { cache: "no-store" });
}

// ── Review books ──────────────────────────────────────────────────────────

export interface BookSummary {
  id: string;
  title: string;
  description: string;
  status: string;
  language: string;
  page_count: number;
  chapter_count: number;
  created_at: number;
  updated_at: number;
  visited_pages: number;
  bookmarked_pages: number;
  metadata?: Record<string, unknown>;
}

export interface BookBlock {
  id: string;
  type: string;
  status: string;
  title?: string;
  payload: Record<string, unknown>;
  metadata?: Record<string, unknown>;
}

export interface BookPage {
  id: string;
  book_id: string;
  chapter_id: string;
  title: string;
  learning_objectives: string[];
  content_type: string;
  status: string;
  order: number;
  blocks: BookBlock[];
}

export interface BookDetail {
  ok: boolean;
  book: {
    id: string;
    title: string;
    description: string;
    status: string;
    page_count: number;
    chapter_count: number;
    language: string;
  };
  spine: { book_id: string; chapters: Array<{ id: string; title: string; summary?: string; page_ids: string[] }> } | null;
  pages: BookPage[];
  progress: {
    current_page_id: string;
    visited_page_ids: string[];
    bookmarked_page_ids: string[];
    quiz_attempts: Array<{ page_id: string; block_id: string; question_id: string; is_correct: boolean | null }>;
    weak_chapters: string[];
    score: number;
  } | null;
}

export async function listBooks(childId?: string): Promise<{ ok: boolean; books: BookSummary[] }> {
  return request(withChild("/api/tutor/books", childId), { cache: "no-store" });
}

export async function createBookFromMistakes(payload: {
  child_id?: string;
  title?: string;
  subject?: string;
  limit?: number;
  include_variants?: boolean;
  description?: string;
}): Promise<BookDetail> {
  return request(
    "/api/tutor/books/from-mistakes",
    jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }),
  );
}

export async function getBook(bookId: string, childId?: string): Promise<BookDetail> {
  return request(withChild(`/api/tutor/books/${encodeURIComponent(bookId)}`, childId), { cache: "no-store" });
}

export async function deleteBook(bookId: string, childId?: string): Promise<{ ok: boolean }> {
  return request(withChild(`/api/tutor/books/${encodeURIComponent(bookId)}`, childId), { method: "DELETE" });
}

export function bookExportUrl(bookId: string, childId?: string): string {
  return apiUrl(withChild(`/api/tutor/books/${encodeURIComponent(bookId)}/export`, childId));
}

export async function visitBookPage(bookId: string, pageId: string, childId?: string): Promise<{ ok: boolean }> {
  return request(
    `/api/tutor/books/${encodeURIComponent(bookId)}/progress/visit`,
    jsonInit("POST", { page_id: pageId, child_id: childId || getActiveChildId() }),
  );
}

export async function bookmarkBookPage(bookId: string, pageId: string, childId?: string): Promise<{ ok: boolean; progress: BookDetail["progress"] }> {
  return request(
    `/api/tutor/books/${encodeURIComponent(bookId)}/progress/bookmark`,
    jsonInit("POST", { page_id: pageId, child_id: childId || getActiveChildId() }),
  );
}

export async function answerBookQuiz(
  bookId: string,
  payload: { page_id: string; block_id: string; question_id: string; answer: string; child_id?: string },
): Promise<{ ok: boolean; correct: boolean; correct_answer: string; explanation: string; progress: BookDetail["progress"] }> {
  return request(
    `/api/tutor/books/${encodeURIComponent(bookId)}/quiz`,
    jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }),
  );
}

// ── Reading ───────────────────────────────────────────────────────────────

export interface ReadingMaterial {
  material_id: string;
  filename: string;
  title: string;
  unit: string;
  unit_count: number;
  mime?: string;
  created_at: number;
  render_mode?: string;
  position?: { locator: number; percentage: number };
  bookmark_count?: number;
  annotation_count?: number;
}

export interface ReadingDetail extends ReadingMaterial {
  outline: Array<{ locator: number; title: string; level: number }>;
  bookmarks: Array<{ bookmark_id: string; locator: number; label: string; created_at: number }>;
  annotations: Array<{ annotation_id: string; source_anchor?: string; locator: number; kind: string; quote: string; note: string; created_at: number }>;
  position: { locator: number; percentage: number; updated_at?: number };
}

export async function readingFamilyInbox(owner: string): Promise<{books: Pick<ReadingDetail, "material_id" | "filename" | "unit" | "annotations">[]; incomplete: boolean}> {
  return request(withChild("/api/tutor/reading/family-inbox", owner), {cache:"no-store"});
}

export async function listReadingMaterials(childId?: string): Promise<{ ok: boolean; materials: ReadingMaterial[] }> {
  return request(withChild("/api/tutor/reading/materials", childId), { cache: "no-store" });
}

export async function uploadReadingMaterial(file: File, childId?: string): Promise<{ ok: boolean; material: ReadingDetail }> {
  const form = new FormData();
  form.append("file", file);
  form.append("child_id", childId || getActiveChildId());
  return request("/api/tutor/reading/materials", { method: "POST", body: form });
}

export async function getReadingMaterial(materialId: string, childId?: string): Promise<{ ok: boolean; material: ReadingDetail }> {
  return request(withChild(`/api/tutor/reading/materials/${encodeURIComponent(materialId)}`, childId), { cache: "no-store" });
}

export async function deleteReadingMaterial(materialId: string, childId?: string): Promise<{ ok: boolean }> {
  return request(withChild(`/api/tutor/reading/materials/${encodeURIComponent(materialId)}`, childId), { method: "DELETE" });
}

export async function readReadingUnit(materialId: string, locator: number, childId?: string): Promise<{
  ok: boolean;
  locator: number;
  unit: string;
  unit_count: number;
  title: string;
  text: string;
  page_image?: string;
  truncated: boolean;
}> {
  return request(withChild(`/api/tutor/reading/materials/${encodeURIComponent(materialId)}/units/${locator}`, childId), {
    cache: "no-store",
  });
}

export async function saveReadingPosition(
  materialId: string,
  payload: { locator: number; percentage?: number; source_anchor?: string; child_id?: string },
): Promise<{ ok: boolean; position: { locator: number; percentage: number } }> {
  return request(
    `/api/tutor/reading/materials/${encodeURIComponent(materialId)}/position`,
    jsonInit("PUT", { ...payload, child_id: payload.child_id || getActiveChildId() }),
  );
}

export async function addReadingBookmark(
  materialId: string,
  locator: number,
  label = "",
  childId?: string,
): Promise<{ ok: boolean; bookmark: { bookmark_id: string; locator: number; label: string } }> {
  return request(
    `/api/tutor/reading/materials/${encodeURIComponent(materialId)}/bookmarks`,
    jsonInit("POST", { locator, label, child_id: childId || getActiveChildId() }),
  );
}

export async function deleteReadingBookmark(materialId: string, bookmarkId: string, childId?: string): Promise<{ ok: boolean }> {
  return request(
    withChild(
      `/api/tutor/reading/materials/${encodeURIComponent(materialId)}/bookmarks/${encodeURIComponent(bookmarkId)}`,
      childId,
    ),
    { method: "DELETE" },
  );
}

export async function addReadingAnnotation(
  materialId: string,
  payload: { locator: number; source_anchor?: string; quote?: string; note?: string; kind?: string; child_id?: string },
): Promise<{ ok: boolean; annotation: ReadingDetail["annotations"][number] }> {
  return request(
    `/api/tutor/reading/materials/${encodeURIComponent(materialId)}/annotations`,
    jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }),
  );
}

export async function deleteReadingAnnotation(materialId: string, annotationId: string, childId?: string): Promise<{ ok: boolean }> {
  return request(
    withChild(
      `/api/tutor/reading/materials/${encodeURIComponent(materialId)}/annotations/${encodeURIComponent(annotationId)}`,
      childId,
    ),
    { method: "DELETE" },
  );
}

export async function completeReadingSection(
  materialId: string,
  payload: { locator: number; node_id?: string; subject?: string; child_id?: string },
): Promise<{ ok: boolean; percentage: number; evidence_recorded: boolean; finished: boolean }> {
  return request(
    `/api/tutor/reading/materials/${encodeURIComponent(materialId)}/complete`,
    jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }),
  );
}

// ── Writing ───────────────────────────────────────────────────────────────

export interface WritingDocument {
  id: string;
  title: string;
  content: string;
  created_at: number;
  updated_at: number;
  revision: number;
  preview?: string;
}

export async function listWritingDocuments(childId?: string): Promise<{ ok: boolean; documents: WritingDocument[] }> {
  return request(withChild("/api/tutor/writing/documents", childId), { cache: "no-store" });
}

export async function createWritingDocument(payload: { title?: string; content?: string; child_id?: string }): Promise<{ ok: boolean; document: WritingDocument }> {
  return request("/api/tutor/writing/documents", jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }));
}

export async function getWritingDocument(docId: string, childId?: string): Promise<{ ok: boolean; document: WritingDocument }> {
  return request(withChild(`/api/tutor/writing/documents/${encodeURIComponent(docId)}`, childId), { cache: "no-store" });
}

export async function saveWritingDocument(
  docId: string,
  payload: { title?: string; content?: string; expected_revision?: number; child_id?: string },
): Promise<{ ok: boolean; document: WritingDocument }> {
  return request(
    `/api/tutor/writing/documents/${encodeURIComponent(docId)}`,
    jsonInit("PUT", { ...payload, child_id: payload.child_id || getActiveChildId() }),
  );
}

export async function deleteWritingDocument(docId: string, childId?: string): Promise<{ ok: boolean }> {
  return request(withChild(`/api/tutor/writing/documents/${encodeURIComponent(docId)}`, childId), { method: "DELETE" });
}

export async function extractTextFromFile(file: File): Promise<{ ok: boolean; text: string; filename: string; title: string; char_count: number }> {
  const form = new FormData();
  form.append("file", file);
  return request("/api/tutor/input/extract-text", { method: "POST", body: form });
}

export async function importWritingDocument(file: File, childId?: string, title = ""): Promise<{ ok: boolean; document: WritingDocument }> {
  const form = new FormData();
  form.append("file", file);
  form.append("child_id", childId || getActiveChildId());
  if (title.trim()) form.append("title", title.trim());
  return request("/api/tutor/writing/import", { method: "POST", body: form });
}

export async function transcribeWritingImage(imageDataUrl: string, childId?: string): Promise<{ ok: boolean; text: string; char_count: number }> {
  return request(
    "/api/tutor/writing/transcribe-image",
    jsonInit("POST", { image_data_url: imageDataUrl, child_id: childId || getActiveChildId() }),
  );
}

export async function editWritingText(payload: {
  text: string;
  action?: string;
  instruction?: string;
  doc_id?: string;
  subject?: string;
  child_id?: string;
}): Promise<{ ok: boolean; action: string; instruction: string; text: string; document: WritingDocument | null }> {
  return request("/api/tutor/writing/edit", jsonInit("POST", { ...payload, child_id: payload.child_id || getActiveChildId() }));
}

// ── Settings / audio ──────────────────────────────────────────────────────

export async function fetchTutorSettingsStatus(): Promise<{
  ok: boolean;
  features: Record<string, boolean>;
  cloud_video_bank: { enabled: boolean; configured: boolean; mode: string };
}> {
  return request("/api/tutor/settings/status", { cache: "no-store" });
}

export async function fetchAudioReviewScript(childId?: string): Promise<{ ok: boolean; text: string }> {
  return request(withChild("/api/tutor/audio/review-script", childId), { cache: "no-store" });
}

export function previewTextbook(child_id:string, preview_material:string) {
  return request<{ objectives:string[] }>("/api/tutor/plans/textbook/preview", jsonInit("POST",{child_id,preview_material}));
}
export function createTextbookPlan(child_id:string,title:string,objectives:string[]) {
  return request<{plan:StudyPlan}>("/api/tutor/plans",jsonInit("POST",{child_id,title,objectives}));
}

type CacheData = {notes:unknown[];prefs:object;writeId?:string}
export function reviewCache(child_id:string,version?:number,data?:CacheData){
  const init=jsonInit("POST",{child_id,version,data})
  // Browser keepalive applies a shared 64 KiB limit. Large snapshots use the recovery journal.
  const keepalive=new Blob([String(init.body)]).size<=48000
  return request<{version:number;conflict?:boolean;data?:CacheData}>("/api/tutor/review-cache",{
    ...init,keepalive,signal:AbortSignal.timeout(data?15000:5000)
  })
}
