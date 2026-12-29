/**
 * homework-api — 拍题读题的前端 API 封装（弹窗与 /homework 页共用）。
 *
 * 契约与后端 /api/homework/* 一致：读题 = 图（base64）+ 可选焦点框（整页归一化
 * 0–1 {x,y,w,h}，只影响"读哪道题"）+ 会话归组；返回结构化题目列表（题面/
 * 选项/知识点标签/置信度）。
 */

import { apiFetch, apiUrl } from "@/shared/api/client";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { getActiveChildId } from "@/lib/tutor-profile-api";

export interface HomeworkKpTag {
  kp_id?: string;
  label?: string;
}

export interface HomeworkProblem {
  work_review?: import("./work-review").Work;
  teaching_cues?: import("./page-watch").Cue[];
  id: string;
  question_text: string;
  question_latex?: string;
  answer_text?: string;
  bbox?: number[];
  figure_bbox?: number[] | null;
  answer_bbox?: number[];
  confidence?: number;
  kp_tags?: HomeworkKpTag[];
  subject?: string;
  options?: Record<string, string>;
}

/**
 * 交给解题/动画/课件的题目文本：题干 + 选项。
 *
 * 读题接口一直把选项拆在 `options` 里，而交接链路只传 `question_text`，
 * 于是模型看到的题没有 A/B/C/D（2026-12-08 物理卷实测：课件里直接写
 * 「题目未给选项」）。选项按字母序拼回题干，空选项跳过；没有选项时原样返回。
 */
export function problemPromptText(problem: {
  question_text?: string;
  text?: string;
  options?: Record<string, string> | null;
}): string {
  const base = String(problem.question_text ?? problem.text ?? "").trim();
  const options = problem.options ?? {};
  const keys = Object.keys(options)
    .filter((key) => String(options[key] ?? "").trim())
    .sort();
  if (!keys.length) return base;
  const block = keys
    .map((key) => `${key}. ${String(options[key]).trim()}`)
    .join("\n");
  return base ? `${base}\n${block}` : block;
}

export interface HomeworkReadResult {
  image?: {space?: string; url?: string | null} | null;
  ok: boolean;
  /**
   * 失败三态（2026-11-26）：别把"没识别到"、"连不上"、"服务报错"混成一句"失败了"。
   * - network：请求没发出去 / 断连（可重试）
   * - timeout：读题超时（换快模型或重试）
   * - server：读题服务返回了错误（看 error 文案）
   * - no_result：请求成功，但这页没识别出题目（重拍/手动补题）
   */
  kind?: "network" | "timeout" | "server" | "no_result" | "aborted";
  problems?: HomeworkProblem[];
  subject?: string;
  /** 页眉试卷标题（2026-11-15）：整卷会话自动命名优先用它 */
  paper_title?: string;
  /** 卷头识别出的内容学段（senior_high/junior/primary_high） */
  paper_grade_band?: string;
  error?: string;
}

export interface HomeworkPaperProblem {
  text: string;
  latex?: string;
  confidence?: number | null;
  id?: string;
  /** 第几次读题（页序），面板可展示"第 N 页" */
  read?: number;
  bbox?: number[] | null;
  /** 配图区域（0–1）：讲题裁图时把它拼在题干下方，题卡框不变 */
  figure_bbox?: number[] | null;
  /** ④ 解题知识点回写：讲过（服务端标记） */
  solved?: boolean;
  /** 知识点标签：字符串或 {kp_id, structure_id, label}（新读题管线） */
  kp_tags?: Array<string | { label?: string; kp_id?: string; structure_id?: string }>;
  /** 选择题结构化选项（键=字母，值=正文）；非选择题为空对象 */
  options?: Record<string, string>;
  /** 大题（2026-12-04）：如「一、选择题」。打印组卷按它分组；老会话无此字段 */
  section?: string | null;
  section_no?: string | null;
  /** 大题题型：choice / blank / solve / judge / reading / listening / essay */
  section_kind?: string | null;
  /** 本题分值（卷面没印就是 null）——组卷时按分值留答题区 */
  points?: number | null;
  /** 学生手写作答（读题逐字提取，未判分） */
  answer_text?: string;
  /** 老师批改痕迹语义：correct / incorrect / unknown */
  teacher_verdict?: string;
  teacher_comment?: string;
  /** 该题已在错题本（服务端按题干相似度关联） */
  mistake_id?: string;
  mistake_status?: string;
  mistake_teacher_comment?: string;
}

export interface HomeworkSessionPage {
  n: number;
  subject?: string;
  /** 卷面识别出的学段（senior_high/junior/primary_high），用于列表标签 */
  band?: string;
  image?: string | null;
  /** 已生成的空白卷（清除手写字迹后持久化），无则 null */
  blank?: string | null;
  /** 云端清理稿（Seedream 图生图重画，AI 生成——与原卷可能有细微差异） */
  blank_cloud?: string | null;
  /** 页级图注（红圈/划线等 reader marks），空白卷还原的蒙版来源 */
  marks?: { type?: string; bbox?: number[]; hint_key?: string; label?: string }[];
}

/** 整卷会话档案：跨页读题合并去重后的全部题目（v4 整卷队列的数据源）。 */
export async function fetchHomeworkSession(
  sid: string,
  childId?: string,
): Promise<{
  ok: boolean;
  problems?: HomeworkPaperProblem[];
  problemCount?: number;
  pages?: HomeworkSessionPage[];
  name?: string;
  finished?: boolean;
  error?: string;
}> {
  const owner = childId || getActiveChildId();
  const res = (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(sid)}?child_id=${encodeURIComponent(owner)}`),
  )).json()) as {
    ok?: boolean;
    problems?: HomeworkPaperProblem[];
    problem_count?: number;
    pages?: HomeworkSessionPage[];
    name?: string;
    finished?: boolean;
    error?: string;
  };
  return {
    ok: !!res.ok,
    problems: res.problems ?? [],
    problemCount: res.problem_count ?? 0,
    pages: res.pages ?? [],
    name: res.name,
    finished: res.finished,
    error: res.error,
  };
}

/** 一键清除手写字迹：本地兜底通道（按 OCR 蒙版 TELEA 修复）。
 *  主通道是 seededitClean（Seedream）；本接口只在云端不可用或零星笔迹时用。 */
export async function blankPaper(
  sid: string,
  pageN: number,
): Promise<{
  ok: boolean;
  image?: string;
  pageN?: number;
  erasedRegions?: number;
  channel?: string;
  coverage?: number;
  /** 笔迹太密、本地按框抹会糊掉印刷题干——调用方应改走 AI 清理 */
  needsCloud?: boolean;
  error?: string;
}> {
  const res = (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(sid)}/blank-paper`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ page_n: pageN }),
    },
  )).json()) as {
    ok?: boolean;
    image?: string;
    page_n?: number;
    erased_regions?: number;
    channel?: string;
    coverage?: number;
    needs_cloud?: boolean;
    error?: string;
  };
  return {
    ok: !!res.ok,
    image: res.image,
    pageN: res.page_n,
    erasedRegions: res.erased_regions,
    channel: res.channel,
    coverage: res.coverage,
    needsCloud: res.needs_cloud,
    error: res.error,
  };
}

/** 整卷自动批改：对某页已有手写作答的题逐题三重验证判分，判错自动入库。 */
export async function gradePage(
  sid: string,
  pageN: number,
): Promise<{
  ok: boolean;
  pageN?: number;
  teacherMarkedSolved?: number;
  results?: { id?: string; correct?: boolean | null; needs_review?: boolean; explanation?: string; mistake_id?: string; skipped?: string }[];
  error?: string;
}> {
  const res = (await (await apiFetch(
    apiUrl(`/api/homework/grade-page`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sid, page_n: pageN }),
    },
  )).json()) as {
    ok?: boolean;
    page_n?: number;
    teacher_marked_solved?: number;
    results?: { id?: string; correct?: boolean | null; needs_review?: boolean; explanation?: string; mistake_id?: string; skipped?: string }[];
    error?: string;
  };
  return {
    ok: !!res.ok,
    pageN: res.page_n,
    teacherMarkedSolved: res.teacher_marked_solved,
    results: res.results ?? [],
    error: res.error,
  };
}

