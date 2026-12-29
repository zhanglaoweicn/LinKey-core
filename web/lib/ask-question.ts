/**
 * “问一道题”交接（2026-11-19）。
 *
 * 导航/今日页点“问一道题”时：
 * - 进入“讲题”的新对话，不再自动弹出摄像头（2026-12-06：高拍仪弹窗
 *   会让用户以为必须拍照；相机改为用户主动点“拍照导入”才开）；
 * - 标记 hint-mode：聊天里的首轮回答只给提示，不直接给完整答案；
 * - 派发事件，若聊天已经打开则收起右侧旧卷面板，不必等路由刷新。
 */

import { logSeedEvent } from "@/lib/seed-log";
import { setAnswerMode } from "@/lib/answer-mode";

export const HINT_MODE_KEY = "linkey.hint-mode"; // 一次性交接标记（pending）
export const HINT_SESSIONS_KEY = "linkey.hint-sessions";
export const HINT_TOPICS_KEY = "linkey.hint-topics";
export const HINT_TOPIC_KEY = "linkey.hint-topic";
export const HINT_COUNTS_KEY = "linkey.hint-counts";
export const HINT_ATTEMPTS_KEY = "linkey.hint-attempts";
// “问一道题”是开新题：右侧面板据此跳过"恢复上一份卷子"。
export const ASK_QUESTION_KEY = "linkey.ask-question-pending";
export const HINT_MODE_EVENT = "linkey-hint-mode";
// 只用于“已经在聊天页再点问一道题”时收起旧面板；不再驱动相机。
export const ASK_QUESTION_EVENT = "linkey-ask-question";

function write(key: string, value: string) {
  try {
    window.sessionStorage.setItem(key, value);
  } catch {
    /* 隐私模式/禁用 storage：不影响进入聊天 */
  }
}

function read(key: string): string {
  try {
    return window.sessionStorage.getItem(key) || "";
  } catch {
    return "";
  }
}

const COOKIE_LIMIT = 3600;

/** Cookie 按 host 生效、不按端口；应用每次启动会换端口，靠它把提示状态带过去。 */
function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const prefix = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const item = part.trim();
    if (item.startsWith(prefix)) return decodeURIComponent(item.slice(prefix.length));
  }
  return null;
}

function compactForCookie(value: unknown): string {
  let raw = JSON.stringify(value);
  if (raw.length <= COOKIE_LIMIT) return raw;
  if (value && typeof value === "object" && !Array.isArray(value)) {
    const entries = Object.entries(value as Record<string, unknown>);
    // 对象键按写入顺序排列；丢最旧的条目，保留最近会话。
    while (entries.length > 1 && JSON.stringify(Object.fromEntries(entries)).length > COOKIE_LIMIT) {
      entries.shift();
    }
    raw = JSON.stringify(Object.fromEntries(entries));
  }
  return raw;
}

function writeCookie(name: string, value: string) {
  if (typeof document === "undefined" || value.length > COOKIE_LIMIT) return;
  document.cookie = `${name}=${encodeURIComponent(value)}; path=/; max-age=31536000; SameSite=Lax`;
}

/** 提示状态要跨应用重启保留；pending 交接标记仍留在 sessionStorage。 */
function readJSON<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(key);
    if (raw) return JSON.parse(raw) as T;
    // 端口变化后 localStorage 是空 origin；cookie 按 host 保留，用它兜底。
    const cookie = readCookie(key);
    if (cookie) {
      try {
        window.localStorage.setItem(key, cookie);
      } catch {
        /* ignore */
      }
      return JSON.parse(cookie) as T;
    }
    // 从旧版 sessionStorage 迁移一次，不让升级丢掉当前会话的提示状态。
    const legacy = window.sessionStorage.getItem(key);
    if (legacy) {
      window.localStorage.setItem(key, legacy);
      return JSON.parse(legacy) as T;
    }
    return fallback;
  } catch {
    return fallback;
  }
}

