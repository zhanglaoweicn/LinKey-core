"use client";
/**
 * 面向学生的输入辅助条：语音录入 + 拍照识别 + 导入文件提取文字。
 *
 * 任何需要学生输入内容的字段（题干、答案、目标、批注、笔记等）都可以在旁边放一份，
 * 识别/转写/导入得到的文字交给 onText，由宿主决定追加还是替换。
 */

import { useCallback, useRef, useState } from "react";
import { Camera, FileUp, Loader2 } from "lucide-react";

import TutorVoiceButton from "@/components/tutor/TutorVoiceButton";
import WritingCameraDialog from "@/components/camera/WritingCameraDialog";
import { extractTextFromFile } from "@/lib/tutor-study-api";

export default function TutorInputAssist({
  onText,
  onError,
  recognize,
  disabled = false,
  showVoice = true,
  showPhoto = true,
  showImport = true,
  photoTitle = "拍照输入",
  photoHint = "拍下纸面文字，识别后填入输入框；识别结果可继续编辑。",
  importAccept = ".txt,.md,.docx,.pdf,.pptx,.xlsx,.epub,text/plain,text/markdown,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  className = "",
  compact = false,
}: {
  onText: (text: string) => void;
  onError?: (message: string) => void;
  /** Custom image→text recognizer for question/answer photos. */
  recognize?: (imageDataUrl: string) => Promise<string>;
  disabled?: boolean;
  showVoice?: boolean;
  showPhoto?: boolean;
  showImport?: boolean;
  photoTitle?: string;
  photoHint?: string;
  importAccept?: string;
  className?: string;
  compact?: boolean;
}) {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState("");

  const report = useCallback(
    (message: string) => {
      setError(message);
      onError?.(message);
    },
    [onError],
  );

  const handleImport = useCallback(
    async (files: FileList | null) => {
      const file = files?.[0];
      if (!file || importing) return;
      setImporting(true);
      setError("");
      try {
        const res = await extractTextFromFile(file);
        const text = String(res.text || "").trim();
        if (!text) {
          report("文件里没有可提取的文字");
          return;
        }
        onText(text);
      } catch (err) {
        report(err instanceof Error ? err.message : "导入失败");
      } finally {
        setImporting(false);
        if (fileRef.current) fileRef.current.value = "";
      }
    },
    [importing, onText, report],
  );

  return (
    <div className={`flex flex-wrap items-center gap-1.5 ${className}`.trim()}>
      {showVoice ? (
        <TutorVoiceButton
          onTranscript={(text) => {
            setError("");
            onText(text);
          }}
          onError={report}
          disabled={disabled}
          compact={compact}
        />
      ) : null}
      {showPhoto ? (
        <button
          type="button"
          className="lt-btn lt-btn-soft lt-btn-sm"
          onClick={() => setCameraOpen(true)}
          disabled={disabled}
          title={photoTitle}
          aria-label={photoTitle}
        >
          <Camera size={13} />
          {compact ? null : <span>{photoTitle}</span>}
        </button>
      ) : null}
      {showImport ? (
        <>
          <button
            type="button"
            className="lt-btn lt-btn-soft lt-btn-sm"
            onClick={() => fileRef.current?.click()}
            disabled={disabled || importing}
            title="导入文档"
            aria-label="导入文件提取文字"
          >
            {importing ? <Loader2 size={13} className="animate-spin" /> : <FileUp size={13} />}
            {compact ? null : <span>{importing ? "读取中…" : "导入"}</span>}
          </button>
          <input
            ref={fileRef}
            type="file"
            accept={importAccept}
            className="hidden"
            onChange={(event) => void handleImport(event.target.files)}
          />
        </>
      ) : null}
      {error ? (
        <span role="alert" className="text-[10.5px] leading-relaxed text-[var(--lt-coral)]">
          {error}
        </span>
      ) : null}
      <WritingCameraDialog
        open={cameraOpen}
        onClose={() => setCameraOpen(false)}
        onRecognized={(text) => {
          setError("");
          onText(text);
        }}
        title={photoTitle}
        hint={photoHint}
        recognizeImage={recognize}
      />
    </div>
  );
}