/** 解法独立验证卡：换一条独立路径重解并比对（学生问"系统解得对不对"）。 */
export interface AnswerVerificationResult {
  ok: boolean;
  consistent?: boolean;
  ambiguous?: boolean;
  confidence?: "high" | "medium" | "low";
  needs_review?: boolean;
  solution_card_updated?: boolean;
  verification_request_id?: string;
  checks?: Array<{ name?: string; status?: string; detail?: string }>;
  models?: string[];
  agreement?: boolean | null;
  proof?: boolean;
  solution_correct?: boolean | null;
  step_check?: { status?: string; first_divergence?: number; reason?: string };
  tiebreak?: { model?: string; answer?: string; matches?: string } | null;
  message?: string;
  reference_answer?: string;
  explanation?: string;
  anchor?: {
    provided?: boolean;
    status?: string;
    answer?: string;
    source?: string;
    solution_matches?: boolean | null;
    models_match_standard?: boolean | null;
    conflict_models?: number;
  };
  source_check?: {
    status?: string;
    reason?: string;
    query?: string;
    provider?: string;
    citations?: Array<{ url?: string; title?: string; snippet?: string; official?: boolean; contains_answer?: boolean }>;
    official_hits?: Array<{ url?: string; title?: string; snippet?: string }>;
  };
  followups?: Array<{ id?: string; label?: string; prompt?: string; focus?: string }>;
  physics_review?: {
    applicable?: boolean;
    status?: string;
    checks?: Array<{ name?: string; status?: string; detail?: string }>;
    issues?: Array<{ code?: string; severity?: string; detail?: string }>;
    contradictions?: Array<{ equation?: string; expected?: number; actual?: number; detail?: string }>;
  };
  second_model?: { requested?: string; used?: string; status?: string };
  warnings?: string[];
  error?: string;
}

/** 解法独立验证卡：独立重解 + 可选教辅标准答案锚点 + 第二模型 + 官方来源核对。 */
export async function verifySolution(payload: {
  question_text: string;
  solution_text: string;
  child_id?: string;
  subject?: string;
  grade_band?: string;
  standard_answer?: string;
  standard_answer_source?: string;
  second_model?: string;
  verify_online?: boolean;
}): Promise<AnswerVerificationResult> {
  return (await (await apiFetch(apiUrl("/api/homework/verify-solution"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })).json()) as AnswerVerificationResult;
}

/** 生成物理过程 HTML 动画解析（底部翻页，动画/解析逐小问交替）。 */
export async function generatePhysicsAnimation(payload: {
  question_text: string;
  solution_text: string;
  subject?: string;
  title?: string;
  parts?: Array<{ label?: string; analysis?: string; text?: string }>;
}): Promise<{ ok: boolean; html?: string; pages?: number; parts_count?: number; page_order?: string[]; error?: string }> {
  return (await (await apiFetch(apiUrl("/api/homework/physics-animation"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })).json()) as { ok: boolean; html?: string; pages?: number; parts_count?: number; page_order?: string[]; error?: string };
}

export interface TeachingPlanBreakdownStep {
  index?: number;
  title?: string;
  plain?: string;
  formal?: string;
  self_check?: string;
}

export interface TeachingPlanResult {
  review_card?: {
    version: number;
    location: string;
    check: string;
    answer: string;
    errors: Array<{pattern: string; hint: string; prerequisite: string}>;
    transfer: string;
    transfer_answer?: string;
    variant?: boolean;
    contrast?: string;
    probe?: {prompt: string; choices: string[]; correct: number; feedback: string[]};
  };
  ok: boolean;
  error?: string;
  exam_point?: {
    matched?: boolean;
    card_id?: string;
    title?: string;
    one_liner?: string;
    definition?: string;
    subject?: string;
    grade?: string;
    chapter?: string;
    source?: string;
  };
  key_points?: string[];
  mastery_evidence?: string[];
  diagnostic?: {
    prompt?: string;
    response_levels?: { gap?: string; partial?: string; full?: string };
    error_patterns?: Array<{
      id?: string;
      pattern?: string;
      kind?: string;
      revealed_by?: string;
      next_move?: string;
      reteach_prerequisite_id?: string | null;
    }>;
    probe_deeper?: string[];
    poe_task?: string | null;
  } | null;
  breakdown?: TeachingPlanBreakdownStep[];
  traps?: Array<{ trap?: string; fix?: string }>;
  coverage_check?: string[];
  followups?: Array<{ id?: string; label?: string; prompt?: string; focus?: string }>;
  recommendations?: {
    lessons?: Array<{ card_id?: string; title?: string; relation?: string; has_lesson?: boolean; availability?: string; note?: string }>;
    practice?: Array<{ card_id?: string; title?: string; question?: string; answer_hidden?: boolean; source?: string; mistake_count?: number }>;
    next_steps?: string[];
    note?: string;
  };
}

// In-flight only. A completed plan may be stale after the next exercise.
const pendingPlans = new Map<string, Promise<TeachingPlanResult>>();

/** 考点定位 → 关键点 → 大白话分步拆解 → 追问 → 动画课/练习推荐。 */
export async function getTeachingPlan(payload: {
  question_text: string;
  solution_text?: string;
  subject?: string;
  grade_band?: string;
  steps?: Array<Record<string, unknown> | string>;
  standard_answer?: string;
}): Promise<TeachingPlanResult> {
  const body = JSON.stringify({ ...payload, child_id: getActiveChildId() });
  const url = apiUrl("/api/homework/teaching-plan");
  const key = JSON.stringify([activeWorkspaceId(), url, body]);
  const pending = pendingPlans.get(key);
  if (pending) return pending;
  const request = apiFetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
  }).then(response => response.json() as Promise<TeachingPlanResult>);
  pendingPlans.set(key, request);
  try {
    return await request;
  } finally {
    pendingPlans.delete(key);
  }
}

/** 与当前解答配套的苏格拉底式追问。 */
export async function fetchFollowupPrompts(payload: {
  question_text: string;
  solution_text?: string;
  subject?: string;
  steps?: Array<Record<string, unknown>>;
}): Promise<{ ok: boolean; followups?: Array<{ id?: string; label?: string; prompt?: string; focus?: string }>; error?: string }> {
  return (await (await apiFetch(apiUrl("/api/homework/follow-up-prompts"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })).json()) as { ok: boolean; followups?: Array<{ id?: string; label?: string; prompt?: string; focus?: string }>; error?: string };
}

export interface MistakeCoachView {
  ok?: boolean;
  mistake_id?: string;
  title?: string;
  next_action?: string;
  why?: string;
  pipeline?: Record<string, unknown>;
  thinking_prompts?: Array<{ id?: string; label?: string; prompt?: string; focus?: string }>;
  hints?: string[];
  error_tags?: string[];
  student_note?: string;
  error?: string;
}

/** 错题进阶闭环：当前下一步动作 + 苏格拉底追问。 */
export async function getMistakeCoach(mistakeId: string, childId?: string): Promise<MistakeCoachView> {
  const child = childId || getActiveChildId();
  return (await (await apiFetch(apiUrl(
    `/api/homework/mistakes/${encodeURIComponent(mistakeId)}/coach?child_id=${encodeURIComponent(child)}`,
  ))).json()) as MistakeCoachView;
}

/** 保存学生对错题的复述/追问笔记。 */
export async function saveMistakeNote(mistakeId: string, studentNote: string): Promise<MistakeCoachView> {
  return (await (await apiFetch(apiUrl(`/api/homework/mistakes/${encodeURIComponent(mistakeId)}/note`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ student_note: studentNote }),
  })).json()) as MistakeCoachView;
}

/** 专项补录：把举一反三的变式/同类题挂回原错题。 */
export async function targetedRecordMistake(
  mistakeId: string,
  payload: {
    question_text: string;
    correct_answer?: string;
    wrong_answer?: string;
    options?: Record<string, string>;
    error_tags?: string[];
    note?: string;
  },
): Promise<{ ok: boolean; mistake?: MistakeEntry; parent_mistake_id?: string; error?: string }> {
  return (await (await apiFetch(apiUrl(`/api/homework/mistakes/${encodeURIComponent(mistakeId)}/targeted-record`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })).json()) as { ok: boolean; mistake?: MistakeEntry; parent_mistake_id?: string; error?: string };
}

