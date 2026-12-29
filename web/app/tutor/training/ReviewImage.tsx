import { useEffect, useState } from "react";
import Link from "next/link";
import { getSession } from "@/lib/session-api";
import { readLessonImage } from "@/lib/lesson-attachment";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { mistakeSnapshotUrl, type MistakeEntry } from "@/lib/homework-api";
import { visibleQuestionText } from "@/lib/visible-user-content";

export function ReviewImage({ item }: { item: MistakeEntry }) {
  const [src, setSrc] = useState("");
  const [, sid, mid] = /^chat:([a-zA-Z0-9_-]+):([^:]*)$/.exec(item.source_page_id || "") || [];
  useEffect(() => {
    const controller = new AbortController();
    const owner = getActiveChildId();
    const workspace = activeWorkspaceId();
    if (item.snapshot_path) {
      setSrc(mistakeSnapshotUrl(item.id, owner));
      return;
    }
    if (!sid) return;
    const { signal } = controller;
    void getSession(sid, signal).then(async session => {
      if ((session.session_id || session.id) !== sid || signal.aborted) return;
      const messages = session.messages;
      const index = messages.findIndex(m => m.role === "assistant" && String(m.id) === mid);
      const matches = messages.filter(m => m.role === "user" &&
        visibleQuestionText(m.content).trim() === item.question_text.trim());
      const user = index > 0 ? messages.slice(0, index).reverse().find(m => m.role === "user")
        : matches.length === 1 ? matches[0] : undefined;
      const image = user?.attachments?.find(a => a.url && (a.type === "image" || a.mime_type?.startsWith("image/")));
      if (!image?.url || signal.aborted) return;
      const data = await readLessonImage(image.url, sid, workspace, signal);
      if (!signal.aborted && owner === getActiveChildId() && workspace === activeWorkspaceId())
        setSrc(`data:${data.mime_type};base64,${data.base64}`);
    }).catch(() => { /* Original chat stays accessible if the attachment expired. */ });
    return () => controller.abort();
  }, [item.id, item.question_text, item.snapshot_path, sid, mid]);
  return <>
    {src && <img src={src} alt="原题图" className="mt-3 max-w-full rounded-lg" onError={() => setSrc("")} />}
    {sid && <Link className="lt-btn lt-btn-soft lt-btn-sm mt-2" href={`/tutor/chat/${encodeURIComponent(sid)}`}>查看原对话</Link>}
  </>;
}