function writeJSON(key: string, value: unknown) {
  try {
    const raw = compactForCookie(value);
    window.localStorage.setItem(key, raw);
    writeCookie(key, raw);
  } catch {
    /* ignore */
  }
}

/** 会话键：用聊天会话 id；没有 id 时归到 draft，首条消息创建会话后再迁移。 */
function sessionKey(sessionId?: string): string {
  const sid = String(sessionId || "").trim();
  return sid ? `s:${sid}` : "draft";
}

function hintSessions(): Record<string, boolean> {
  return readJSON<Record<string, boolean>>(HINT_SESSIONS_KEY, {});
}

function hintTopics(): Record<string, string> {
  return readJSON<Record<string, string>>(HINT_TOPICS_KEY, {});
}

/** 题目指纹：只用于把“提示状态”绑到这道题，不上传、不参与答题。 */
export function problemKey(text: string): string {
  let h = 0;
  const raw = String(text || "").replace(/\s+/g, "").slice(0, 400);
  for (let i = 0; i < raw.length; i += 1) h = (h * 31 + raw.charCodeAt(i)) | 0;
  return `p${(h >>> 0).toString(36)}`;
}

function setHintSession(sessionId: string | undefined, on: boolean) {
  const map = hintSessions();
  const key = sessionKey(sessionId);
  if (on) map[key] = true;
  else delete map[key];
  writeJSON(HINT_SESSIONS_KEY, map);
}

export function startAskQuestion(): void {
  if (typeof window === "undefined") return;
  logSeedEvent("hint.start", { source: "ask_question" });
  setAnswerMode("guided");
  write(HINT_MODE_KEY, "1");
  write(HINT_TOPIC_KEY, "pending");
  recordHintStep(undefined, "start");
  write(ASK_QUESTION_KEY, String(Date.now()));
  window.dispatchEvent(new Event(HINT_MODE_EVENT));
  window.dispatchEvent(new Event(ASK_QUESTION_EVENT));
}

/**
 * 消费“刚点了问一道题”标记。ChatWorkspace 用它决定是否恢复上一份卷子的
 * 右侧 tab——开新题时不该把旧卷浮层拉回来（2026-11-23 真机：点问一道题，
 * 右侧浮出上一题，且关闭后重试循环又把它拉回，要点好几次才消失）。
 */
/**
 * “问一道题”是否刚发起（默认 5 分钟内有效）。只读不消费：点击后可能紧跟
 * 一次路由跳转（会话页 → 新会话页），草稿页挂载时消费掉的话，首条消息
 * 绑定会话后的那次重挂载又会把上一份卷子恢复出来。
 */
export function askQuestionPending(maxAgeMs = 5 * 60 * 1000): boolean {
  if (typeof window === "undefined") return false;
  const at = Number(read(ASK_QUESTION_KEY) || 0);
  if (!at) return false;
  if (Date.now() - at > maxAgeMs) {
    clearAskQuestionPending();
    return false;
  }
  return true;
}

export function clearAskQuestionPending(): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(ASK_QUESTION_KEY);
  } catch {
    /* ignore */
  }
}

/** 只开提示模式，不唤起相机（画布/错题卡已有题面）。
 *  不传 sessionId = 交给下一个打开的聊天会话（pending）；传了 = 只作用于该会话。 */
export function startHintMode(topic?: string, sessionId?: string): void {
  if (typeof window === "undefined") return;
  const key = String(topic || "general").trim() || "general";
  setAnswerMode("guided");
  logSeedEvent("hint.start", { source: "canvas", topic: key });
  if (sessionId) {
    setHintSession(sessionId, true);
    const map = hintTopics();
    map[sessionKey(sessionId)] = key;
    writeJSON(HINT_TOPICS_KEY, map);
  } else {
    write(HINT_MODE_KEY, "1");
    write(HINT_TOPIC_KEY, key);
  }
  recordHintStep(sessionId, "start");
  window.dispatchEvent(new Event(HINT_MODE_EVENT));
}