/** ④ KP 回写：讲完一道题 → 会话题标记 solved + 知识点沉淀（solved_kps 汇总）。 */
export async function markSessionProblemSolved(
  sid: string,
  problemText: string,
  kps?: string[],
): Promise<{ ok: boolean; solvedKps?: string[] }> {
  const res = (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(sid)}/mark-solved`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ problem_text: problemText, kps: kps ?? [] }),
    },
  )).json()) as { ok?: boolean; solved_kps?: string[] };
  return { ok: !!res.ok, solvedKps: res.solved_kps };
}

export interface HomeworkPdfPage {
  page: number;
  data_url: string;
  width: number;
  height: number;
}

/** PDF 作业 → 逐页 JPEG dataURL（后端 PyMuPDF 150dpi，≤12 页），页图即拍照等价物。 */
export async function pdfToPages(
  file: File,
  dpi = 150,
  range?: { first: number; last: number },
): Promise<{ ok: boolean; pages?: HomeworkPdfPage[]; total?: number; error?: string }> {
  const form = new FormData();
  form.set("file", file);
  form.set("dpi", String(dpi));
  const query = range ? `?start_page=${range.first}&end_page=${range.last}` : "";
  const res = (await (await apiFetch(apiUrl("/api/homework/pdf-pages" + query), {
    method: "POST",
    body: form,
  })).json()) as {
    ok?: boolean;
    pages?: HomeworkPdfPage[];
    total?: number;
    error?: string;
  };
  return { ok: !!res.ok, pages: res.pages, total: res.total, error: res.error };
}

export interface FocusBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export async function createHomeworkSession(childId?: string): Promise<string> {
  // apiFetch 返回原始 Response，必须 .json()——此前缺这一层导致 session_id
  // 恒为空串：整卷会话从未挂上读题，v4 跨页续解面板也就拿不到整卷队列。
  const owner = childId || getActiveChildId();
  const created = (await (
    await apiFetch(
      apiUrl(`/api/homework/session?child_id=${encodeURIComponent(owner)}`),
      { method: "POST" },
    )
  ).json()) as { ok?: boolean; session_id?: string };
  return created.session_id || "";
}

/** 读题并发闸(2026-11-14):AgentPlan 对高并发连接不稳定,8 页同时提交
 * 实测 6 个切题调用 Connection error——全局最多 2 个读题 job 在飞,其余排队。 */
let _readInFlight = 0;
const _readWaiters: Array<() => void> = [];

async function _acquireReadSlot(): Promise<void> {
  if (_readInFlight < 2) {
    _readInFlight += 1;
    return;
  }
  await new Promise<void>((resolve) => _readWaiters.push(resolve));
}

function _releaseReadSlot(): void {
  _readInFlight = Math.max(0, _readInFlight - 1);
  const next = _readWaiters.shift();
  if (next) {
    _readInFlight += 1;
    next();
  }
}

const _TRANSIENT_ERROR = /connection error|connect|timeout|timed out|网络|连接/i;

/**
 * 拍题照片透视拉正（端侧预处理，2026-11-26）。
 *
 * 手机拍的卷子带透视，直接读题时文字行会变梯形、题目框跟着歪。先拉正再读，
 * 框更准、读题更稳。后端找不到纸边 / 缺 OpenCV 时原样返回；这里也不抛异常——
 * 矫正只是增强，不能让它挡住读题主流程。
 */
export async function correctPageImage(
  imageDataUrl: string,
): Promise<{ imageDataUrl: string; corrected: boolean; corners: number[][] | null }> {
  // 矫正只是增强：超过 5 秒就当没矫正，直接拿原图去读题，别让拍照流程卡住。
  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = controller ? window.setTimeout(() => controller.abort(), 5000) : null;
  try {
    const res = (await (await apiFetch(apiUrl("/api/homework/correct-page"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image_data_url: imageDataUrl }),
      signal: controller?.signal,
    })).json()) as {
      ok?: boolean;
      image_data_url?: string;
      corrected?: boolean;
      info?: { corners?: number[][] | null };
    };
    if (res?.ok && res.image_data_url) {
      const corners = Array.isArray(res.info?.corners) ? res.info!.corners! : null;
      return { imageDataUrl: res.image_data_url, corrected: Boolean(res.corrected), corners };
    }
  } catch {
    /* 矫正失败/超时就用原图，不打扰用户 */
  } finally {
    if (timer) window.clearTimeout(timer);
  }
  return { imageDataUrl, corrected: false, corners: null };
}

/** 快速题材框（本地 OCR 按题号切块）：只回答"这页大概几道题"，2–4 秒。 */
export async function detectPageBoxes(
  imageDataUrl: string,
): Promise<{ ok: boolean; count: number; ms?: number }> {
  try {
    const res = (await (await apiFetch(apiUrl("/api/homework/detect-page"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image_data_url: imageDataUrl }),
    })).json()) as { ok?: boolean; count?: number; ms?: number };
    return { ok: Boolean(res?.ok), count: Number(res?.count || 0), ms: res?.ms };
  } catch {
    return { ok: false, count: 0 };
  }
}

/** 按用户拖的四个角做透视拉正（手动模式）；失败返回原图。 */
export async function warpPageImage(
  imageDataUrl: string,
  corners: Array<[number, number]>,
): Promise<{ imageDataUrl: string; corrected: boolean }> {
  try {
    const res = (await (await apiFetch(apiUrl("/api/homework/correct-page"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image_data_url: imageDataUrl, corners }),
    })).json()) as { ok?: boolean; image_data_url?: string; corrected?: boolean };
    if (res?.ok && res.image_data_url) {
      return { imageDataUrl: res.image_data_url, corrected: Boolean(res.corrected) };
    }
  } catch {
    /* 拉正失败保留原图 */
  }
  return { imageDataUrl, corrected: false };
}

type ReadArgs = Parameters<typeof runPageRead>[0];
type ReadFlight = {
  image:string;
  key:string;
  stop:AbortController;
  listeners:Set<(stage:string)=>void>;
  result:Promise<HomeworkReadResult>;
};
const pageReads=new Set<ReadFlight>();
function cancelledRead():HomeworkReadResult {
  return {ok:false,kind:"aborted",error:"已取消读题"};
}

export async function readHomeworkPage(args:Omit<ReadArgs,"current">):Promise<HomeworkReadResult> {
  if(args.signal?.aborted) return cancelledRead();
  const child=getActiveChildId(), workspace=activeWorkspaceId();
  const current=()=>child===getActiveChildId() && workspace===activeWorkspaceId();
  const box=args.focusBox ? {...args.focusBox} : null;
  const key=JSON.stringify([workspace,child,args.sessionId,box,!!args.refresh]);
  let flight=Array.from(pageReads).find(f=>f.key===key && f.image===args.imageDataUrl);
  if(!flight){
    const stop=new AbortController();
    const listeners=new Set<(stage:string)=>void>();
    const result=runPageRead({imageDataUrl:args.imageDataUrl,sessionId:args.sessionId,
      focusBox:box,refresh:args.refresh,current,signal:stop.signal,onStage:stage=>{
        for(const notify of listeners){
          try { notify(stage); } catch { /* A view cannot interrupt another reader. */ }
        }
      }});
    const created={image:args.imageDataUrl,key,stop,listeners,result};
    pageReads.add(created);
    const clear=()=>{pageReads.delete(created);};
    void result.then(clear,clear);
    flight=created;
  }
  const job=flight;
  return new Promise((resolve,reject)=>{
    const notify=(stage:string)=>{if(current()) args.onStage?.(stage);};
    const leave=()=>{
      args.signal?.removeEventListener("abort",abort);
      job.listeners.delete(notify);
    };
    const abort=()=>{
      leave();
      if(!job.listeners.size){
        pageReads.delete(job);
        job.stop.abort();
      }
      resolve(cancelledRead());
    };
    job.listeners.add(notify);
    args.signal?.addEventListener("abort",abort,{once:true});
    void job.result.then(value=>{
      if(!job.listeners.has(notify)) return;
      leave();
      // Each editor may change the recognized boxes independently.
      resolve(current()?JSON.parse(JSON.stringify(value)):cancelledRead());
    },error=>{leave();reject(error);}).catch(reject);
  });
}

async function runPageRead(args: {
  current:()=>boolean;
  refresh?:boolean;
  /** 完整 data URL（data:image/jpeg;base64,...）或裸 base64 */
  imageDataUrl: string;
  focusBox?: FocusBox | null;
  sessionId?: string;
  /** 读题 job 的进度回调（stage 目前是 read；用于“正在识别第 N 页”的提示）。 */
  onStage?: (stage: string) => void;
  /** 调用方取消（离开弹窗/点“取消读取”）；会让挂起的轮询立即结束并释放并发槽。 */
  signal?: AbortSignal;
}): Promise<HomeworkReadResult> {
  // 瞬时错误自动重试一次(2026-11-14):AgentPlan 连接抖动,失败重试即成功,
  // 不该让用户"重拍一遍"来扛基础设施抖动。同一次调用内重试复用 request_id：
  // 若上次其实已建好 job 只是响应丢了，服务端会返回同一个 job_id 继续轮询。
  const requestId = makeRequestId("read");
  for (let attempt = 0; attempt < 2; attempt += 1) {
    if (args.signal?.aborted) return { ok: false, kind: "aborted", error: "已取消读题" };
    try {
      const res = await _readOnce({ ...args, requestId });
      if (res.ok) return res;
      if (res.kind === "aborted") return res;
      // 连不上/抖动/上传或轮询超时都值得复用 request_id 重试一次；服务明确报错不重试。
      if (
        attempt === 0 &&
        (res.kind === "network" || res.kind === "timeout" || _TRANSIENT_ERROR.test(res.error || ""))
      ) {
        continue;
      }
      return res;
    } catch {
      if (args.signal?.aborted) return { ok: false, kind: "aborted", error: "已取消读题" };
      // 本地服务重启/连接被拒会直接抛 TypeError；转成可展示的失败，
      // 让拍题页能“从这一页继续读”，而不是整批丢掉。
      if (attempt === 0) continue;
      return { ok: false, error: "连接本地读题服务失败，请确认后台服务在运行。" };
    }
  }
  return { ok: false, error: "读题失败" };
}

/**
 * fetch + 超时 + 外部取消。
 *
 * 只靠 `while (Date.now() < deadline)` 不够：单次 fetch 卡住时循环根本走不到
 * 下一次判断，弹窗会无限转圈（真机：本地服务半开连接/代理挂起）。每次请求
 * 都有独立上限，外部 signal 也会立刻打断它。
 */
async function _fetchWithDeadline(
  input: RequestInfo | URL,
  init: RequestInit | undefined,
  timeoutMs: number,
  signal?: AbortSignal,
): Promise<Response> {
  const controller = new AbortController();
  let timedOut = false;
  const onAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", onAbort, { once: true });
  }
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  try {
    return await apiFetch(input, { ...init, signal: controller.signal });
  } catch (err) {
    if (timedOut) {
      const timeoutError = new Error("timeout");
      timeoutError.name = "TimeoutError";
      throw timeoutError;
    }
    throw err;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
  }
}

function makeRequestId(prefix: string): string {
  const c = typeof crypto !== "undefined" ? crypto : undefined;
  if (c && typeof c.randomUUID === "function") return `${prefix}-${c.randomUUID()}`;
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

async function _readOnce(args: {
  current:()=>boolean;
  refresh?:boolean;
  imageDataUrl: string;
  focusBox?: FocusBox | null;
  sessionId?: string;
  requestId?: string;
  onStage?: (stage: string) => void;
  signal?: AbortSignal;
}): Promise<HomeworkReadResult> {
  await _acquireReadSlot();
  try {
    if(!args.current() || args.signal?.aborted) return cancelledRead();
    return await _readOnceInner(args);
  } finally {
    _releaseReadSlot();
  }
}

async function _readOnceInner(args: {
  current:()=>boolean;
  refresh?:boolean;
  imageDataUrl: string;
  focusBox?: FocusBox | null;
  sessionId?: string;
  requestId?: string;
  onStage?: (stage: string) => void;
  signal?: AbortSignal;
}): Promise<HomeworkReadResult> {
  // 走异步 job + 轮询（LLM 视觉调用可能 30s~数分钟甚至挂起，同步等待会让
  // 前端"转圈后无声消失"）：job 永远有终态（done/error），超时给出明确话术。
  const form = new FormData();
  form.set("image_base64", args.imageDataUrl.split(",")[1] ?? args.imageDataUrl);
  form.set("child_id", getActiveChildId());
  if (args.refresh) form.set("refresh","1");
  if (args.requestId) form.set("request_id", args.requestId);
  if (args.sessionId) form.set("session_id", args.sessionId);
  if (args.focusBox) form.set("focus_box", JSON.stringify(args.focusBox));
  let created: { ok?: boolean; job_id?: string; error?: string; wait_supported?: boolean };
  try {
    // 上传图（可能几 MB）+ 建 job：30s 足够；卡住就明确失败，别让弹窗干转。
    created = (await (await _fetchWithDeadline(apiUrl("/api/homework/read-job"), {
      method: "POST",
      body: form,
    }, 30_000, args.signal)).json()) as { ok?: boolean; job_id?: string; error?: string };
  } catch (err) {
    if (!args.current() || args.signal?.aborted) return { ok: false, kind: "aborted", error: "已取消读题" };
    if (err instanceof Error && err.name === "TimeoutError") {
      return { ok: false, kind: "timeout", error: "上传图片超时，请检查网络后重试" };
    }
    return { ok: false, kind: "network", error: "连不上本地服务，请稍后重试" };
  }
  if (!created.ok || !created.job_id) {
    return { ok: false, kind: "server", error: created.error || "无法创建读题任务" };
  }

  const pollUrl = apiUrl(`/api/homework/read-job/${created.job_id}${created.wait_supported ? "?wait_ms=3500" : ""}`);
  // 上限 5 分钟（视觉模型慢响应留余量）；超时给出可行动话术。
  const deadline = Date.now() + 300_000;
  let delay=created.wait_supported ? 0 : 500;
  while (Date.now() < deadline) {
    if(!args.current() || args.signal?.aborted) return cancelledRead();
    await new Promise<void>((resolve) => {
      let settled = false;
      const finish = () => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        args.signal?.removeEventListener("abort", finish);
        resolve();
      };
      const timer = window.setTimeout(finish, delay);
      delay=Math.min(3000,delay ? delay*3 : 80);
      args.signal?.addEventListener("abort", finish, { once: true });
    });
    if (!args.current() || args.signal?.aborted) return { ok: false, kind: "aborted", error: "已取消读题" };
    const pollStarted = Date.now();
    let st: HomeworkReadResult & { status?: string; stage?: string };
    try {
      // 单次轮询 15s 上限：服务端半开连接时也要回到循环，不能无限 await。
      st = (await (await _fetchWithDeadline(
        pollUrl,
        undefined,
        Math.min(15_000, Math.max(1_000, deadline - Date.now())),
        args.signal,
      )).json()) as HomeworkReadResult & {
        status?: string;
        stage?: string;
      };
    } catch (err) {
      if (!args.current() || args.signal?.aborted) return { ok: false, kind: "aborted", error: "已取消读题" };
      if (err instanceof Error && err.name === "TimeoutError") {
        return { ok: false, kind: "timeout", error: "轮询读题进度超时，请重试" };
      }
      return { ok: false, kind: "network", error: "读题过程中断线了，请重试" };
    }
    if (st.stage) args.onStage?.(st.stage);
    // 终态识别：done 响应带 status 字段；防御旧后端不带 status 但有结果体的情况
    if (st.status === "done" || (!st.status && st.ok !== undefined)) return st;
    if (st.status === "error") {
      return { ok: false, kind: "server", error: st.error || "读题失败，请重拍后再试一次" };
    }
    // A server-held poll already waited. Only back off on immediate replies.
    if (created.wait_supported && Date.now()-pollStarted >= 250) delay=0;
  }
  return {
    ok: false,
    kind: "timeout",
    error: "读题超时（视觉模型响应过慢）。请重试，或在设置里把读题模型换成响应更快的视觉模型。",
  };
}

export function problemKpLabels(problem: HomeworkProblem): string[] {
  return (problem.kp_tags ?? [])
    .map((k) => (typeof k === "string" ? k : k.label || k.kp_id || ""))
    .filter(Boolean);
}

/* ── 错题本（阶段 A）：列表 / 知识点聚合 / 学生自报入库 ───────────────── */

export interface MistakeEntry {
  id: string;
  created_at: number;
  updated_at: number;
  subject: string;
  grade_band?: string;
  question_text: string;
  question_latex?: string;
  wrong_answer?: string;
  correct_answer?: string;
  error_tags?: string[];
  knowledge_points?: string[];
  /** 对齐的知识卡 id（2026-12-03 L2，空串=未命中待归因）；错题本借它直连内置微课 */
  card_id?: string;
  user_tags?: string[];
  structure_id?: string;
  structure_title?: string;
  needs_review?: boolean;
  status?: string;
  source?: string;
  /** 原卷溯源：<session_id>:read_<n>（框选/拍题入库时写入） */
  source_page_id?: string;
  /** 原卷溯源框（0-1000 栅格）：进画布时按它定位到这道题 */
  source_bbox?: number[] | null;
  /** 掌握度估算（rule 源刷新）；null/缺省 = 尚未估算 */
  mastery_probability?: number | null;
  mastery_reason?: string;
  /** 选择题结构化选项（键=字母，值=正文）；非选择题为空对象 */
  options?: Record<string, string>;
  /** 批改的逐选项错法诊断 */
  option_diagnoses?: { option?: string; note?: string }[];
  /** 老师批改痕迹语义：correct/incorrect/unknown */
  teacher_verdict?: string;
  teacher_comment?: string;
  snapshot_path?: string | null;
  master_streak?: number;
  independent_streak?: number;
  retell_passed?: boolean;
  correction_status?: string;
  last_review_mode?: string;
  last_review_hint_level?: number;
  mistake_analysis?: string;
  /** 申诉/补充剩余次数（2026-12-20） */
  disputes_left?: number;
  supplements_left?: number;
  verdict_history?: Array<Record<string, unknown>>;
  /** 复习调度（next_review_at 为 epoch 秒）；null/缺省 = 尚未排期 */
  repetition?: { next_review_at?: number; interval_index?: number } | null;
  /** 错题进阶闭环（2026-12-21）：专项补录来源、学生自己的复述/追问笔记 */
  parent_mistake_id?: string;
  student_note?: string;
  /** AI 阅卷按步骤采分 */
  step_scores?: Array<{ id?: string; awarded?: number; max?: number; status?: string; evidence?: string }>;
  partial_score?: { awarded?: number; total?: number; ratio?: number } | null;
}

export interface MistakeGroup {
  key: string;
  structure_id: string;
  count: number;
  needs_review: number;
  subjects: string[];
  last_at: number;
  mistake_ids: string[];
}

function cleanReviewQuestion(item: MistakeEntry): MistakeEntry {
  const text = item.question_text || "";
  if (!/^请一步一步讲这道题：\s*读图要求：/.test(text)) return item;
  const start = text.indexOf("题目：");
  const end = text.lastIndexOf("附图核对：优先读原题图");
  if (start < 0 || end <= start + 3) return item;
  const question = text.slice(start + 3, end).trim();
  return question ? { ...item, question_text: question } : item;
}

export async function listMistakes(childId?: string, dueOnly = false): Promise<MistakeEntry[]> {
  const id = childId || getActiveChildId();
  const due = dueOnly ? "&due_only=true" : "";
  const response = await apiFetch(
    apiUrl(`/api/homework/mistakes?child_id=${encodeURIComponent(id)}${due}`),
  );
  // 不能把 500 的 JSON 当成“0 条错题”：错题本页要能区分空和加载失败。
  if (!response.ok) throw new Error(`mistakes ${response.status}`);
  const res = (await response.json()) as {
    ok?: boolean;
    mistakes?: MistakeEntry[];
    error?: string;
  };
  if (res.ok === false) throw new Error(res.error || "mistakes unavailable");
  return (res.mistakes ?? []).map(cleanReviewQuestion);
}

/** 手动加一道错题：直接进复习队列（不进待确认）。 */
export interface ManualMistakeInput {
  question_text: string;
  question_latex?: string;
  wrong_answer?: string;
  correct_answer?: string;
  /** 选择题选项（A–D），手动录入时用于复习判对错。 */
  options?: Record<string, string>;
  subject?: string;
  grade_band?: string;
  error_tags?: string[];
  user_tags?: string[];
  knowledge_points?: string[];
  note?: string;
}

export async function createMistake(
  input: ManualMistakeInput,
  childId?: string,
): Promise<MistakeEntry> {
  const id = childId || getActiveChildId();
  const response = await apiFetch(apiUrl("/api/homework/mistakes"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...input, child_id: id }),
  });
  const res = (await response.json()) as {
    ok?: boolean;
    mistake?: MistakeEntry;
    error?: string;
  };
  if (!response.ok || res.ok === false || !res.mistake) {
    throw new Error(res.error || "手动加错题失败");
  }
  return res.mistake;
}

/** 今日训练队列:到期错题 + 从未排期的错题(口述卡首次练习后自动入调度)。 */
export async function listTrainingQueue(
  childId?: string,
  knowledgePoint?: string,
): Promise<MistakeEntry[]> {
  const id = childId || getActiveChildId();
  const focus = String(knowledgePoint || "").trim();
  const focusQuery = focus ? `&knowledge_point=${encodeURIComponent(focus)}` : "";
  const response = await apiFetch(
    apiUrl(`/api/homework/mistakes/training?child_id=${encodeURIComponent(id)}${focusQuery}`),
  );
  if (!response.ok) throw new Error(`training queue ${response.status}`);
  const res = (await response.json()) as {
    ok?: boolean;
    mistakes?: MistakeEntry[];
    error?: string;
  };
  if (res.ok === false) throw new Error(res.error || "training queue unavailable");
  return (res.mistakes ?? []).map(cleanReviewQuestion);
}

/** 今日训练:把一道到期错题交给批改链路(review_of 命中复习调度,推进间隔)。 */
export interface MistakeReviewVerdict {
  ok: boolean;
  error?: string;
  /** true=答对;false=不对;null=这次没判准(needs_review 口径) */
  correct?: boolean | null;
  explanation?: string;
  mistake_id?: string;
  mastered?: boolean;
  master_streak?: number;
  independent_streak?: number;
  retell_passed?: boolean;
  correction_status?: string;
  last_review_mode?: string;
  last_review_hint_level?: number;
  next_review_at?: number;
  /** 批改后附带的本地图谱诊断（失败开放，可缺省）。 */
  diagnosis?: KgDiagnosisResult;
  /** 按步骤采分（有评分点/总分时返回） */
  step_scores?: Array<{ id?: string; awarded?: number; max?: number; status?: string; evidence?: string }>;
  partial_score?: { awarded?: number; total?: number; ratio?: number } | null;
  [key: string]: unknown;
}

export async function gradeMistakeReview(payload: {
  question_text: string;
  question_latex?: string;
  child_answer: string;
  review_of: string;
  subject?: string;
  grade_band?: string;
  hinted?: boolean;
  hints_level?: number;
}): Promise<MistakeReviewVerdict> {
  const response = await apiFetch(apiUrl("/api/homework/grade"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // review_of 必须带档案：后端按台账里的原题批改并校验归属，
    // 防止用另一份档案的 id 推进复习。
    body: JSON.stringify({ ...payload, child_id: getActiveChildId(), ingest: false }),
  });
  if (!response.ok) throw new Error(`grade ${response.status}`);
  return (await response.json()) as MistakeReviewVerdict;
}

/** 判分申诉/补充的返回结构（与服务端 adjudication 对齐）。 */
export interface MistakeAdjudicationResult {
  ok: boolean;
  mistake_id?: string;
  overturned?: boolean;
  verdict?: {
    value?: string;
    reason?: string;
    source?: string;
    error_types?: string[];
    knowledge?: string[];
    correct_answer?: string;
    previous?: string;
    review_note?: string;
  };
  disputes_left?: number;
  supplements_left?: number;
  status?: string;
  correction_status?: string;
  needs_review?: boolean;
  code?: string;
  error?: string;
}

/** 学生申诉：我觉得我是对的（有限次数；改判正确会把错题移出复习队列）。 */
export async function disputeMistake(
  mistakeId: string,
  payload: { reason?: string; image_base64?: string } = {},
): Promise<MistakeAdjudicationResult> {
  const response = await apiFetch(
    apiUrl(`/api/homework/mistakes/${encodeURIComponent(mistakeId)}/dispute`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...payload,
        child_id: getActiveChildId(),
      }),
    },
  );
  if (!response.ok) throw new Error(`dispute ${response.status}`);
  return (await response.json()) as MistakeAdjudicationResult;
}

/** 补充更清晰的答案/作答照片后重新判分（有限次数）。 */
export async function supplementMistake(
  mistakeId: string,
  payload: { answer: string; image_base64?: string },
): Promise<MistakeAdjudicationResult> {
  const response = await apiFetch(
    apiUrl(`/api/homework/mistakes/${encodeURIComponent(mistakeId)}/supplement`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...payload,
        child_id: getActiveChildId(),
      }),
    },
  );
  if (!response.ok) throw new Error(`supplement ${response.status}`);
  return (await response.json()) as MistakeAdjudicationResult;
}

/** 错题复述检查：独立答对一次后，合上讲一遍；两次独立 + 复述通过才算订正。 */
export async function submitMistakeRetell(payload: {
  mistake_id: string;
  passed: boolean;
}): Promise<MistakeReviewVerdict> {
  const response = await apiFetch(apiUrl("/api/homework/mistakes/retell"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...payload, child_id: getActiveChildId() }),
  });
  if (!response.ok) throw new Error(`retell ${response.status}`);
  return (await response.json()) as MistakeReviewVerdict;
}

/** 题目照片 → 题干文字（只转写，不解题）；课件页临时生成微课用。 */
export async function transcribeQuestion(payload: {
  imageDataUrl: string;
}): Promise<{ ok: boolean; questionText?: string; error?: string; truncated?: boolean }> {
  const res = (await (await apiFetch(apiUrl("/api/homework/transcribe-question"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ image_data_url: payload.imageDataUrl }),
  })).json()) as { ok?: boolean; question_text?: string; error?: string; truncated?: boolean };
  return { ok: !!res.ok, questionText: res.question_text, error: res.error, truncated: !!res.truncated };
}

/** 手写作答照片 → 文本（只转写，不解题）；训练页核对后再提交批改。 */
export async function transcribeAnswer(payload: {
  imageDataUrl: string;
  questionText: string;
}): Promise<{ ok: boolean; answerText?: string; error?: string }> {
  const res = (await (await apiFetch(apiUrl("/api/homework/transcribe-answer"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      image_data_url: payload.imageDataUrl,
      question_text: payload.questionText,
    }),
  })).json()) as { ok?: boolean; answer_text?: string; error?: string };
  return { ok: !!res.ok, answerText: res.answer_text, error: res.error };
}

/** 解法卡：同一道题上一次的讲解（按规范化题干精确命中）。 */
export interface SolutionCardRecord {
  id: number | string;
  child_id?: string;
  canonical_hash: string;
  question_text: string;
  answer: string;
  solution_text: string;
  subject: string;
  grade_band: string;
  source_session_id?: string;
  source_message_id?: string | null;
  source_turn_id?: string;
  model: string;
  created_at: number;
  updated_at: number;
  last_used_at?: number;
  hit_count: number;
  match?: "exact" | "fuzzy" | "cloud_exact" | "template";
  similarity?: number;
  template_reference?: {
    id?: string;
    question_text?: string;
    canonical_hash?: string;
    verification_method?: string;
    kp_ids?: string[];
  };
  source?: string;
  status?: string;
  verification_method?: string;
  verification_evidence?: string;
  verified_at?: number;
  verified_by?: string;
  version?: number;
  steps?: string[];
  kp_ids?: string[];
  kp_source?: "manual" | "unmatched" | string;
  attribution_note?: string;
}

export interface SolutionAttributionRecord {
  canonical_hash: string;
  question_text: string;
  subject?: string;
  kp_ids: string[];
  status: "pending" | "assigned" | "rejected";
  source?: string;
  note?: string;
  created_at?: number;
  updated_at?: number;
  updated_cards?: number;
}

export async function assignSolutionAttribution(payload: {
  canonical_hash?: string;
  question_text?: string;
  kp_ids: string[];
  note?: string;
}): Promise<{ ok: boolean; attribution?: SolutionAttributionRecord; error?: string }> {
  return (await (await apiFetch(apiUrl("/api/homework/solution-cards/attributions/assign"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })).json()) as { ok: boolean; attribution?: SolutionAttributionRecord; error?: string };
}

export async function lookupSolutionCard(payload: {
  question_text: string;
  child_id?: string;
}): Promise<{ ok: boolean; card?: SolutionCardRecord | null; error?: string }> {
  return (await (await apiFetch(apiUrl("/api/homework/solution-cards/lookup"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question_text: payload.question_text,
      child_id: payload.child_id || getActiveChildId(),
    }),
  })).json()) as { ok: boolean; card?: SolutionCardRecord | null; error?: string };
}

/** 解题前定位：这道题精确命中过 → 返回原对话（以及回答消息）位置。 */
export interface SolutionLocateResult {
  ok: boolean;
  found?: boolean;
  session_id?: string;
  session_available?: boolean;
  message_id?: string | number | null;
  match?: string;
  error?: string;
}

export async function locateSolvedConversation(payload: {
  question_text: string;
  child_id?: string;
}): Promise<SolutionLocateResult> {
  return (await (await apiFetch(apiUrl("/api/homework/solution-cards/locate"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question_text: payload.question_text,
      child_id: payload.child_id || getActiveChildId(),
    }),
  })).json()) as SolutionLocateResult;
}

export async function listMistakeSummary(
  childId?: string,
): Promise<{ groups: MistakeGroup[]; subjects: string[]; total: number }> {
  const id = childId || getActiveChildId();
  const response = await apiFetch(
    apiUrl(`/api/homework/mistakes/summary?child_id=${encodeURIComponent(id)}`),
  );
  if (!response.ok) throw new Error(`mistake summary ${response.status}`);
  const res = (await response.json()) as { ok?: boolean; groups?: MistakeGroup[]; subjects?: string[]; total?: number };
  if (res?.ok === false) throw new Error("mistake summary unavailable");
  return { groups: res.groups ?? [], subjects: res.subjects ?? [], total: res.total ?? 0 };
}

/* ── 本地课程图谱诊断（先修缺口 / 错因 / 教材出处 / 练习引导） ───────── */

export interface KgDiagnosisTarget {
  id: string;
  kp_id?: string;
  name: string;
  title: string;
  subject?: string;
  grade?: string;
  chapter?: string;
  node_type?: string;
  card_id?: string;
  card_title?: string;
  card_available?: boolean;
  definition?: string;
  match_method?: string;
  match_score?: number;
  source?: string;
}

export interface KgDiagnosisCause {
  code: string;
  label: string;
  detail: string;
  hint: string;
  count: number;
  confidence: number;
}

export interface KgDiagnosisPrerequisite {
  id: string;
  name: string;
  subject?: string;
  depth?: number;
  status?: "reviewed" | "hint" | string;
  reviewed?: boolean;
  review?: string;
  strength?: string;
  source?: string;
  is_gap?: boolean;
  gap_reason?: string;
  evidence?: Array<Record<string, unknown>>;
}

export interface KgDiagnosisGap {
  id: string;
  name: string;
  subject?: string;
  reviewed?: boolean;
  status?: string;
  reason: string;
  confidence: number;
  related_mistakes?: number;
}

export interface KgDiagnosisEvidence {
  kind?: string;
  book_id?: string;
  book_title?: string;
  subject?: string;
  grade?: string;
  edition?: string;
  chapter_title?: string;
  section_id?: string;
  section_title?: string;
  pages?: number[];
  page?: number | null;
  quote?: string;
  label?: string;
  note?: string;
}

export interface KgDiagnosisAction {
  id: string;
  label: string;
  kind: string;
  reason?: string;
  href?: string;
}

export interface KgDiagnosisResult {
  ok: boolean;
  matched: boolean;
  target: KgDiagnosisTarget | null;
  alternatives?: Array<{ id: string; title: string }>;
  mastery?: {
    active_mistakes: number;
    labeled_tags: number;
    avg_mastery: number | null;
    evidence?: Record<string, unknown> | null;
  };
  probable_causes: KgDiagnosisCause[];
  prerequisites: KgDiagnosisPrerequisite[];
  gaps: KgDiagnosisGap[];
  evidence: KgDiagnosisEvidence[];
  actions: KgDiagnosisAction[];
  notes: string[];
  visibility?: string;
}

export const EMPTY_KG_DIAGNOSIS: KgDiagnosisResult = {
  ok: false,
  matched: false,
  target: null,
  probable_causes: [],
  prerequisites: [],
  gaps: [],
  evidence: [],
  actions: [],
  notes: [],
};

export async function fetchKgDiagnosis(payload: {
  kp_id?: string;
  kp?: string;
  question_text?: string;
  error_tags?: string[];
  mistake_ids?: string[];
  subject?: string;
  child_id?: string;
}): Promise<KgDiagnosisResult> {
  try {
    const response = await apiFetch(apiUrl("/api/knowledge-cards/kg-diagnosis"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...payload, child_id: payload.child_id || getActiveChildId() }),
    });
    if (!response.ok) return { ...EMPTY_KG_DIAGNOSIS, notes: ["诊断暂不可用"] };
    const data = (await response.json()) as Partial<KgDiagnosisResult>;
    return {
      ...EMPTY_KG_DIAGNOSIS,
      ...data,
      probable_causes: Array.isArray(data.probable_causes) ? data.probable_causes : [],
      prerequisites: Array.isArray(data.prerequisites) ? data.prerequisites : [],
      gaps: Array.isArray(data.gaps) ? data.gaps : [],
      evidence: Array.isArray(data.evidence) ? data.evidence : [],
      actions: Array.isArray(data.actions) ? data.actions : [],
      notes: Array.isArray(data.notes) ? data.notes : [],
    };
  } catch {
    return { ...EMPTY_KG_DIAGNOSIS, notes: ["诊断暂不可用，不影响当前练习。"] };
  }
}

/** ② 自动命名:读题成功后给整卷会话一个可辨认的名字(后端截断到 40 字)。 */
export async function renameHomeworkSession(
  sid: string,
  name: string,
  childId?: string,
): Promise<boolean> {
  const res = (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(sid)}/rename`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, child_id: childId || getActiveChildId() }),
    },
  )).json()) as { ok?: boolean };
  return !!res.ok;
}

