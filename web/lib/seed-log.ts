/**
 * 种子期本地事件日志。
 *
 * 只记录“发生了什么”和数量/耗时/错误码，不记录题目、答案、Key。
 * 存 localStorage，最多 300 条；设置页“复制诊断信息”会带上最近 50 条。
 */

import { getActiveChildId } from "@/lib/tutor-profile-api";

const KEY = "linkey.seed-events";
const MAX_EVENTS = 300;

export type SeedEventValue = string | number | boolean | null | undefined;

export interface SeedEvent {
  ts: number;
  name: string;
  child?: string;
  props?: Record<string, SeedEventValue>;
}

function safeProps(props?: Record<string, SeedEventValue>): Record<string, SeedEventValue> | undefined {
  if (!props) return undefined;
  const out: Record<string, SeedEventValue> = {};
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined) continue;
    if (typeof value === "string") {
      // 防止误传题干/答案：只留短字符串，且不记录大段文本。
      out[key] = value.slice(0, 80);
    } else if (typeof value === "number" || typeof value === "boolean" || value === null) {
      out[key] = value;
    }
  }
  return out;
}

export function logSeedEvent(name: string, props?: Record<string, SeedEventValue>): void {
  if (typeof window === "undefined") return;
  try {
    const raw = window.localStorage.getItem(KEY);
    const list: SeedEvent[] = raw ? JSON.parse(raw) : [];
    list.push({
      ts: Date.now(),
      name: String(name || "event").slice(0, 80),
      child: getActiveChildId(),
      props: safeProps(props),
    });
    const trimmed = list.slice(-MAX_EVENTS);
    window.localStorage.setItem(KEY, JSON.stringify(trimmed));
  } catch {
    /* 存储不可用不影响产品 */
  }
}

export function readSeedEvents(limit = 50): SeedEvent[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(KEY);
    const list: SeedEvent[] = raw ? JSON.parse(raw) : [];
    return list.slice(-Math.max(1, limit));
  } catch {
    return [];
  }
}

export function seedEventCount(): number {
  if (typeof window === "undefined") return 0;
  try {
    const raw = window.localStorage.getItem(KEY);
    const list = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list.length : 0;
  } catch {
    return 0;
  }
}

export function clearSeedEvents(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    /* ignore */
  }
}
