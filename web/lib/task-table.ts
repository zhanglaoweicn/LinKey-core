/**
 * 本地异步任务表（2026-11-26，参考 Gauth 的 UGC 生成任务三件套）。
 *
 * 长耗时任务（变式/课件等）不必把用户锁在弹窗里：
 * - 创建 running 任务；
 * - 用户可离开当前页；
 * - 完成/失败后写入 unread；
 * - 右下角提示，点开去对应页面；
 * - 已读后不再重复弹。
 *
 * 只存本地：localStorage，含任务标题与一个 ref（如 mistake_id），
 * 不放题目正文、答案或任何学生数据。
 */

export type LocalTaskKind = "variants" | "course" | "paper";
export type LocalTaskStatus = "running" | "done" | "failed";

export interface LocalTask {
  id: string;
  kind: LocalTaskKind;
  title: string;
  /** 回跳锚点：变式任务存 mistake_id；其他任务可存路由或资源 id */
  ref: string;
  status: LocalTaskStatus;
  createdAt: number;
  updatedAt: number;
  seen: boolean;
  error?: string;
  resultCount?: number;
}

export const TASKS_EVENT = "linkey-tasks-changed";
const STORAGE_KEY = "linkey.tasks.v1";
const MAX_TASKS = 50;

let memory: LocalTask[] = [];

function read(): LocalTask[] {
  if (typeof window === "undefined") return memory;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return memory;
    const parsed = JSON.parse(raw) as LocalTask[];
    if (!Array.isArray(parsed)) return memory;
    memory = parsed.filter(
      (task) =>
        task &&
        typeof task.id === "string" &&
        (task.status === "running" || task.status === "done" || task.status === "failed"),
    );
    return memory;
  } catch {
    return memory;
  }
}

function write(tasks: LocalTask[]): void {
  memory = tasks.slice(0, MAX_TASKS);
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(memory));
    } catch {
      /* 隐私模式/配额满：本次会话仍用内存副本 */
    }
    window.dispatchEvent(new Event(TASKS_EVENT));
  }
}

function newId(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `task-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  }
}

export function createTask(input: {
  kind: LocalTaskKind;
  title: string;
  ref: string;
}): LocalTask {
  const now = Date.now();
  const task: LocalTask = {
    id: newId(),
    kind: input.kind,
    title: String(input.title || "").slice(0, 80),
    ref: String(input.ref || ""),
    status: "running",
    createdAt: now,
    updatedAt: now,
    seen: false,
  };
  write([task, ...read()]);
  return task;
}

export function updateTask(
  id: string,
  patch: Partial<Pick<LocalTask, "title" | "ref" | "status" | "error" | "resultCount" | "seen">>,
): void {
  const tasks = read().map((task) =>
    task.id === id
      ? {
          ...task,
          ...patch,
          updatedAt: Date.now(),
          // 进入完成/失败态时默认未读；调用方显式 seen:true 时保留。
          seen: patch.seen ?? (patch.status && patch.status !== "running" ? false : task.seen),
        }
      : task,
  );
  write(tasks);
}

export function listTasks(): LocalTask[] {
  return read().slice().sort((a, b) => b.updatedAt - a.updatedAt);
}

/** 完成或失败且未读的任务，最新优先。 */
export function unreadTasks(): LocalTask[] {
  return listTasks().filter((task) => task.status !== "running" && !task.seen);
}

export function markTaskSeen(id: string): void {
  updateTask(id, { seen: true });
}

/** 清理超过保留期的已读任务（默认 7 天），避免本地任务表越积越大。 */
export function pruneTasks(maxAgeMs = 7 * 86400000): void {
  const now = Date.now();
  write(read().filter((task) => task.status === "running" || now - task.updatedAt < maxAgeMs));
}