/** 把已读试卷迁到另一个学习档案（卷头学段与当前档案不一致时）。 */
export async function moveHomeworkSession(
  sid: string,
  childId: string,
): Promise<{ ok: boolean; error?: string }> {
  const res = (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(sid)}/move`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ child_id: childId }),
    },
  )).json()) as { ok?: boolean; error?: string };
  return { ok: !!res.ok, error: res.error };
}

/** 画布打开时自动修"均匀分带"的假题框（2026-11-19）。
 *  只处理可疑页；OCR 修完落盘，下次打开直接命中。 */
export async function repairHomeworkBboxes(
  sid: string,
): Promise<{ ok?: boolean; refined?: number; pages?: number; error?: string }> {
  try {
    return (await (await apiFetch(
      apiUrl(`/api/homework/session/${encodeURIComponent(sid)}/repair-bboxes`),
      { method: "POST" },
    )).json()) as { ok?: boolean; refined?: number; pages?: number; error?: string };
  } catch {
    return { ok: false };
  }
}

/** 丢弃没用完的卷子（读题中途改页/重来）；已归档的题不动。 */
export async function discardHomeworkSession(
  sid: string,
  childId?: string,
): Promise<boolean> {
  const res = (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(sid)}/discard`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ child_id: childId || getActiveChildId() }),
    },
  )).json()) as { ok?: boolean };
  return !!res.ok;
}

