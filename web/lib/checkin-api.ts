/**
 * 学习打卡 API（2026-11-16，2026-11-18 增加“今日一句”）。
 * GET  /api/checkin/status  今日状态 + 连续天数 + 本月打卡日 + 今日一句
 * POST /api/checkin         每日一次幂等打卡，返回名言警句
 * POST /api/checkin/note    给今天的打卡补/改一句感想（最多 80 字）
 */

import { apiUrl } from "@/lib/api";
import { getActiveChildId } from "@/lib/tutor-profile-api";

export interface CheckinStatus {
  ok: boolean;
  today: string;
  checked_today: boolean;
  today_quote: string;
  today_note: string;
  streak: number;
  total: number;
  month_days: string[];
  recent_days: string[];
}

export async function fetchCheckinStatus(childId?: string): Promise<CheckinStatus> {
  const id = childId || getActiveChildId();
  const res = await fetch(apiUrl(`/api/checkin/status?child_id=${encodeURIComponent(id)}`));
  if (!res.ok) throw new Error(`checkin status ${res.status}`);
  const data = (await res.json()) as CheckinStatus & { error?: string };
  if (data?.ok === false) throw new Error(data.error || "checkin status failed");
  return data;
}

export async function doCheckin(
  childId?: string,
  note?: string,
): Promise<CheckinStatus & { already: boolean; quote: string }> {
  const body: Record<string, string> = { child_id: childId || getActiveChildId() };
  if (typeof note === "string") body.note = note;
  const res = await fetch(apiUrl("/api/checkin"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`checkin ${res.status}`);
  const data = await res.json();
  if (data?.ok === false) throw new Error(data?.error || "checkin failed");
  return data;
}

export async function saveCheckinNote(
  note: string,
  childId?: string,
): Promise<CheckinStatus> {
  const res = await fetch(apiUrl("/api/checkin/note"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ child_id: childId || getActiveChildId(), note }),
  });
  if (!res.ok) throw new Error(`checkin note ${res.status}`);
  const data = (await res.json()) as CheckinStatus & { ok?: boolean; error?: string };
  if (data?.ok === false) throw new Error(data.error || "checkin note failed");
  return data;
}
