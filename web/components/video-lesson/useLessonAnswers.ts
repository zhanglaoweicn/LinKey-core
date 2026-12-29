"use client";

import { useEffect, useState, type RefObject } from "react";
import { apiFetch, apiUrl } from "@/shared/api/client";
import { getActiveChildId } from "@/lib/tutor-profile-api";

export type CheckResult = {
  ok?: boolean; recorded?: boolean; guidance?: string; prior?: string;
};

export function messageFor(result: CheckResult | null) {
  if (!result?.ok) return "记录失败，不影响继续学习";
  const status = result.recorded ? "已记录本次作答" : "仅本次判分，未关联知识卡";
  return [status, result.guidance, result.prior ? "可先复习「" + result.prior + "」" : ""].filter(Boolean).join(" · ");
}

// Sandboxed pages cannot reliably authenticate. The parent owns the local
// lesson id and profile. Neither comes from the untrusted message.
export function useLessonAnswers(ref: RefObject<HTMLIFrameElement | null>, url: string,
                                 childId?: string, gradeBand?: string) {
  const [notice, setNotice] = useState("");
  useEffect(() => {
    setNotice("");
    const turn = /^\/files\/outputs\/workspace\/chat\/video_lesson\/([A-Za-z0-9_-]{1,80})\/artifacts\/lesson\.html$/.exec(url)?.[1];
    if (!turn) return;
    let sequence = 0;
    const seen = new Set<string>();
    function receive(event: MessageEvent) {
      if (!ref.current?.contentWindow || event.source !== ref.current.contentWindow) return;
      const data = event.data;
      if (data?.type !== "lk:checkpoint") return;
      const { scene_index, selected, attempt } = data;
      if (![scene_index, selected, attempt].every(Number.isInteger) ||
          scene_index < 0 || scene_index > 99 || selected < 0 || selected > 3 ||
          attempt < 1 || attempt > 2) return;
      const child = childId || getActiveChildId();
      const key = [child, scene_index, attempt].join(":");
      if (seen.has(key)) return;
      seen.add(key);
      const current = ++sequence;
      void apiFetch(apiUrl("/api/homework/video-lessons/" + turn + "/checkpoints"), {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({child_id:child, grade_band:gradeBand, scene_index, selected,
          retry:attempt > 1, hint_used:data.hint_used === true}),
      }).then(r => r.ok ? r.json() : null).catch(() => null).then(result => {
        if (!result?.ok) seen.delete(key);
        if (sequence === current && child === (childId || getActiveChildId())) setNotice(messageFor(result));
      });
    }
    window.addEventListener("message", receive);
    return () => { sequence++; window.removeEventListener("message", receive); };
  }, [ref, url, childId, gradeBand]);
  return notice;
}