/** 学生自报入库(needs_review=true,不自动判错)——全科可用。
 *  框选错题（2026-11-13）：bbox+source_page_id 让错题快照落图、可回溯原卷。 */
export async function saveMistake(payload: {
  question_text: string;
  question_latex?: string;
  subject?: string;
  /** 页面识别出的学段（与档案学段分开；缺省由后端按档案补） */
  grade_band?: string;
  stuck_at?: string;
  options?: Record<string, string>;
  source_bbox?: number[] | null;
  source_page_id?: string;
  /** 红笔批注（画布生成的一句提醒），随收题写入错因分析 */
  note?: string;
  /** 学习档案归属；缺省取当前档案 */
  child_id?: string;
  /** 学生明确说“不会做”时设为 false：直接进错题本，不再挂“待确认” */
  needs_review?: boolean;
}): Promise<{ ok: boolean; mistake_id?: string; error?: string }> {
  return (await (await apiFetch(apiUrl("/api/homework/dock-save"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ child_id: getActiveChildId(), ...payload }),
  })).json()) as { ok: boolean; mistake_id?: string; error?: string };
}

/** 手动修正读题结果：题干/选项/手写作答识别错了就改（题干原文作定位键）。 */
export async function editSessionProblem(payload: {
  problem_id?: string;
  session_id: string;
  problem_text: string;
  question_text?: string;
  latex?: string;
  options?: Record<string, string>;
  answer_text?: string;
  /** 手动调框：0-1000 或 0-1 的 [x,y,w,h] */
  bbox?: number[];
  /** 多页卷只改目标页 */
  page_n?: number;
}): Promise<{ ok: boolean; updated?: number; error?: string }> {
  return (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(payload.session_id)}/edit-problem`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  )).json()) as { ok: boolean; updated?: number; error?: string };
}

/** 手动补题：识别用户框出的新区域（不落库）。 */
export async function recognizeSessionProblem(payload: {
  session_id: string;
  page_n: number;
  bbox: number[];
  subject?: string;
  child_id?: string;
}): Promise<{
  ok: boolean;
  question_text?: string;
  question_latex?: string;
  options?: Record<string, string>;
  subject?: string;
  confidence?: number | null;
  error?: string;
  error_kind?: string;
}> {
  return (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(payload.session_id)}/recognize-problem`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        child_id: getActiveChildId(),
        ...payload,
      }),
    },
  )).json()) as {
    ok: boolean;
    question_text?: string;
    question_latex?: string;
    options?: Record<string, string>;
    subject?: string;
    confidence?: number | null;
    error?: string;
    error_kind?: string;
  };
}

