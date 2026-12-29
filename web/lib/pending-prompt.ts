/**
 * Hand a starting message from one surface to another's composer.
 *
 * Settings opens chat with a configuration request ready to read and send.
 * Mastery hand-off cards prefill the opening line in a study conversation.
 *
 * sessionStorage rather than a query parameter on purpose — the chat route is
 * a catch-all segment, and reading search params there would pull the whole
 * page into a client-side bailout for what is a one-shot hand-off. It is also
 * consumed exactly once: a refresh must not retype a message the user already
 * sent or deliberately cleared.
 *
 * Scoped per destination because the slots are not interchangeable. A prompt
 * written for a mastery path would be nonsense in the reader, so a hand-off the
 * learner declined must not leak into whichever surface they open next.
 */
import { browserStorage } from "@/shared/storage";

const PENDING_PROMPT_KEY = "deeptutor.pendingPrompt";
const PAYLOAD_PREFIX = "json:";

function keyFor(scope: string): string {
  const clean = scope.trim();
  return clean ? `${PENDING_PROMPT_KEY}.${clean}` : PENDING_PROMPT_KEY;
}

/**
 * Collapse a doubled question label at the head of a hand-off prompt.
 *
 * Every surface builds `题目：${p.text}`, but `p.text` for a paper problem is
 * the OCR line, which already starts with `题目：`. The learner then reads
 * "题目：题目：…" in the composer before sending. Folding it here covers all
 * callers at once instead of editing a dozen template strings.
 */
const QUESTION_LABEL = "(?:题目|问题|Question)";
// Anchor at a line start: a doubled label is always the outer template plus the
// OCR line's own label. Mid-sentence occurrences ("回答问题：题目：…") are
// content, not duplication, and must be left alone.
const DOUBLED_LABEL_RE = new RegExp(
  `(^|\\n)([ \\t]*)(${QUESTION_LABEL})\\s*[:：]\\s*${QUESTION_LABEL}\\s*[:：][ \\t]*`,
  "gi"
);

export function collapseQuestionLabel(text: string): string {
  let out = String(text ?? "");
  const fold = (_match: string, lead: string, indent: string, label: string) =>
    `${lead}${indent}${/^q/i.test(label) ? "Question: " : `${label}：`}`;
  // Three passes handle a triple label without looping forever on odd input.
  for (let i = 0; i < 3; i += 1) {
    const next = out.replace(DOUBLED_LABEL_RE, fold);
    if (next === out) break;
    out = next;
  }
  return out;
}

export function setPendingPrompt(text: string, scope = ""): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw("session", keyFor(scope), collapseQuestionLabel(text));
  } catch {
    // Private-mode browsers reject sessionStorage; the user still lands on the
    // destination, just with an empty composer.
  }
}

export function consumePendingPrompt(scope = ""): string {
  if (typeof window === "undefined") return "";
  try {
    const key = keyFor(scope);
    const value = browserStorage.readRaw("session", key);
    // 带 payload 前缀的条目归 consumePendingPromptPayload 所有：这里跳过
    // （不读不删），否则两个消费者挂载竞争会把 JSON 原文填进输入框。
    if (value && value.startsWith(PAYLOAD_PREFIX)) return "";
    if (value) browserStorage.removeRaw("session", key);
    return value ?? "";
  } catch {
    return "";
  }
}

/**
 * Hand-off payload with an optional image (拍题讲解：题面文本 + 裁出的题图).
 * Stored as JSON in the same one-shot session slot; consumed by ChatWorkspace
 * which turns the data URL back into a File and feeds the attachment pipeline.
 */
