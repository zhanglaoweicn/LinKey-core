/**
 * Fast / Guided 学习模式（2026-11-26）。
 *
 * Fast：直接讲解。
 * Guided：先让学生讲思路，AI 一次只问一个最小下一步，卡住再逐级提示。
 *
 * 入口动作会显式设置模式；聊天里的切换器也读写同一份偏好。
 * 只存模式名，不存题目/答案。
 */

export type AnswerMode = "fast" | "guided";

const KEY = "linkey.answer-mode";
export const ANSWER_MODE_EVENT = "linkey-answer-mode";

export function getAnswerMode(): AnswerMode {
  if (typeof window === "undefined") return "guided";
  try {
    return window.localStorage.getItem(KEY) === "fast" ? "fast" : "guided";
  } catch {
    return "guided";
  }
}

export function setAnswerMode(mode: AnswerMode): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(KEY, mode);
  } catch {
    /* 隐私模式：本次会话仍可通过事件生效 */
  }
  window.dispatchEvent(new Event(ANSWER_MODE_EVENT));
}

export function guidedPrefix(): string {
  return [
    "【学习模式：你来讲】",
    "先让我说思路；不要直接给答案或完整过程；每次只问我一个最小下一步问题；如果我卡住，再逐级提示；最后让我自己总结方法。",
  ].join("\n");
}