/** 手动补题：把用户确认过的新题目追加到指定页。 */
export async function addSessionProblem(payload: {
  session_id: string;
  page_n: number;
  bbox: number[];
  question_text: string;
  question_latex?: string;
  options?: Record<string, string>;
  child_id?: string;
}): Promise<{ ok: boolean; page_n?: number; problem?: HomeworkPaperProblem; error?: string }> {
  return (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(payload.session_id)}/add-problem`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        child_id: getActiveChildId(),
        ...payload,
      }),
    },
  )).json()) as {
    ok: boolean;
    page_n?: number;
    problem?: HomeworkPaperProblem;
    error?: string;
  };
}

/** 重读一道已有题：按当前题框重新 OCR，并回写题干/选项。 */
export async function rereadSessionProblem(payload: {
  session_id: string;
  page_n: number;
  problem_text: string;
  bbox?: number[];
  subject?: string;
  child_id?: string;
}): Promise<{ ok: boolean; page_n?: number; problem?: HomeworkPaperProblem; error?: string }> {
  return (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(payload.session_id)}/reread-problem`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        child_id: getActiveChildId(),
        ...payload,
      }),
    },
  )).json()) as {
    ok: boolean;
    page_n?: number;
    problem?: HomeworkPaperProblem;
    error?: string;
  };
}

