"use client";
/**
 * 会话身份（sessionStorage `linkey-role`）的唯一读取入口（2026-12-08）。
 *
 * 背景：身份写在 sessionStorage 里，属于"外部状态"。原实现散落在多个页面的
 * `useEffect` 里先读再 `setState`，会有两个问题：
 *   1. 读身份要多渲染一帧（React Compiler 因 set-state-in-effect 直接跳过优化）；
 *   2. 服务端渲染时读不到，容易写成 hydration 不一致。
 * 用 `useSyncExternalStore` 读：服务端按"没有身份"出骨架，hydration 后取真值。
 *
 * 订阅留空：换身份要经 /lock（整页路由）或家长视图的按钮，回来时组件重新挂载，
 * 天然会重读；这里只保证首帧正确，不追运行中的存储变更。
 */

import { useSyncExternalStore } from "react";

export const ROLE_KEY = "linkey-role";

export type SessionRole = "student" | "parent" | "";

export function readSessionRole(): SessionRole {
  try {
    const role = sessionStorage.getItem(ROLE_KEY) || "";
    return role === "student" || role === "parent" ? role : "";
  } catch {
    /* 隐私模式禁用存储：按未选身份处理 */
    return "";
  }
}

export function setSessionRole(role: Exclude<SessionRole, "">): void {
  try {
    sessionStorage.setItem(ROLE_KEY, role);
  } catch {
    /* 存不进去时由 GateGuard 兜回 /lock */
  }
}

export function clearSessionRole(): void {
  try {
    sessionStorage.removeItem(ROLE_KEY);
  } catch {
    /* 同上 */
  }
}

const subscribe = () => () => {};
const getServerRole = (): SessionRole => "";

/** 当前会话身份；服务端与 hydration 首帧固定为 ""（未选身份）。 */
export function useSessionRole(): SessionRole {
  return useSyncExternalStore(subscribe, readSessionRole, getServerRole);
}
