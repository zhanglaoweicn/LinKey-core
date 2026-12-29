"use client";
/**
 * "本次参考" strip under a tutor answer.
 *
 * RAG already emits a ``sources`` event, but the student shell only rendered
 * mastery/teaching sources. This turns ordinary retrieved material into a
 * quiet, opt-in line so the knowledge base's value is visible: which file was
 * used, what kind it is, and a link back to its text.
 */

import { getActiveChildId } from "@/lib/tutor-profile-api";
import { useMemo, useState } from "react";
import { BookOpen, ChevronDown, FileText } from "lucide-react";
import type { StreamEvent } from "@/features/chat/model/protocol";

const MATERIAL_LABELS: Record<string, string> = {
  textbook: "教材",
  handout: "讲义",
  paper: "试卷",
  homework: "作业",
  other: "其他",
};

interface RagSource {
  title?: string;
  source?: string;
  kb_name?: string;
  material_type?: string;
  page?: string | number;
  page_label?: string;
  page_index?: string | number;
  document_key?: string;
  source_id?: string;
  source_digest?: string;
  locator?: string;
}

interface RagSourceRow extends RagSource {
  pages: string[];
}

function fileLabel(source: RagSource): string {
  const raw = source.source || source.document_key || source.title || "";
  const name = raw.replace(/\\/g, "/").split("/").pop() || raw;
  return source.title || name;
}

function rawFileRel(source: RagSource): string | null {
  if (source.document_key) return source.document_key.replace(/\\/g, "/");
  const file = source.source || "";
  if (!file) return null;
  // The event carries an absolute path; preview APIs are sandboxed to raw/,
  // so send the path relative to that root (or the basename).
  const clean = file.replace(/\\/g, "/");
  const rawIndex = clean.lastIndexOf("/raw/");
  return rawIndex >= 0 ? clean.slice(rawIndex + 5) : clean.split("/").pop() || "";
}

function sourcePages(source: RagSource): string[] {
  const physical = Number(source.page_index);
  if (source.page_index != null && Number.isInteger(physical) && physical >= 0) return [String(physical + 1)];
  const values = [source.page_label, source.page ?? (/^\d+$/.test(source.locator || "") ? source.locator : undefined)]
    .map((value) => (typeof value === "number" ? String(value) : (value || "").trim()))
    .filter(Boolean);
  return [...new Set(values)];
}

function viewerHref(source: RagSource): string | null {
  const kb = source.kb_name;
  const rel = rawFileRel(source);
  if (!kb || !rel) return null;
  const encoded = rel.split("/").map(encodeURIComponent).join("/");
  const url = `/api/knowledge-bases/${encodeURIComponent(kb)}/file-preview-text/${encoded}`;
  return `/viewer?url=${encodeURIComponent(url)}&title=${encodeURIComponent(fileLabel(source))}`;
}

function originalPageHref(source: RagSource, page: string): string | null {
  const kb = source.kb_name;
  const rel = rawFileRel(source);
  if (!kb || !rel) return null;
  // The in-app viewer can show PDFs natively; only offer this link when the
  // original is a PDF and the source carries a page number.
  if (!rel.toLowerCase().endsWith(".pdf")) return null;
  const encoded = rel.split("/").map(encodeURIComponent).join("/");
  const params = new URLSearchParams();
  if (source.source_digest) {
    params.set("citation_digest", source.source_digest);
    params.set("citation_child", getActiveChildId());
  }
  const url = `/api/knowledge-bases/${encodeURIComponent(kb)}/files/${encoded}${params.size ? "?" + params : ""}${page ? "#page=" + encodeURIComponent(page) : ""}`;
  return `/viewer?url=${encodeURIComponent(url)}&title=${encodeURIComponent(fileLabel(source))}`;
}

export default function RagSourceStrip({ events }: { events: StreamEvent[] }) {
  const [open, setOpen] = useState(false);
  const sources = useMemo(() => {
    const byKey = new Map<string, RagSourceRow>();
    for (const event of events) {
      const meta = event.metadata as { sources?: unknown; citations?: unknown; result?: { citations?: unknown } } | undefined;
      const video = event.type === "result" && event.source === "video_lesson";
      const list = video ? meta?.citations ?? meta?.result?.citations : event.type === "sources" ? meta?.sources : undefined;
      if (!Array.isArray(list)) continue;
      for (const item of list) {
        if (!item || typeof item !== "object") continue;
        const source = item as RagSource & { type?: string };
        if (video ? !source.document_key : source.type !== "rag") continue;
        if (!source.source && !source.title && !source.document_key) continue;
        const key = `${source.kb_name ?? ""}:${source.document_key ?? source.source ?? ""}:${source.source_digest ?? ""}:${source.source_id ?? ""}:${source.title ?? ""}`;
        const existing = byKey.get(key);
        const pages = sourcePages(source);
        if (existing) {
          for (const page of pages) {
            if (!existing.pages.includes(page)) existing.pages.push(page);
          }
          continue;
        }
        byKey.set(key, { ...source, pages });
      }
    }
    return [...byKey.values()];
  }, [events]);

  if (sources.length === 0) return null;

  return (
    <div className="mt-2 text-[11.5px] text-[var(--muted-foreground)]">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="inline-flex items-center gap-1.5 rounded-md px-1 py-0.5 hover:text-[var(--foreground)]"
        aria-expanded={open}
      >
        <BookOpen className="h-3.5 w-3.5" />
        本次参考了 {sources.length} 份资料
        <ChevronDown
          className={`h-3 w-3 transition-transform ${open ? "rotate-180" : ""}`}
        />
      </button>
      {open ? (
        <ul className="mt-1.5 flex flex-col gap-1">
          {sources.map((source, index) => {
            const label = fileLabel(source);
            const href = originalPageHref(source, source.pages[0] ?? "") ?? viewerHref(source);
            const type = source.material_type
              ? MATERIAL_LABELS[source.material_type] || source.material_type
              : "";
            return (
              <li
                key={`${source.kb_name ?? ""}-${source.source ?? ""}-${index}`}
                className="flex items-center gap-1.5"
              >
                <FileText className="h-3.5 w-3.5 shrink-0 opacity-70" />
                {source.source_id && <span>[{source.source_id}]</span>}
                {type ? (
                  <span className="shrink-0 rounded bg-[var(--muted)]/70 px-1 text-[10px]">
                    {type}
                  </span>
                ) : null}
                {href ? (
                  <a
                    href={href}
                    className="min-w-0 truncate text-[var(--primary)] hover:underline"
                  >
                    {label}
                  </a>
                ) : (
                  <span className="min-w-0 truncate">
                    {label}
                  </span>
                )}
                {source.pages.map((page) => {
                  const pageHref = originalPageHref(source, page);
                  return pageHref ? (
                    <a
                      key={page}
                      href={pageHref}
                      className="shrink-0 rounded bg-[var(--muted)]/70 px-1 text-[10px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    >
                      第 {page} 页
                    </a>
                  ) : (
                    <span
                      key={page}
                      className="shrink-0 rounded bg-[var(--muted)]/70 px-1 text-[10px] text-[var(--muted-foreground)]"
                    >
                      第 {page} 页
                    </span>
                  );
                })}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
