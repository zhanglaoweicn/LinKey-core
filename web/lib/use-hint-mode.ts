"use client";

/**
 * 订阅「过程模式」（提示优先）状态。
 *
 * 过程模式的状态存在 localStorage，并由 `linkey-hint-mode` 事件通知同页的
 * 其他组件；聊天消息列表不在 Composer 的组件树里，必须自己订阅，否则
 * 画图卡片会在"答案留给你"的横幅旁边继续显示结论。
 */

import { useEffect, useState } from "react";

import { HINT_MODE_EVENT, isHintModeOn } from "@/lib/ask-question";

export function useHintMode(sessionId?: string | null): boolean {
  const [on, setOn] = useState(false);

  useEffect(() => {
    const sync = () => setOn(isHintModeOn(sessionId ?? undefined));
    sync();
    window.addEventListener(HINT_MODE_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(HINT_MODE_EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, [sessionId]);

  return on;
}
