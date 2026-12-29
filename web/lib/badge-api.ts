/** 成长徽章 API（2026-11-18）：按本地学习档案 child_id 计算。 */

import { apiFetch, apiUrl } from "@/lib/api";
import { getActiveChildId } from "@/lib/tutor-profile-api";

export interface TutorBadge {
  id: string;
  name: string;
  family: "habit" | "review" | "method";
  target: number;
  unit: string;
  description: string;
  current: number;
  earned: boolean;
  earned_at: number;
}

export interface BadgePayload {
  ok: boolean;
  badges: TutorBadge[];
  earned_count: number;
  total: number;
  new: string[];
  metrics?: Record<string, number>;
}

export async function fetchBadges(childId?: string): Promise<BadgePayload> {
  const owner = childId || getActiveChildId();
  const response = await apiFetch(apiUrl(`/api/badges?child_id=${encodeURIComponent(owner)}`));
  if (!response.ok) throw new Error(`badges ${response.status}`);
  const res = (await response.json()) as BadgePayload;
  if (res?.ok === false) throw new Error("badges unavailable");
  return {
    ok: true,
    badges: res.badges ?? [],
    earned_count: res.earned_count ?? 0,
    total: res.total ?? 0,
    new: res.new ?? [],
    metrics: res.metrics ?? {},
  };
}
