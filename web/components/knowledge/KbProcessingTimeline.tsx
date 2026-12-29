"use client";

import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  AlertCircle,
  Check,
  ChevronDown,
  FileText,
  Loader2,
  Square,
} from "lucide-react";
import {
  cancelKnowledgeBaseIndexing,
  getKnowledgeBaseProcessingTimeline,
  type KbProcessingStage,
  type KbProcessingStageStatus,
  type KbProcessingTimelineData,
} from "@/features/knowledge/api/files";

const POLL_MS = 2500;

interface KbProcessingTimelineProps {
  kbName: string;
  readOnly?: boolean;
}

function stageIcon(status: KbProcessingStageStatus) {
  switch (status) {
    case "done":
      return <Check size={12} strokeWidth={2.4} />;
    case "running":
      return <Loader2 size={12} className="animate-spin" />;
    case "failed":
      return <AlertCircle size={12} />;
    case "cancelled":
      return <Square size={10} fill="currentColor" />;
    default:
      return <span className="block h-1.5 w-1.5 rounded-full bg-current" />;
  }
}

function stageTone(status: KbProcessingStageStatus): string {
  switch (status) {
    case "done":
      return "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300";
    case "running":
      return "border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900 dark:bg-sky-950/30 dark:text-sky-300";
    case "failed":
      return "border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300";
    case "cancelled":
      return "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300";
    default:
      return "border-[var(--border)] bg-[var(--card)]/40 text-[var(--muted-foreground)]";
  }
}

function fileStatusLabel(status: string, t: (key: string) => string): string {
  const key = `processingFile.${status}`;
  const translated = t(key);
  return translated === key ? t("Unknown") : translated;
}

/**
 * Student-facing processing timeline. It only visualises the durable run and
 * progress snapshot exposed by the backend; it never starts a re-index on its
 * own and hides itself when there is no active or failed work to explain.
 */