export interface PendingPromptPayload {
  solveOwner?: string;
  createdAt?: number;
  text: string;
  imageDataUrl?: string;
  /** 交接时目标能力：deep_solve（默认解题）或 video_lesson（讲解课件）等 */
  capability?: string;
  /** 整卷会话 id：面板据此从 GET /homework/session/{sid} 加载整卷题目队列 */
  paperSessionId?: string;
  /** 画图讲解等需要配置确认的能力：交接时用默认设置自动确认并发送 */
  autoConfig?: boolean;
  /**
   * “先讲思路”交接：到达聊天页后再把提示模式落到当前会话。
   * 仅靠跳转前的 pending 标记，在“已有会话重载/新会话自动发送”的竞态下
   * 会丢，学生只看到留白答案却没有“我算出来了/直接看答案”的操作条。
   */
  hintTopic?: string;
  /**
   * 这一轮挂哪些工具。拍题讲题会把原题裁图一起发过去，题目本身就在手上，
   * 联网搜答案/跑代码只会让它去"核对公开解析"——2026-11-27 实测一轮拖到
   * 9 分钟、答案里还夹着"我先确认工作区"这类过程话术。交接方传 [] 表示
   * 只用模型自己的推导。
   */
  tools?: string[];
  /**
   * 是否在预填后自动发送。默认 true（旧交接保持原行为）；
   * “问一道题”设为 false——题目照片还没拍，不能先把一句“我拍给你”发出去。
   */
  autoSend?: boolean;
  checkImage?: boolean;
  /** 已知学科（math/physics/…）：随 turn config 提交，供学科 × 学段策略使用。 */
  subject?: string;
  /** 已知学段（primary_low/primary_high/junior/senior_high）。 */
  gradeBand?: string;
  materialLesson?: {source: string; point: string; micro: boolean};
}

/* ── 当前整卷（v4 跨页续解）──────────────────────────────────────
 * 队列的权威数据在后端 GET /homework/session/{sid}（跨页合并去重、
 * TTL 内持久）。这里只记"当前整卷是哪一份"——localStorage 持久，
 * 导航/刷新/重进对话都不丢；讲完一份拍下一份时被新会话覆盖。
 * 已讲状态也按整卷存，跨刷新累计。
 */
const ACTIVE_PAPER_KEY = "linkey.active-paper";

export function setActivePaper(sessionId: string): void {
  if (typeof window === "undefined" || !sessionId) return;
  try {
    browserStorage.writeRaw("local", ACTIVE_PAPER_KEY, sessionId);
  } catch { /* 私有模式 */ }
}

export function getActivePaper(): string {
  if (typeof window === "undefined") return "";
  try {
    return browserStorage.readRaw("local", ACTIVE_PAPER_KEY) ?? "";
  } catch {
    return "";
  }
}

export function clearActivePaper(): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.removeRaw("local", ACTIVE_PAPER_KEY);
  } catch { /* ignore */ }
}

/** 整卷已讲指纹（题面文本），按会话分键，与后端会话 TTL 同生命周期语义。 */
export function paperSolvedKey(sessionId: string): string {
  return `linkey.paper-solved.${sessionId}`;
}

export function getPaperSolved(sessionId: string): string[] {
  if (typeof window === "undefined" || !sessionId) return [];
  try {
    const raw = browserStorage.readRaw("local", paperSolvedKey(sessionId));
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr.filter((x: unknown) => typeof x === "string" && x) : [];
  } catch {
    return [];
  }
}

export function markPaperProblemSolved(sessionId: string, text: string): void {
  if (typeof window === "undefined" || !sessionId || !text) return;
  try {
    const solved = getPaperSolved(sessionId);
    if (solved.includes(text)) return;
    browserStorage.writeRaw("local", paperSolvedKey(sessionId), JSON.stringify([...solved, text]));
  } catch { /* 私有模式 */ }
}

