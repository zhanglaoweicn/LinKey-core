/**
 * 解法人工确认队列（2026-11-25）。
 *
 * 自动交叉验证无法确认时，孩子从验证卡提交；家长中心读取 pending 并定夺。
 * 本地存储，不把题目/解法发到外部服务。
 */

import { apiFetch, apiUrl } from "@/shared/api/client";
import { getActiveChildId } from "@/lib/tutor-profile-api";

export type VerificationVerdict = "correct" | "incorrect" | "unsure";

export interface VerificationRequestItem {
  id: string;
  child_id: string;
  question_text: string;
  solution_text: string;
  reference_answer: string;
  confidence: string;
  reason: string;
  models: string[];
  status: "pending" | VerificationVerdict;
  created_at: number;
  resolved_at: number;
  parent_comment: string;
}

export async function submitVerificationRequest(payload: {
  question_text: string;
  solution_text: string;
  reference_answer?: string;
  confidence?: string;
  reason?: string;
  models?: string[];
  child_id?: string;
}): Promise<{ ok: boolean; request?: VerificationRequestItem; message?: string }> {
  const res = (await (await apiFetch(apiUrl("/api/homework/verification-requests"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...payload,
      child_id: payload.child_id || getActiveChildId(),
    }),
  })).json()) as {
    ok?: boolean;
    request?: VerificationRequestItem;
    message?: string;
  };
  return { ok: !!res.ok, request: res.request, message: res.message };
}

export async function fetchVerificationRequest(
  requestId: string,
  childId?: string,
): Promise<{ ok: boolean; request?: VerificationRequestItem; message?: string }> {
  const owner = childId || getActiveChildId();
  const res = (await (await apiFetch(
    apiUrl(
      `/api/homework/verification-requests/${encodeURIComponent(requestId)}?child_id=${encodeURIComponent(owner)}`,
    ),
  )).json()) as {
    ok?: boolean;
    request?: VerificationRequestItem;
    message?: string;
  };
  return { ok: !!res.ok, request: res.request, message: res.message };
}

export async function fetchVerificationRequests(
  childId: string,
  status: "pending" | "all" = "pending",
): Promise<{
  ok: boolean;
  childId: string;
  pending: number;
  items: VerificationRequestItem[];
  message?: string;
}> {
  const res = (await (await apiFetch(
    apiUrl(
      `/api/parent/verification-requests?child_id=${encodeURIComponent(childId)}&status=${status}`,
    ),
  )).json()) as {
    ok?: boolean;
    child_id?: string;
    pending?: number;
    items?: VerificationRequestItem[];
    message?: string;
  };
  return {
    ok: !!res.ok,
    childId: res.child_id ?? childId,
    pending: res.pending ?? 0,
    items: res.items ?? [],
    message: res.message,
  };
}

export async function resolveVerificationRequest(
  requestId: string,
  verdict: VerificationVerdict,
  comment = "",
  childId?: string,
): Promise<{ ok: boolean; request?: VerificationRequestItem; message?: string }> {
  const res = (await (await apiFetch(
    apiUrl(`/api/parent/verification-requests/${encodeURIComponent(requestId)}/verdict`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        verdict,
        comment,
        child_id: childId || getActiveChildId(),
      }),
    },
  )).json()) as {
    ok?: boolean;
    request?: VerificationRequestItem;
    message?: string;
  };
  return { ok: !!res.ok, request: res.request, message: res.message };
}
