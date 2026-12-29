"use client";
/**
 * AnswerCameraDialog —— 答案框的「拍照转文字」。
 *
 * 背景（2026-12-01）：学生普遍不会打字，理科的分式/根号/几何标记用键盘和
 * 语音都表达不准。让孩子在草稿纸上写完拍一张，视觉模型逐字转写成文本填回
 * 答案框，再走原有批改链路；识别结果可编辑，转写错了用户自己改。
 *
 * 只做取景/快门/上传，转写交给 /api/homework/transcribe-answer；
 * 不读题、不建会话、不判分。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, FileUp, Loader2, RefreshCw, RotateCw, Scan, VideoOff, X } from "lucide-react";
import { CameraDevicePicker } from "@/components/camera/CameraDevicePicker";
import { transcribeAnswer } from "@/lib/homework-api";
import {
  CAMERA_DEVICE_KEY,
  CameraOpenError,
  openCameraStream,
  normalizeImageFile,
} from "@/lib/camera";

type CameraState = "starting" | "ready" | "denied" | "unavailable" | "busy" | "unknown";

export default function AnswerCameraDialog({
  open,
  onClose,
  onRecognized,
  questionText = "",
}: {
  open: boolean;
  onClose: () => void;
  /** 转写成功：把文本填回答案框（调用方决定长度上限） */
  onRecognized: (text: string) => void;
  /** 当前题目；转写只作对照，帮助模型分清题目与学生的作答 */
  questionText?: string;
}) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const openRef = useRef(false);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState("");
  const [rotation, setRotation] = useState(0);
  const [state, setState] = useState<CameraState>("starting");
  const [errorText, setErrorText] = useState("");
  const [shot, setShot] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [readError, setReadError] = useState("");

  const stopStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }, []);

  // 卸载时也要把"还在授权中的启动"判为过期，避免异步拿到流后继续占用摄像头
  useEffect(() => {
    return () => {
      openRef.current = false;
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    };
  }, []);

  const startStream = useCallback(
    async (id: string) => {
      setState("starting");
      setErrorText("");
      stopStream();
      try {
        const opened = await openCameraStream(id || undefined);
        // 等待授权期间用户可能已关窗：拿到流立刻释放，别留下亮着的摄像头
        if (!openRef.current) {
          opened.stream.getTracks().forEach((track) => track.stop());
          return;
        }
        streamRef.current = opened.stream;
        setDevices(opened.devices);
        if (opened.deviceId && opened.deviceId !== id) setDeviceId(opened.deviceId);
        if (videoRef.current) {
          videoRef.current.srcObject = opened.stream;
          await videoRef.current.play().catch(() => undefined);
        }
        setState("ready");
      } catch (error) {
        const code = error instanceof CameraOpenError ? error.code : "unknown";
        setState(code);
        setErrorText(
          error instanceof CameraOpenError
            ? error.message
            : "相机启动失败，可以直接上传照片。",
        );
      }
    },
    [stopStream],
  );

  // 打开即取景；关闭/卸载必须释放摄像头（灯灭）
  useEffect(() => {
    openRef.current = open;
    if (!open) {
      stopStream();
      return;
    }
    setShot("");
    setReadError("");
    setRotation(0);
    setBusy(false);
    const preferred =
      typeof window === "undefined" ? "" : window.localStorage.getItem(CAMERA_DEVICE_KEY) || "";
    setDeviceId(preferred);
    void startStream(preferred);
    return stopStream;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // 重拍后 video 重新挂载：把仍然存活的流接回去
  useEffect(() => {
    if (!open || shot) return;
    const video = videoRef.current;
    const stream = streamRef.current;
    if (video && stream && video.srcObject !== stream) {
      video.srcObject = stream;
      void video.play().catch(() => undefined);
    }
  }, [open, shot, state]);

  const switchDevice = useCallback(
    (id: string) => {
      setDeviceId(id);
      try {
        window.localStorage.setItem(CAMERA_DEVICE_KEY, id);
      } catch {
        /* ignore */
      }
      setShot("");
      void startStream(id);
    },
    [startStream],
  );

  const grabFrame = useCallback((): string | null => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return null;
    const rot = ((rotation % 360) + 360) % 360;
    const w = video.videoWidth;
    const h = video.videoHeight;
    const swap = rot === 90 || rot === 270;
    const canvas = document.createElement("canvas");
    canvas.width = swap ? h : w;
    canvas.height = swap ? w : h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((rot * Math.PI) / 180);
    ctx.drawImage(video, -w / 2, -h / 2);
    return canvas.toDataURL("image/jpeg", 0.92);
  }, [rotation]);

  const capture = useCallback(() => {
    const frame = grabFrame();
    if (!frame) return;
    setReadError("");
    setShot(frame);
    stopStream();
  }, [grabFrame, stopStream]);

  const retake = useCallback(() => {
    setShot("");
    setReadError("");
    void startStream(deviceId);
  }, [deviceId, startStream]);

  const pickFile = useCallback(async (file: File | undefined) => {
    if (!file) return;
    setReadError("");
    try {
      const dataUrl = await normalizeImageFile(file);
      stopStream();
      setShot(dataUrl);
    } catch {
      setReadError("这张图片打不开，换一张 JPG/PNG 照片试试。");
    }
  }, [stopStream]);

  const recognize = useCallback(async () => {
    if (!shot || busy) return;
    setBusy(true);
    setReadError("");
    try {
      const res = await transcribeAnswer({
        imageDataUrl: shot,
        questionText,
      });
      if (!res.ok || !res.answerText) {
        setReadError(res.error || "没认出来，重拍一张或者直接手动输入。");
        return;
      }
      onRecognized(res.answerText);
      onClose();
    } catch {
      setReadError("连接本地识别服务失败，请重试；也可以直接手动输入。");
    } finally {
      setBusy(false);
    }
  }, [busy, onClose, onRecognized, questionText, shot]);

  if (!open) return null;

  const close = () => {
    if (busy) return;
    onClose();
  };

  return (
    <div
      className="lt-app lt-dialog-backdrop fixed inset-0 z-[90] flex items-center justify-center p-4"
      onClick={close}
    >
      <div
        className="lt-card flex max-h-[92vh] w-full max-w-[720px] flex-col overflow-hidden p-0"
        role="dialog"
        aria-modal="true"
        aria-label="拍照写答案"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start gap-3 border-b border-[var(--lt-line)] px-4 py-3">
          <Camera size={16} className="mt-0.5 flex-none text-[var(--lt-coral)]" />
          <div className="min-w-0 flex-1">
            <div className="text-[13.5px] font-semibold">拍照写答案</div>
            <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--lt-muted)]">
              在草稿纸上写好解答，拍清楚；系统会逐字转成文字填进答案框，你可以再改。
            </p>
          </div>
          <button
            type="button"
            onClick={close}
            disabled={busy}
            aria-label="关闭"
            className="grid h-8 w-8 flex-none place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)] disabled:opacity-40"
          >
            <X size={16} />
          </button>
        </div>

        <div className="relative aspect-[4/3] max-h-[56vh] min-h-0 w-full overflow-hidden bg-black">
          {shot ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={shot} alt="草稿纸照片预览" className="absolute inset-0 h-full w-full object-contain" />
          ) : (
            <video ref={videoRef} autoPlay playsInline muted className="absolute inset-0 h-full w-full object-contain" />
          )}

          {!shot && state === "ready" ? (
            <div aria-hidden className="pointer-events-none absolute inset-6">
              <span className="absolute left-0 top-0 h-5 w-5 rounded-tl border-l-2 border-t-2 border-white/70" />
              <span className="absolute right-0 top-0 h-5 w-5 rounded-tr border-r-2 border-t-2 border-white/70" />
              <span className="absolute bottom-0 left-0 h-5 w-5 rounded-bl border-b-2 border-l-2 border-white/70" />
              <span className="absolute bottom-0 right-0 h-5 w-5 rounded-br border-b-2 border-r-2 border-white/70" />
            </div>
          ) : null}

          {!shot && state !== "ready" ? (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-6 text-center text-[13px] text-white/85">
              {state === "starting" ? (
                <>
                  <Camera size={22} className="animate-pulse" />
                  正在启动相机…
                </>
              ) : (
                <>
                  <VideoOff size={22} />
                  <p className="max-w-[420px] leading-relaxed">{errorText || "相机不可用"}</p>
                  <div className="mt-1 flex gap-2">
                    <button
                      type="button"
                      onClick={() => void startStream(deviceId)}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/40 bg-white/10 px-3 text-[12px] font-medium text-white transition-colors hover:bg-white/20"
                    >
                      <RefreshCw size={13} />
                      重新尝试
                    </button>
                    <button
                      type="button"
                      onClick={() => fileRef.current?.click()}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/40 bg-white/10 px-3 text-[12px] font-medium text-white transition-colors hover:bg-white/20"
                    >
                      <FileUp size={13} />
                      上传照片
                    </button>
                  </div>
                </>
              )}
            </div>
          ) : null}

          {busy ? (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/55 text-[13px] text-white">
              <Loader2 size={20} className="animate-spin" />
              正在识别字迹…
            </div>
          ) : null}
        </div>

        {readError ? (
          <p className="border-t border-[var(--lt-line)] px-4 py-2 text-[11.5px] leading-relaxed text-[var(--lt-coral)]">
            {readError}
          </p>
        ) : null}

        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          className="hidden"
          onChange={(event) => {
            void pickFile(event.target.files?.[0]);
            event.target.value = "";
          }}
        />

        {shot ? (
          <div className="flex items-center justify-end gap-2 border-t border-[var(--lt-line)] px-4 py-3">
            <button type="button" onClick={retake} disabled={busy} className="lt-btn lt-btn-soft lt-btn-sm">
              重拍
            </button>
            <button
              type="button"
              onClick={() => void recognize()}
              disabled={busy}
              className="lt-btn lt-btn-primary lt-btn-sm"
            >
              {busy ? <Loader2 size={12} className="animate-spin" /> : <Scan size={12} />}
              识别并填入
            </button>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2 border-t border-[var(--lt-line)] px-4 py-3">
            <CameraDevicePicker
              devices={devices}
              deviceId={deviceId}
              starting={state === "starting"}
              disabled={state !== "ready"}
              onChange={switchDevice}
            />
            <button
              type="button"
              onClick={() => setRotation((value) => (value + 270) % 360)}
              disabled={state !== "ready"}
              aria-label="逆时针旋转 90°"
              className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[12px] text-[var(--lt-muted)] transition-colors hover:bg-[var(--lt-surface-2)] disabled:opacity-40"
            >
              <RotateCw size={14} strokeWidth={1.8} className="-scale-x-100" />
              {rotation === 0 ? "旋转" : `${rotation}°`}
            </button>
            <span className="flex-1" />
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--lt-line)] px-3 text-[12.5px] transition-colors hover:bg-[var(--lt-surface-2)]"
            >
              <FileUp size={14} strokeWidth={1.9} />
              上传照片
            </button>
            <button
              type="button"
              onClick={capture}
              disabled={state !== "ready"}
              className="lt-btn lt-btn-primary lt-btn-sm"
            >
              <Camera size={14} strokeWidth={2} />
              拍摄
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
