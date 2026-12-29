"use client";
/**
 * 通用语音录入按钮：任何学生输入框旁都可复用。
 * 录音时在屏幕底部弹出统一波形条（取消/结束并转写），转写文本通过 onTranscript 回传。
 */

import { useCallback, useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { Loader2, Mic, Square } from "lucide-react";

import VoiceRecordOverlay from "@/components/chat/home/VoiceRecordOverlay";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import { useSttReadiness } from "@/lib/stt-readiness";

export default function TutorVoiceButton({
  onTranscript,
  onError,
  label = "语音",
  disabled = false,
  className = "",
  compact = false,
}: {
  onTranscript: (text: string) => void;
  onError?: (message: string) => void;
  label?: string;
  disabled?: boolean;
  className?: string;
  compact?: boolean;
}) {
  const sttReady = useSttReadiness();
  const callbackRef = useRef(onTranscript);
  callbackRef.current = onTranscript;
  const errorRef = useRef(onError);
  errorRef.current = onError;

  const handleTranscript = useCallback((text: string) => {
    callbackRef.current(text);
  }, []);
  const recorder = useVoiceRecorder(handleTranscript);

  useEffect(() => {
    if (recorder.error && errorRef.current) errorRef.current(recorder.error);
  }, [recorder.error]);

  const blocked = disabled || sttReady === false;
  const recording = recorder.state === "recording";

  const toggle = () => {
    if (blocked || recorder.state === "transcribing") return;
    recorder.toggle();
  };

  return (
    <>
      <button
        type="button"
        onClick={toggle}
        disabled={blocked || recorder.state === "transcribing"}
        title={
          sttReady === false
            ? "未配置语音识别（STT），请先在设置里配置"
            : recording
              ? "结束录音并转写"
              : "语音录入，自动转成文字"
        }
        aria-label={recording ? "结束录音" : label}
        className={`lt-btn lt-btn-soft lt-btn-sm ${className}`.trim()}
      >
        {recorder.state === "transcribing" ? (
          <Loader2 size={13} className="animate-spin" />
        ) : recording ? (
          <Square size={12} />
        ) : (
          <Mic size={13} />
        )}
        {compact ? null : <span>{recorder.state === "transcribing" ? "转写中…" : recording ? "结束录音" : label}</span>}
      </button>
      {recording && typeof document !== "undefined"
        ? createPortal(
            <div className="fixed inset-x-0 bottom-6 z-[120] flex justify-center px-4">
              <div className="relative h-[76px] w-[min(92vw,520px)] overflow-hidden rounded-[26px] shadow-[0_18px_50px_rgba(10,25,70,0.35)]">
                <VoiceRecordOverlay
                  levelsRef={recorder.levelsRef}
                  onCancel={recorder.cancel}
                  onSend={recorder.stop}
                />
              </div>
            </div>,
            document.body,
          )
        : null}
    </>
  );
}
