import { apiFetch, apiUrl } from "@/lib/api";

export interface WikiSection {
  heading: string;
  body: string;
  citations: number[];
}

export interface WikiChunk {
  index: number;
  text: string;
}

export interface WikiRelated {
  id: string;
  name: string;
  subject: string;
  grade: string;
}

export interface WikiPage {
  title: string;
  summary: string;
  sections: WikiSection[];
  key_points: string[];
  related_knowledge: WikiRelated[];
  chunks: WikiChunk[];
  generated_at?: string;
  stage?: string;
  version?: number;
  history?: WikiPage[];
  restored_from?: string;
  stale?: boolean;
}

export interface WikiFile {
  name: string;
  size: number;
  status: "ready" | "missing";
  title: string;
  generated_at?: string | null;
  type?: string;
  stale?: boolean;
}

export interface WikiList {
  version: number;
  files: WikiFile[];
  pages: Record<string, WikiPage>;
}

export async function listKbWiki(kbName: string): Promise<WikiList> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/wiki`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(text || `Failed to load summaries (${res.status})`);
  }
  return (await res.json()) as WikiList;
}

export async function generateKbWiki(
  kbName: string,
  file: string,
  options?: { force?: boolean; language?: string; stage?: string },
): Promise<WikiPage> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/wiki/generate`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        file,
        force: options?.force ?? false,
        language: options?.language ?? "zh",
        stage: options?.stage ?? "",
      }),
    },
  );
  if (!res.ok) {
    let message = `Failed to generate summary (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      // 非 JSON 错误体，保留状态码文案
    }
    throw new Error(message);
  }
  const data = (await res.json()) as { page: WikiPage; stale?: boolean };
  return { ...data.page, stale: data.stale === true };
}

export async function restoreKbWiki(
  kbName: string,
  file: string,
  generatedAt: string,
): Promise<WikiPage> {
  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/wiki/restore`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file, generated_at: generatedAt }),
    },
  );
  if (!res.ok) {
    let message = `Failed to restore summary (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      // 非 JSON 错误体，保留状态码文案
    }
    throw new Error(message);
  }
  const data = (await res.json()) as { page: WikiPage; stale?: boolean };
  return { ...data.page, stale: data.stale === true };
}