export function stopHintMode(sessionId?: string): void {
  if (typeof window === "undefined") return;
  if (sessionId) {
    setHintSession(sessionId, false);
    const map = hintTopics();
    delete map[sessionKey(sessionId)];
    writeJSON(HINT_TOPICS_KEY, map);
  }
  try {
    window.sessionStorage.removeItem(HINT_MODE_KEY);
    window.sessionStorage.removeItem(HINT_TOPIC_KEY);
  } catch {
    /* ignore */
  }
  window.dispatchEvent(new Event(HINT_MODE_EVENT));
}

/** 只读判断，不消费 pending。ChatComposer 挂载时先用 adoptPendingHint。 */
export function isHintModeOn(sessionId?: string): boolean {
  if (typeof window === "undefined") return false;
  if (sessionId) return Boolean(hintSessions()[sessionKey(sessionId)]);
  // 草稿会话（还没有 id）也要认：问一道题先落 draft，首条消息后才迁移到
  // 真实 session；消息列表在路由更新前可能仍拿到 null。
  return read(HINT_MODE_KEY) === "1" || Boolean(hintSessions().draft);
}

/** 把“从画布/今日页带过来”的一次性提示标记落到当前聊天会话。
 *  新会话还没有 id 时落到 draft；首条消息创建 id 后用 migrateHintSession 迁移。 */
export function adoptPendingHint(sessionId?: string): boolean {
  if (typeof window === "undefined") return false;
  const pending = read(HINT_MODE_KEY) === "1";
  if (pending) {
    setHintSession(sessionId, true);
    const topic = read(HINT_TOPIC_KEY) || "general";
    const map = hintTopics();
    map[sessionKey(sessionId)] = topic;
    writeJSON(HINT_TOPICS_KEY, map);
    try {
      window.sessionStorage.removeItem(HINT_MODE_KEY);
      window.sessionStorage.removeItem(HINT_TOPIC_KEY);
    } catch {
      /* ignore */
    }
    return true;
  }
  const map = hintSessions();
  const key = sessionKey(sessionId);
  if (sessionId && !map[key] && map.draft) {
    // 新会话首条消息发出后，ChatComposer 可能整体重挂载，来不及走
    // migrateHintSession；这里兜底把 draft 的提示状态带到当前会话。
    map[key] = true;
    delete map.draft;
    writeJSON(HINT_SESSIONS_KEY, map);
    const topics = hintTopics();
    if (topics.draft) {
      topics[key] = topics.draft;
      delete topics.draft;
      writeJSON(HINT_TOPICS_KEY, topics);
    }
    return true;
  }
  return Boolean(map[key]);
}

/** 首条消息把 draft 聊天变成真实会话时，把提示状态带过去；不跨真实会话迁移。 */
export function migrateHintSession(fromId?: string, toId?: string): void {
  if (typeof window === "undefined") return;
  if (fromId || !toId) return;
  const map = hintSessions();
  if (map.draft) {
    map[sessionKey(toId)] = true;
    delete map.draft;
    writeJSON(HINT_SESSIONS_KEY, map);
  }
  const topics = hintTopics();
  if (topics.draft) {
    topics[sessionKey(toId)] = topics.draft;
    delete topics.draft;
    writeJSON(HINT_TOPICS_KEY, topics);
  }
  const counts = readJSON<Record<string, Record<string, number>>>(HINT_COUNTS_KEY, {});
  if (counts.draft) {
    counts[sessionKey(toId)] = { ...counts.draft, ...(counts[sessionKey(toId)] || {}) };
    delete counts.draft;
    writeJSON(HINT_COUNTS_KEY, counts);
  }
}

