"use client";

import { knowledgeBaseRef } from "@/lib/knowledge-helpers";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  getKnowledgeBaseIngestStatus,
  knowledgeBaseFilePath,
  knowledgeBaseFilePreviewTextPath,
  type KbIngestStatus,
  type KnowledgeBaseFile,
} from "@/features/knowledge/api/files";
import type { KnowledgeBase } from "@/lib/knowledge-helpers";
import type { TaskState } from "@/hooks/useKnowledgeProgress";
import type { FilePreviewSource } from "@/components/chat/preview/previewerFor";
import { useCollapsiblePanel } from "@/hooks/useCollapsiblePanel";
import KbChunkBrowser from "./KbChunkBrowser";
import KbDocumentList from "./KbDocumentList";
import KbFilePreview from "./KbFilePreview";
import KbVisualCoverage from "./KbVisualCoverage";

interface KbFilesTabProps {
  kb: KnowledgeBase;
  task?: TaskState;
}

/**
 * Master-detail view for the "Files" tab: list of raw documents on the
 * left, inline preview pane on the right. Both the parent KB list (in
 * `/knowledge-bases`) and this file list can be collapsed to icon-only strips
 * to reclaim horizontal space for the actual preview content.
 */
export default function KbFilesTab({ kb, task }: KbFilesTabProps) {
  const kbRef = knowledgeBaseRef(kb);
  const { t } = useTranslation();
  const [selectedFile, setSelectedFile] = useState<KnowledgeBaseFile | null>(
    null,
  );
  const [rightView, setRightView] = useState<"file" | "chunks">("file");
  const fileListPanel = useCollapsiblePanel("knowledge-file-list");

  // Bump refreshKey when the active create/upload task settles so newly
  // indexed files appear automatically.
  const taskExecuting = task?.executing === true;
  const [refreshKey, setRefreshKey] = useState(0);
  useEffect(() => {
    if (!taskExecuting) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setRefreshKey((n) => n + 1);
    }
  }, [taskExecuting]);

  // 逐文件向量化状态：哪些资料真的进了索引，哪些被跳过。
  const [ingestStatus, setIngestStatus] = useState<KbIngestStatus | null>(null);
  useEffect(() => {
    let cancelled = false;
    void getKnowledgeBaseIngestStatus(kbRef)
      .then((status) => {
        if (!cancelled) setIngestStatus(status);
      })
      .catch(() => {
        if (!cancelled) setIngestStatus(null);
      });
    return () => {
      cancelled = true;
    };
  }, [kbRef, refreshKey]);

  const previewSource = useMemo<FilePreviewSource | null>(() => {
    if (!selectedFile) return null;
    return {
      filename: selectedFile.name,
      mimeType: selectedFile.mime_type ?? undefined,
      url: knowledgeBaseFilePath(kbRef, selectedFile.name),
      extractedTextUrl: knowledgeBaseFilePreviewTextPath(
        kbRef,
        selectedFile.name,
      ),
      size: selectedFile.size,
      id: `${kbRef}/${selectedFile.name}`,
    };
  }, [kbRef, selectedFile]);

  return (
    <div className="flex h-full min-h-0">
      <KbDocumentList
        kbName={kbRef}
        refreshKey={refreshKey}
        selectedFile={selectedFile?.name ?? null}
        onSelect={(file) => {
          if (!file) setRightView("file");
          setSelectedFile(file);
        }}
        collapsed={fileListPanel.collapsed}
        onToggleCollapsed={fileListPanel.toggle}
        ingestStatus={ingestStatus}
      />
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {selectedFile && rightView === "chunks" ? (
          <KbChunkBrowser
            key={`chunks:${kbRef}/${selectedFile.name}`}
            kbName={kbRef}
            sourcePath={selectedFile.name}
            revision={refreshKey}
            onBack={() => setRightView("file")}
          />
        ) : (
          <>
            {selectedFile && (
              <KbVisualCoverage
                key={`${kbRef}/${selectedFile.name}`}
                kbName={kbRef}
                sourcePath={selectedFile.name}
                revision={refreshKey}
              />
            )}
            <KbFilePreview
              source={previewSource}
              fileListCollapsed={fileListPanel.collapsed}
              onToggleFileList={fileListPanel.toggle}
              metaSuffix={
                selectedFile ? (
                  <button
                    type="button"
                    onClick={() => setRightView("chunks")}
                    className="rounded-md border border-[var(--border)] px-2 py-1 text-[11px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                  >
                    {t("View indexed chunks")}
                  </button>
                ) : undefined
              }
            />
          </>
        )}
      </div>
    </div>
  );
}