export function setPendingPromptPayload(payload: PendingPromptPayload, scope = ""): boolean | undefined {
  if (typeof window === "undefined") return;
  try {
    const normalized = { ...payload, text: collapseQuestionLabel(payload.text) };
    const key = keyFor(scope);
    browserStorage.removeRaw("session", key);
    if (browserStorage.writeRaw("session", key, PAYLOAD_PREFIX + JSON.stringify(normalized)))return true;
    if (payload.solveOwner)return false;
    if (normalized.imageDataUrl) {
      browserStorage.writeRaw("session", key, PAYLOAD_PREFIX + JSON.stringify({
        ...normalized, imageDataUrl: undefined, autoSend: false, checkImage: true,
      }));
    }
  } catch {
    if(payload.solveOwner)return false;
  }
}

export function consumePendingPromptPayload(scope = ""): PendingPromptPayload | null {
  if (typeof window === "undefined") return null;
  try {
    const key = keyFor(scope);
    const raw = browserStorage.readRaw("session", key);
    // 只消费自己的 payload 条目；纯文本条目归 consumePendingPrompt。
    if (!raw || !raw.startsWith(PAYLOAD_PREFIX)) return null;
    browserStorage.removeRaw("session", key);
    const parsed = JSON.parse(raw.slice(PAYLOAD_PREFIX.length)) as PendingPromptPayload;
    return parsed.text || parsed.imageDataUrl ? parsed : null;
  } catch {
    return null;
  }
}

/**
 * Reads the pending handoff payload's capability WITHOUT consuming it.
 * Mount-time effects use this to defer behavior (e.g. the "restore paper
 * tab" effect must not steal focus from the visualize config-card gate)
 * while the real consumer still runs `consumePendingPromptPayload` once.
 */
export function peekPendingPromptCapability(scope = ""): string | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = browserStorage.readRaw("session", keyFor(scope));
    if (!raw || !raw.startsWith(PAYLOAD_PREFIX)) return null;
    const parsed = JSON.parse(raw.slice(PAYLOAD_PREFIX.length)) as PendingPromptPayload;
    return parsed.capability || null;
  } catch {
    return null;
  }
}

/** Decode a data URL (base64) into a Blob without touching network fetch. */
export function dataUrlToBlob(dataUrl: string): Blob | null {
  const match = /^data:([^;,]+)?(;base64)?,(.*)$/.exec(dataUrl);
  if (!match) return null;
  const mime = match[1] || "application/octet-stream";
  try {
    if (!match[2]) {
      // percent-encoded UTF-8 (non-base64 data URL)
      const text = decodeURIComponent(match[3]);
      return new Blob([text], { type: mime });
    }
    const binary = atob(match[3]);
    const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
    return new Blob([bytes], { type: mime });
  } catch {
    return null;
  }
}

/**
 * 待回写的"已讲"记录（2026-11-18）。
 *
 * 画布/题目列表 → 讲题 会从 /tutor/chat 跳到 /tutor/chat/<sessionId>，
 * 这是两个路由组件，ChatWorkspace 会重挂载；只放在 useRef 里的待写记录
 * 随之丢失，导致"讲完不显示已讲"。改存 sessionStorage：同一轮结束（或
 * 重挂载后回合已结束时）由 ChatWorkspace 取回并写入 mark-solved。
 */
export interface PendingSolveRecord {
  paperSessionId: string;
  problemText: string;
  at: number;
}

const PENDING_SOLVE_KEY = "deeptutor.pendingSolve";

export function setPendingSolve(record: Omit<PendingSolveRecord, "at">): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw("session", PENDING_SOLVE_KEY, JSON.stringify({ ...record, at: Date.now() }));
  } catch {
    // 私有模式：退化为仅内存记录（调用方同时保留 ref）
  }
}

export function peekPendingSolve(): PendingSolveRecord | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = browserStorage.readRaw("session", PENDING_SOLVE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as PendingSolveRecord;
    if (!parsed?.paperSessionId || !parsed?.problemText) return null;
    // 超过 6 小时的记录不再可信（用户早已离开这一轮）
    if (Date.now() - Number(parsed.at || 0) > 6 * 3600 * 1000) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function clearPendingSolve(): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.removeRaw("session", PENDING_SOLVE_KEY);
  } catch {
    // 忽略
  }
}
