"use client";

import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  FileText,
  Loader2,
  RefreshCw,
  Search,
} from "lucide-react";
import {
  listKnowledgeBaseChunks,
  type KbChunk,
  type KbChunkList,
} from "@/features/knowledge/api/files";

const PAGE_SIZE = 20;

interface KbChunkBrowserProps {
  kbName: string;
  sourcePath: string;
  revision: number;
  onBack: () => void;
}

function chunkLocationLabel(chunk: KbChunk): string {
  const metadata = chunk.metadata || {};
  if (typeof chunk.page === "number" && chunk.page > 0) {
    return `Page ${chunk.page}`;
  }
  if (typeof chunk.page === "string" && chunk.page.trim()) {
    return chunk.page.trim();
  }
  if (metadata.heading) return String(metadata.heading);
  if (metadata.source_locator) return String(metadata.source_locator);
  return "";
}

/**
 * Read-only view of the chunks retrieval actually uses for one raw file.
 * Students/teachers can verify how a document was split without changing the
 * stored content or triggering a re-index.
 */
export default function KbChunkBrowser({
  kbName,
  sourcePath,
  revision,
  onBack,
}: KbChunkBrowserProps) {
  const { t } = useTranslation();
  const [draftQuery, setDraftQuery] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [reloadKey, setReloadKey] = useState(0);
  const [result, setResult] = useState<{
    key: string;
    data?: KbChunkList;
    error?: string;
  }>();

  const requestKey = `${kbName}\0${sourcePath}\0${query}\0${offset}\0${revision}\0${reloadKey}`;
  const current = result?.key === requestKey ? result : undefined;

  useEffect(() => {
    const controller = new AbortController();
    void listKnowledgeBaseChunks(kbName, sourcePath, {
      query,
      offset,
      limit: PAGE_SIZE,
      signal: controller.signal,
    })
      .then((data) => {
        if (!controller.signal.aborted) {
          setResult({ key: requestKey, data });
        }
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setResult({
            key: requestKey,
            error: err instanceof Error ? err.message : String(err),
          });
        }
      });
    return () => controller.abort();
  }, [kbName, sourcePath, query, offset, reloadKey, requestKey]);

  const data = current?.data;
  const loading = !current;
  const chunks = useMemo(() => data?.chunks ?? [], [data]);
  const total = data?.total ?? 0;
  const rangeStart = total === 0 ? 0 : Math.min(total, (data?.offset ?? offset) + 1);
  const rangeEnd = Math.min(total, (data?.offset ?? offset) + chunks.length);

  const unavailableMessage = useMemo(() => {
    if (!data || data.available) return "";
    switch (data.reason) {
      case "external_provider":
        return t("This knowledge base is managed by an external engine; its chunks cannot be inspected locally.");
      case "no_local_chunks":
        return t("No indexed chunks are available yet. Wait for indexing to finish, then reopen this view.");
      case "unreadable_index":
        return t("The active index could not be read. Try reloading, or rebuild the index if the problem persists.");
      default:
        return data.detail || t("Indexed chunks are not available for this source.");
    }
  }, [data, t]);

  return (
    <div className="flex h-full min-h-0 w-full flex-col bg-[var(--background)]">
      <div className="flex items-center gap-2 border-b border-[var(--border)] bg-[var(--card)]/80 px-3 py-2">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex h-7 shrink-0 items-center gap-1 rounded-md px-2 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        >
          <ArrowLeft size={13} strokeWidth={1.8} />
          {t("Original file")}
        </button>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[12.5px] font-medium text-[var(--foreground)]">
            {t("Indexed chunks")}
          </div>
          <div className="truncate text-[10.5px] text-[var(--muted-foreground)]">
            {sourcePath}
            {data?.index_version ? ` · ${data.index_version}` : ""}
            {data?.available ? ` · ${total}` : ""}
          </div>
        </div>
        <button
          type="button"
          onClick={() => setReloadKey((value) => value + 1)}
          aria-label={t("Refresh")}
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        >
          <RefreshCw size={13} strokeWidth={1.7} />
        </button>
      </div>

      <div className="shrink-0 border-b border-[var(--border)] px-3 py-2">
        <form
          className="flex items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            setOffset(0);
            setQuery(draftQuery.trim());
          }}
        >
          <div className="flex min-w-0 flex-1 items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1">
            <Search size={12} className="shrink-0 text-[var(--muted-foreground)]" />
            <input
              value={draftQuery}
              onChange={(event) => setDraftQuery(event.target.value)}
              placeholder={t("Search within this file's chunks")}
              className="min-w-0 flex-1 bg-transparent text-[12px] outline-none placeholder:text-[var(--muted-foreground)]"
            />
          </div>
          <button
            type="submit"
            className="shrink-0 rounded-md border border-[var(--border)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
          >
            {t("Search")}
          </button>
        </form>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-[12px] text-[var(--muted-foreground)]">
            <Loader2 size={14} className="animate-spin" />
            {t("Loading chunks…")}
          </div>
        ) : current?.error ? (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[12px] text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300">
            {current.error}
          </div>
        ) : unavailableMessage ? (
          <div className="rounded-lg border border-[var(--border)] bg-[var(--card)]/50 px-4 py-6 text-center text-[12px] leading-relaxed text-[var(--muted-foreground)]">
            {unavailableMessage}
          </div>
        ) : chunks.length === 0 ? (
          <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-[var(--border)] px-4 py-10 text-center text-[12px] text-[var(--muted-foreground)]">
            <FileText size={18} strokeWidth={1.5} />
            {query
              ? t("No chunks match this search.")
              : t("No indexed chunks were found for this file.")}
          </div>
        ) : (
          <div className="space-y-2">
            {chunks.map((chunk) => {
              const location = chunkLocationLabel(chunk);
              return (
                <article
                  key={chunk.id}
                  className="rounded-lg border border-[var(--border)] bg-[var(--card)]/50 px-3 py-2.5"
                >
                  <div className="mb-1.5 flex flex-wrap items-center gap-1.5 text-[10.5px] text-[var(--muted-foreground)]">
                    <span className="rounded-full bg-[var(--muted)] px-2 py-0.5 font-medium text-[var(--foreground)]">
                      {t("Chunk {{number}}", { number: chunk.sequence })}
                    </span>
                    {location ? (
                      <span className="rounded-full border border-[var(--border)] px-2 py-0.5">
                        {location}
                      </span>
                    ) : null}
                    <span className="ml-auto">
                      {t("{{count}} chars", { count: chunk.char_count })}
                    </span>
                  </div>
                  <div className="whitespace-pre-wrap break-words text-[12.5px] leading-relaxed text-[var(--foreground)]">
                    {chunk.content}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>

      {data?.available && total > PAGE_SIZE ? (
        <div className="flex shrink-0 items-center justify-between gap-2 border-t border-[var(--border)] px-3 py-2 text-[11.5px] text-[var(--muted-foreground)]">
          <button
            type="button"
            disabled={offset <= 0}
            onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2 py-1 transition-colors hover:bg-[var(--muted)] disabled:opacity-40"
          >
            <ChevronLeft size={12} />
            {t("Previous")}
          </button>
          <span>
            {rangeStart}–{rangeEnd} / {total}
          </span>
          <button
            type="button"
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset((value) => value + PAGE_SIZE)}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2 py-1 transition-colors hover:bg-[var(--muted)] disabled:opacity-40"
          >
            {t("Next")}
            <ChevronRight size={12} />
          </button>
        </div>
      ) : null}
    </div>
  );
}