export default function KbProcessingTimeline({
  kbName,
  readOnly = false,
}: KbProcessingTimelineProps) {
  const { t } = useTranslation();
  const [reloadKey, setReloadKey] = useState(0);
  const [result, setResult] = useState<{
    key: string;
    data?: KbProcessingTimelineData;
    error?: string;
  }>();
  const [cancelling, setCancelling] = useState(false);
  const [cancelMessage, setCancelMessage] = useState("");

  const requestKey = `${kbName}:${reloadKey}`;
  const current = result?.key === requestKey ? result : undefined;

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const data = await getKnowledgeBaseProcessingTimeline(
          kbName,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        setResult({ key: requestKey, data });
        if (data.active) {
          timer = setTimeout(() => setReloadKey((value) => value + 1), POLL_MS);
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        setResult({
          key: requestKey,
          error: err instanceof Error ? err.message : String(err),
        });
      }
    };
    void load();
    return () => {
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [kbName, reloadKey, requestKey]);

  const data = current?.data;
  const stageLabels = useMemo<Record<KbProcessingStage["id"], string>>(
    () => ({
      save: t("Save materials"),
      parse: t("Parse & split"),
      index: t("Build search index"),
      ready: t("Ready to ask"),
    }),
    [t],
  );

  if (current?.error) return null;
  if (!data || data.state === "idle" || data.state === "unsupported") return null;

  const active = data.active;
  const percent =
    typeof data.progress_percent === "number"
      ? Math.max(0, Math.min(100, data.progress_percent))
      : null;
  const files = data.files || [];
  const stalled = data.warning === "no_recent_progress";

  const handleCancel = async () => {
    if (!data.task_id || cancelling || readOnly) return;
    setCancelling(true);
    setCancelMessage("");
    try {
      await cancelKnowledgeBaseIndexing(kbName, data.task_id);
      setCancelMessage(t("Stopping after the current safe step…"));
      setReloadKey((value) => value + 1);
    } catch (err) {
      setCancelMessage(
        err instanceof Error
          ? err.message
          : t("Could not stop the current task."),
      );
    } finally {
      setCancelling(false);
    }
  };

  return (
    <section
      aria-label={t("Material processing progress")}
      className="shrink-0 border-b border-[var(--border)] bg-[var(--card)]/30 px-4 py-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-0 flex-1">
          <div className="text-[12.5px] font-medium text-[var(--foreground)]">
            {data.state === "failed" || data.state === "interrupted"
              ? t("Processing needs attention")
              : data.state === "cancelled"
                ? t("Processing stopped")
                : data.state === "completed" || data.state === "partial"
                  ? data.partial
                    ? t("Some materials are searchable")
                    : t("All materials are searchable")
                  : t("Processing materials…")}
          </div>
          <div className="truncate text-[11px] text-[var(--muted-foreground)]">
            {data.current_document ||
              (data.message && t(data.message)) ||
              t("Working in the background; you can keep using the app.")}
          </div>
        </div>
        {active && !readOnly && data.can_cancel && data.task_id ? (
          <button
            type="button"
            onClick={() => void handleCancel()}
            disabled={cancelling || Boolean(data.cancel_requested)}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-[var(--border)] px-2.5 py-1 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-50"
          >
            {cancelling ? (
              <Loader2 size={12} className="animate-spin" />
            ) : (
              <Square size={10} fill="currentColor" />
            )}
            {data.cancel_requested ? t("Stopping…") : t("Stop processing")}
          </button>
        ) : null}
      </div>

      {active && percent !== null ? (
        <div className="mt-2 flex items-center gap-2">
          <div
            role="progressbar"
            aria-label={t("Material processing progress")}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            className="h-1.5 flex-1 overflow-hidden rounded-full bg-[var(--border)]/70"
          >
            <div
              className="h-full rounded-full bg-[var(--primary)] transition-all duration-300"
              style={{ width: `${Math.max(percent, 4)}%` }}
            />
          </div>
          <span className="w-9 text-right text-[10.5px] text-[var(--muted-foreground)]">
            {percent}%
          </span>
        </div>
      ) : null}

      <ol className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {data.stages.map((stage, index) => (
          <li
            key={stage.id}
            className={`min-w-0 rounded-lg border px-2.5 py-2 ${stageTone(stage.status)}`}
          >
            <div className="flex items-center gap-1.5 text-[11.5px] font-medium">
              <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-current/25">
                {stageIcon(stage.status)}
              </span>
              <span className="truncate">
                {index + 1}. {stageLabels[stage.id]}
              </span>
            </div>
            <p className="mt-1 line-clamp-2 min-h-[14px] text-[10.5px] opacity-80">
              {t(stage.detail || stage.status)}
            </p>
          </li>
        ))}
      </ol>

      {stalled ? (
        <div className="mt-2 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] leading-relaxed text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
          {t("No progress has been reported for over 20 minutes. It may be processing a large file or waiting on a task. You can inspect the details below or stop and retry.")}
        </div>
      ) : null}

      {data.error || cancelMessage ? (
        <p
          role={data.error ? "alert" : "status"}
          className={`mt-2 whitespace-pre-wrap break-words rounded-md px-2.5 py-1.5 text-[11px] leading-relaxed ${
            data.error
              ? "border border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300"
              : "text-[var(--muted-foreground)]"
          }`}
        >
          {data.error ? t(data.error) : cancelMessage}
        </p>
      ) : null}

      {files.length > 0 ? (
        <details className="group mt-2 text-[11px] text-[var(--muted-foreground)]">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 hover:text-[var(--foreground)]">
            <ChevronDown
              size={12}
              className="transition-transform group-open:rotate-180"
            />
            {t("File details ({{count}})", { count: files.length })}
          </summary>
          <ul className="mt-1.5 space-y-1">
            {files.slice(0, 50).map((file) => (
              <li key={file.name} className="flex min-w-0 items-start gap-1.5">
                <FileText size={11} className="mt-0.5 shrink-0 opacity-70" />
                <span className="min-w-0 flex-1 break-words">
                  {file.name}
                  {file.reason ? ` · ${file.reason}` : ""}
                </span>
                <span className="shrink-0 rounded-full border border-[var(--border)] px-1.5 py-0.5 text-[10px]">
                  {fileStatusLabel(file.status, t)}
                </span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}