/** 把当前会话的提示主题切到具体题目（相机读完题后调用）。 */
export function focusHintTopic(topic: string, sessionId?: string): void {
  if (typeof window === "undefined") return;
  const key = String(topic || "general").trim() || "general";
  const map = hintTopics();
  map[sessionKey(sessionId)] = key;
  writeJSON(HINT_TOPICS_KEY, map);
  if (!sessionId) write(HINT_TOPIC_KEY, key);
}

/** 当前提示对应的题目指纹；没有则返回空串。 */
export function currentHintTopic(sessionId?: string): string {
  if (typeof window === "undefined") return "";
  if (!sessionId && read(HINT_MODE_KEY) === "1") return read(HINT_TOPIC_KEY) || "pending";
  return hintTopics()[sessionKey(sessionId)] || "";
}

/** 记录提示使用（本地，不上传）：start=首轮，more=再提示，full=看完整讲解，attempt=先说说。 */
export function recordHintStep(
  sessionId: string | undefined,
  kind: "start" | "more" | "full" | "attempt",
): void {
  if (typeof window === "undefined") return;
  logSeedEvent("hint.step", { kind, topic: currentHintTopic(sessionId) || "pending" });
  const key = sessionKey(sessionId);
  const map = readJSON<Record<string, Record<string, number>>>(HINT_COUNTS_KEY, {});
  const row = map[key] || {};
  row[kind] = (row[kind] || 0) + 1;
  map[key] = row;
  writeJSON(HINT_COUNTS_KEY, map);
}

export function readHintCounts(sessionId?: string): Record<string, number> {
  if (typeof window === "undefined") return {};
  return readJSON<Record<string, Record<string, number>>>(HINT_COUNTS_KEY, {})[sessionKey(sessionId)] || {};
}

/** 学生“先说说自己想到哪一步”的草稿/提交，按会话保存，重启不丢。 */
export function saveHintAttempt(sessionId: string | undefined, text: string): void {
  if (typeof window === "undefined") return;
  const value = String(text || "").trim().slice(0, 1200);
  const map = readJSON<Record<string, string>>(HINT_ATTEMPTS_KEY, {});
  const key = sessionKey(sessionId);
  if (value) map[key] = value;
  else delete map[key];
  writeJSON(HINT_ATTEMPTS_KEY, map);
}

export function readHintAttempt(sessionId?: string): string {
  if (typeof window === "undefined") return "";
  return readJSON<Record<string, string>>(HINT_ATTEMPTS_KEY, {})[sessionKey(sessionId)] || "";
}

export function clearHintAttempt(sessionId?: string): void {
  saveHintAttempt(sessionId, "");
}

/**
 * “问一道题”拍完/读完后的沉淀：
 * - 会话已经在读题时归档到试题集，补一个可辨认的名字；
 * - 当前这道题明确是“不会做”，直接收进错题本（needs_review=false）；
 * - 其他题仍留在原卷里，之后可在试题集/错题本补收。
 */
export async function archiveStuckQuestion(args: {
  sessionId?: string;
  problem?: {
    question_text?: string;
    question_latex?: string;
    subject?: string;
    options?: Record<string, string>;
  };
}): Promise<void> {
  const sid = String(args.sessionId || "").trim();
  const problem = args.problem;
  const text = String(problem?.question_text || "").trim();
  if (!sid || !text) return;
  try {
    const { cleanPaperTitle } = await import("@/lib/paper-title");
    const title = cleanPaperTitle(text).slice(0, 28);
    if (title) {
      const { renameHomeworkSession } = await import("@/lib/homework-api");
      await renameHomeworkSession(sid, `单题·${title}`).catch(() => false);
    }
  } catch {
    /* 命名失败不影响收题 */
  }
  try {
    const { saveMistake } = await import("@/lib/homework-api");
    await saveMistake({
      question_text: text,
      question_latex: problem?.question_latex,
      subject: problem?.subject,
      options: problem?.options,
      source_page_id: sid,
      needs_review: false,
    });
  } catch {
    /* 收题失败不阻塞讲解 */
  }
}