/** 错题快照图（相对路径由后端解析，直接给 <img src> 用）。
 *  传 childId 时后端会校验归属，避免另一份档案读到这张手写原图。 */
export function mistakeSnapshotUrl(mistakeId: string, childId?: string): string {
  const base = apiUrl(`/api/homework/mistakes/${encodeURIComponent(mistakeId)}/snapshot`);
  if (!childId) return base;
  // apiUrl 可能已经带 ?dt_workspace=…；再写一个 ? 会拼出 ?dt_workspace=?child_id=…
  const sep = base.includes("?") ? "&" : "?";
  return `${base}${sep}child_id=${encodeURIComponent(childId)}`;
}

/** 错因枚举 → 展示文案 key（五类固定枚举，批改 agent 打标）。
 *  直接渲染枚举原值学生会看到英文代号——必须过 t() 出中文。 */
export const ERROR_TAG_KEYS: Record<string, string> = {
  concept_confusion: "Concept confusion",
  calculation: "Calculation slip",
  misread: "Misread the problem",
  modeling_failure: "Modeling failure",
  reasoning_break: "Broken reasoning",
  expression_gap: "Expression unclear",
  memory_decay: "Memory not secure",
  transfer_difficulty: "Transfer difficulty",
  attention_start: "Attention / getting started",
  pretend_understand: "Pretended to understand",
  hint_dependency: "Hint dependency",
  prerequisite_gap: "Missing prerequisite",
};

