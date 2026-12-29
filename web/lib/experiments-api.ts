/**
 * 「做实验」栏目 API。
 *
 * 实验页面全部是离线 HTML；这里只读取目录/元数据。页面本身由后端以
 * `sandbox="allow-scripts allow-forms"` 的 iframe 提供，不经过运行时 LLM。
 */

import { apiFetch } from "@/shared/api/client";

export interface ExperimentMeta {
  id: string;
  kind: string;
  title: string;
  subject: string;
  grade: string;
  description: string;
  model: string;
  controls: string[];
  card_ids: string[];
  objectives: string[];
  misconceptions: string[];
  textbook_refs: string[];
  readouts: string[];
  keywords: string[];
  license: string;
  source_url: string;
  attribution: string;
  html_url: string;
  /** 用户在本机新增的实验（仅这些可删除）。 */
  custom?: boolean;
}

export interface CreateExperimentPayload {
  title: string;
  subject: string;
  grade?: string;
  description?: string;
  objectives?: string[];
  controls?: string[];
  readouts?: string[];
  misconceptions?: string[];
  textbook_refs?: string[];
  keywords?: string[];
  html: string;
}

export interface ExperimentListResponse {
  ok: boolean;
  total: number;
  figures: ExperimentMeta[];
}

export interface ExperimentResponse {
  ok: boolean;
  found: boolean;
  experiment: ExperimentMeta | null;
}

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as {
        errors?: string[];
        message?: string;
        detail?: unknown;
      };
      if (Array.isArray(body.errors) && body.errors.length) {
        message = body.errors.join("；");
      } else if (typeof body.message === "string" && body.message) {
        message = body.message;
      } else if (typeof body.detail === "string" && body.detail) {
        message = body.detail;
      }
    } catch {
      /* keep HTTP status message */
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export async function fetchExperiments(params: {
  subject?: string;
  grade?: string;
  q?: string;
} = {}): Promise<ExperimentListResponse> {
  const search = new URLSearchParams();
  if (params.subject) search.set("subject", params.subject);
  if (params.grade) search.set("grade", params.grade);
  if (params.q) search.set("q", params.q);
  const suffix = search.toString();
  const response = await apiFetch(`/api/experiments${suffix ? `?${suffix}` : ""}`, {
    cache: "no-store",
  });
  return readJson<ExperimentListResponse>(response);
}

export async function fetchExperiment(id: string): Promise<ExperimentResponse> {
  const response = await apiFetch(`/api/experiments/${encodeURIComponent(id)}`, {
    cache: "no-store",
  });
  return readJson<ExperimentResponse>(response);
}

/** 保存一个本地新增实验（离线 HTML + 元数据）。 */
export async function createExperiment(
  payload: CreateExperimentPayload,
): Promise<{ ok: boolean; experiment: ExperimentMeta }> {
  const response = await apiFetch("/api/experiments/custom", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return readJson<{ ok: boolean; experiment: ExperimentMeta }>(response);
}

/** 删除一个本地新增实验（内置实验不可删除）。 */
export async function deleteExperiment(id: string): Promise<{ ok: boolean }> {
  const response = await apiFetch(`/api/experiments/custom/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  return readJson<{ ok: boolean }>(response);
}


/**
 * 在实验目录里按学科 + 关键词做轻量匹配（错题本等入口用）。
 * 只返回同学科命中，避免跨科推荐误导；没有命中返回 null。
 */
export function matchExperimentForText(
  experiments: ExperimentMeta[],
  input: { subject?: string; text?: string; cardIds?: string[] },
): ExperimentMeta | null {
  const subject = String(input.subject || "").trim().toLowerCase();
  const text = String(input.text || "").toLowerCase();
  const cardIds = new Set((input.cardIds ?? []).map((id) => String(id)));
  if (!text.trim() && cardIds.size === 0) return null;
  let best: { score: number; experiment: ExperimentMeta } | null = null;
  for (const experiment of experiments) {
    if (subject && experiment.subject && experiment.subject.toLowerCase() !== subject) {
      continue;
    }
    let score = 0;
    if (cardIds.size && (experiment.card_ids ?? []).some((id) => cardIds.has(id))) {
      score += 10;
    }
    for (const keyword of experiment.keywords ?? []) {
      const word = String(keyword || "").trim().toLowerCase();
      if (word && text.includes(word)) score += 2;
    }
    const title = experiment.title.trim().toLowerCase();
    if (title && text.includes(title)) score += 3;
    if (score > 0 && (!best || score > best.score)) {
      best = { score, experiment };
    }
  }
  return best ? best.experiment : null;
}
