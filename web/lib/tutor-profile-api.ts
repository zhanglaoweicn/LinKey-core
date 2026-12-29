/**
 * 本地学习档案 API（2026-11-18）。
 *
 * 不是账号：id 只是本机数据归属键。`getActiveChildId()` 给所有学习类
 * API 兜底用——组件不显式传 childId 时，自动带上当前档案。
 */

import { apiFetch, apiUrl } from "@/lib/api";

export interface TutorProfile {
  student_locked?: boolean;
  consent_requested?: boolean;
  id: string;
  name: string;
  grade_band: string;
  /** 教材版本 key（renjiao/sujiao/beishida/…）；空串表示未指定 */
  family_mode?: "auto" | "direct" | "optional" | "hidden";
    textbook_edition?: string;
  color: string;
  created_at: number;
  /** 该档案独立的教材库名（后端下发；旧数据首次读取时自动补齐） */
  kb_name?: string;
}

export interface ProfilesPayload {
  profiles: TutorProfile[];
  activeId: string;
}

let activeChildId = "default";

export function getActiveChildId(): string {
  return activeChildId || "default";
}

export function setActiveChildId(id: string): void {
  activeChildId = String(id || "default");
}

export async function fetchProfiles(): Promise<ProfilesPayload> {
  const response = await apiFetch(apiUrl("/api/profiles"));
  if (!response.ok) throw new Error(`profiles ${response.status}`);
  const res = (await response.json()) as {
    ok?: boolean;
    profiles?: TutorProfile[];
    active_id?: string;
  };
  if (res?.ok === false) throw new Error("profiles unavailable");
  const profiles = res.profiles ?? [];
  if (!profiles.length) throw new Error("no profiles");
  const activeId = res.active_id || profiles[0]?.id || "default";
  setActiveChildId(activeId);
  return { profiles, activeId };
}

export async function activateProfile(id: string): Promise<TutorProfile | null> {
  try {
    const response = await apiFetch(apiUrl(`/api/profiles/${encodeURIComponent(id)}/activate`), {
      method: "POST",
    });
    if (!response.ok) return null;
    const res = (await response.json()) as { ok?: boolean; profile?: TutorProfile };
    if (!res.ok || !res.profile) return null;
  setActiveChildId(res.profile.id);
  // 切档案时上一份"当前整卷"不属于新档案，清掉以免右侧面板串卷
  try {
    localStorage.removeItem("linkey.active-paper");
  } catch {
    /* 忽略 */
  }
    return res.profile;
  } catch {
    return null;
  }
}

export async function createProfile(
  name: string,
  gradeBand: string,
  textbookEdition = "",
): Promise<TutorProfile | null> {
  try {
    const response = await apiFetch(apiUrl("/api/profiles"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        grade_band: gradeBand,
        textbook_edition: textbookEdition,
      }),
    });
    if (!response.ok) return null;
    const res = (await response.json()) as { ok?: boolean; profile?: TutorProfile };
    return res.ok ? res.profile ?? null : null;
  } catch {
    return null;
  }
}

export async function updateProfile(
  id: string,
  patch: {
    name?: string;
    grade_band?: string;
    family_mode?: "auto" | "direct" | "optional" | "hidden";
    textbook_edition?: string;
    color?: string;
  },
): Promise<TutorProfile | null> {
  try {
    const response = await apiFetch(apiUrl(`/api/profiles/${encodeURIComponent(id)}`), {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    if (!response.ok) return null;
    const res = (await response.json()) as { ok?: boolean; profile?: TutorProfile };
    return res.ok ? res.profile ?? null : null;
  } catch {
    return null;
  }
}

export async function readingConsent(owner:string,action:'lock'|'approve'|'request'|'decline',pin=''){
 const res=await apiFetch(apiUrl('/api/profiles/'+encodeURIComponent(owner)+'/reading-consent'),{
 method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,pin})})
 if(!res.ok)throw Error()
 return await res.json() as {ok:boolean;error?:string}
}