/** 错因标签中文化：未知枚举原样返回（向后兼容）。 */
export function errorTagLabel(tag: string, t: (k: string) => string): string {
  return t(ERROR_TAG_KEYS[tag] ?? tag);
}

/** 错因标签数组中文化并连接。 */
export function errorTagLabels(tags: string[] | undefined, t: (k: string) => string, sep = "、"): string {
  return (tags ?? []).map((tag) => errorTagLabel(tag, t)).join(sep);
}

/** 手动标对错（2026-11-14）：框选错题模式的"老师判等"手动兜底。
 *  incorrect = 采信判定直接入错题本（同批改卷收尾语义：快照落图、题干去重）；
 *  correct   = 标记 solved，相似错题一并退出训练队列（resolved）。 */
export async function markProblemVerdict(payload: {
  session_id: string;
  problem_text: string;
  verdict: "correct" | "incorrect";
  teacher_comment?: string;
}): Promise<{ ok: boolean; updated?: number; ingested?: number; error?: string }> {
  return (await (await apiFetch(
    apiUrl(`/api/homework/session/${encodeURIComponent(payload.session_id)}/mark-verdict`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  )).json()) as { ok: boolean; updated?: number; ingested?: number; error?: string };
}

/** 云端清理手写/红批（Seedream 图生图编辑，走激活的图像生成连接）——空白卷主通道。
 *  带 session_id+page_n 时结果随页入档（page.blank_cloud）；后端已把生成图
 *  resize 回原卷尺寸并把比例跑偏的结果丢弃，画布坐标可直接沿用。
 *  同一页重复调用默认命中缓存，确需重生成传 force=true。
 *  结果是生成式重画——前端必须标注"AI 清理稿，可能与原卷有细微差异"。 */
export async function seededitClean(payload: {
  session_id?: string;
  page_n?: number;
  image?: string;
  force?: boolean;
  instruction?: string;
}): Promise<{
  ok: boolean;
  image?: string;
  model?: string;
  note?: string;
  channel?: string;
  /** 命中服务端页面缓存（未重复调用生成模型） */
  cached?: boolean;
  size?: number[];
  attempts?: number;
  error?: string;
}> {
  return (await (await apiFetch(apiUrl("/api/homework/seededit-clean"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })).json()) as {
    ok: boolean;
    image?: string;
    model?: string;
    note?: string;
    channel?: string;
    cached?: boolean;
    size?: number[];
    attempts?: number;
    error?: string;
  };
}

/** 讲解反馈（2026-11-19）：讲得对 / 讲错了 / 没看懂。
 *  只写本地 JSONL，不上传；用于种子期人工抽检与 prompt 迭代。 */
export type AnswerFeedbackVerdict = "correct" | "wrong" | "confused";

export async function submitAnswerFeedback(payload: {
  verdict: AnswerFeedbackVerdict;
  child_id?: string | null;
  session_id?: string | null;
  message_id?: string | null;
  turn_id?: string | null;
  capability?: string | null;
  question?: string;
  answer?: string;
}): Promise<{ ok: boolean; id?: string; mistake_id?: string; error?: string }> {
  return (await (await apiFetch(apiUrl("/api/homework/feedback"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })).json()) as { ok: boolean; id?: string; mistake_id?: string; error?: string };
}

export async function fetchAnswerFeedbackStats(): Promise<{
  ok: boolean;
  total?: number;
  by_verdict?: Record<AnswerFeedbackVerdict, number>;
  latest_at?: string;
}> {
  return (await (await apiFetch(apiUrl("/api/homework/feedback/stats"))).json()) as {
    ok: boolean;
    total?: number;
    by_verdict?: Record<AnswerFeedbackVerdict, number>;
    latest_at?: string;
  };
}


/** 一键备份学习数据到便携目录 backups/（2026-11-20）。 */
export async function createDataBackup(): Promise<{
  ok: boolean;
  path?: string;
  bytes?: number;
  files?: number;
  error?: string;
}> {
  return (await (await apiFetch(apiUrl("/api/data/backup"), { method: "POST" })).json()) as {
    ok: boolean;
    path?: string;
    bytes?: number;
    files?: number;
    error?: string;
  };
}


/** 更新错题自定义标签（搜索/复习筛选用）。 */
export async function updateMistakeTags(
  mistakeId: string,
  tags: string[],
): Promise<{ ok: boolean; tags?: string[]; error?: string }> {
  return (await (await apiFetch(
    apiUrl(`/api/homework/mistakes/${encodeURIComponent(mistakeId)}/tags`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tags }),
    },
  )).json()) as { ok: boolean; tags?: string[]; error?: string };
}


/** 视频课件近 N 天成功率/耗时统计（本地）。 */
export async function fetchVideoLessonStats(days = 30): Promise<{
  ok: boolean;
  total?: number;
  success?: number;
  failed?: number;
  cancelled?: number;
  success_rate?: number | null;
  avg_duration_s?: number | null;
  p50_duration_s?: number | null;
  p90_duration_s?: number | null;
  recent_failures?: Array<{ ts?: number; duration_s?: number; error?: string }>;
}> {
  return (await (await apiFetch(
    apiUrl(`/api/homework/video-lessons/stats?days=${days}`),
  )).json()) as {
    ok: boolean;
    total?: number;
    success?: number;
    failed?: number;
    cancelled?: number;
    success_rate?: number | null;
    avg_duration_s?: number | null;
    p50_duration_s?: number | null;
    p90_duration_s?: number | null;
    recent_failures?: Array<{ ts?: number; duration_s?: number; error?: string }>;
  };
}

export interface MistakeVariant {
  teaching_sources?: {title:string;locator:string}[];
  text: string;
  answer: string;
  difficulty?: "easier" | "same" | "harder";
  needs_diagram?: boolean;
  diagram_hint?: string;
}

/** 为一道错题生成/取回 3 道变式（同知识点、同陷阱）。 */
export async function generateMistakeVariants(
  mistakeId: string,
  count = 3,
  regenerate = false,
): Promise<{ ok: boolean; variants?: MistakeVariant[]; error?: string }> {
  return (await (await apiFetch(
    apiUrl(`/api/homework/mistakes/${encodeURIComponent(mistakeId)}/variants`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ count, regenerate }),
    },
  )).json()) as { ok: boolean; variants?: MistakeVariant[]; error?: string };
}

/** 批改变式练习（不推进原错题调度）。 */
export async function gradeVariant(payload: {
  question_text: string;
  child_answer: string;
  correct_answer: string;
  mistake_id?: string;
  knowledge_point?: string;
  subject?: string;
  grade_band?: string;
  difficulty?: string;
}): Promise<{
  ok: boolean;
  correct?: boolean | null;
  explanation?: string;
  correct_answer?: string;
  error?: string;
}> {
  return (await (await apiFetch(apiUrl("/api/homework/variant-grade"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })).json()) as {
    ok: boolean;
    correct?: boolean | null;
    explanation?: string;
    correct_answer?: string;
    error?: string;
  };
}

/** 智能组卷：按薄弱度/到期/知识点覆盖选错题。 */
export async function planWorksheet(payload: {
  child_id?: string;
  mode?: "weak" | "review" | "mixed";
  count?: number;
}): Promise<{ ok: boolean; mode?: string; count?: number; mistake_ids?: string[]; mistakes?: MistakeEntry[]; error?: string }> {
  return (await (await apiFetch(apiUrl("/api/homework/worksheet/plan"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // 缺省按当前学习档案组卷；跨档案时服务端默认 child_id=default 会挑错题。
    body: JSON.stringify({ ...payload, child_id: payload.child_id || getActiveChildId() }),
  })).json()) as {
    ok: boolean;
    mode?: string;
    count?: number;
    mistake_ids?: string[];
    mistakes?: MistakeEntry[];
    error?: string;
  };
}
