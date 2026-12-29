"use client";
/**
 * 写作拍照输入弹窗：摄像头/高拍仪取景或上传图片 → 调写作文字识别接口。
 * 只负责取景、预览与识别结果回调；具体插入由写作页处理。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Camera,
  FileUp,
  Loader2,
  RefreshCw,
  RotateCw,
  Scan,
  VideoOff,
  X,
} from "lucide-react";
import { CameraDevicePicker } from "@/components/camera/CameraDevicePicker";
import {
  CAMERA_DEVICE_KEY,
  CameraOpenError,
  normalizeImageFile,
  openCameraStream,
} from "@/lib/camera";
import { transcribeWritingImage } from "@/lib/tutor-study-api";

type CameraState = "starting" | "ready" | "denied" | "unavailable" | "busy" | "unknown";

export default function WritingCameraDialog({
  open,
  onClose,
  onRecognized,
  title = "拍照输入",
  hint = "把作文、笔记或草稿放在镜头下拍一张，识别后可继续编辑。",
  recognizeImage,
}: {
  open: boolean;
  onClose: () => void;
  onRecognized: (text: string) => void;
  title?: string;
  hint?: string;
  /** Optional custom image→text recognizer; defaults to the generic writing OCR route. */
  recognizeImage?: (imageDataUrl: string) => Promise<string>;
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
  const [shot, setShot] = useState("");
  const [recognizing, setRecognizing] = useState(false);
  const [readError, setReadError] = useState("");
  const [recognitionError, setRecognitionError] = useState("");

  const stopStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }, []);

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
            : "相机启动失败，可以直接上传图片。",
        );
      }
    },
    [stopStream],
  );

  useEffect(() => {
    openRef.current = open;
    if (!open) {
      stopStream();
      return;
    }
    setShot("");
    setReadError("");
    setErrorText("");
    setRotation(0);
    setRecognizing(false);
    const preferred =
      typeof window === "undefined" ? "" : window.localStorage.getItem(CAMERA_DEVICE_KEY) || "";
    setDeviceId(preferred);
    void startStream(preferred);
    return stopStream;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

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

  const takePhoto = useCallback(() => {
    const frame = grabFrame();
    if (!frame) {
      setReadError("画面还没准备好，请稍等一秒再拍。");
      return;
    }
    setReadError("");
    setShot(frame);
    stopStream();
  }, [grabFrame, stopStream]);

  const pickImage = useCallback(async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    setReadError("");
    try {
      const dataUrl = await normalizeImageFile(file);
      setShot(dataUrl);
      stopStream();
    } catch {
      setReadError("这张图片读不出来，请换一张 JPG/PNG 照片。");
    }
    if (fileRef.current) fileRef.current.value = "";
  }, [stopStream]);

  const retake = useCallback(() => {
    setShot("");
    setReadError("");
    setRecognitionError("");
    void startStream(deviceId);
  }, [deviceId, startStream]);

  const recognize = useCallback(async () => {
    if (!shot || recognizing) return;
    setRecognizing(true);
    setRecognitionError("");
    try {
      const text = recognizeImage
        ? await recognizeImage(shot)
        : (await transcribeWritingImage(shot)).text;
      if (!String(text || "").trim()) {
        setRecognitionError("没有识别到文字，请重拍一张更清晰、更完整的照片。");
        return;
      }
      onRecognized(String(text));
      onClose();
    } catch (err) {
      setRecognitionError(err instanceof Error ? err.message : "文字识别失败，请稍后重试。");
    } finally {
      setRecognizing(false);
    }
  }, [onClose, onRecognized, recognizing, recognizeImage, shot]);

  if (!open) return null;

  return (
    <div className="lt-app lt-dialog-backdrop fixed inset-0 z-[90] flex items-center justify-center p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="lt-card flex max-h-[92vh] w-full max-w-[760px] flex-col overflow-hidden p-0"
      >
        <div className="flex items-center gap-2 border-b border-[var(--lt-line)] px-4 py-3">
          <Camera size={15} className="text-[var(--lt-coral)]" />
          <div className="min-w-0 flex-1">
            <div className="text-[13.5px] font-semibold">{title}</div>
            <div className="mt-0.5 text-[10.5px] text-[var(--lt-muted)]">{hint}</div>
          </div>
          <button
            type="button"
            onClick={() => {
              stopStream();
              onClose();
            }}
            className="grid h-8 w-8 place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]"
            aria-label="关闭"
          >
            <X size={16} />
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          {shot ? (
            <div className="space-y-3">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={shot}
                alt="拍照预览"
                className="max-h-[52vh] w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] object-contain"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" onClick={retake} disabled={recognizing}>
                    <RefreshCw size={13} /> 重拍
                  </button>
                  <button
                    type="button"
                    className="lt-btn lt-btn-soft lt-btn-sm"
                    onClick={() => fileRef.current?.click()}
                    disabled={recognizing}
                  >
                    <FileUp size={13} /> 换一张图片
                  </button>
                </div>
                <button type="button" className="lt-btn lt-btn-primary" onClick={() => void recognize()} disabled={recognizing}>
                  {recognizing ? <Loader2 size={14} className="animate-spin" /> : <Scan size={14} />}
                  {recognizing ? "正在识别文字…" : "识别文字"}
                </button>
              </div>
              {recognitionError ? (
                <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
                  {recognitionError}
                </div>
              ) : null}
            </div>
          ) : (
            <div className="space-y-3">
              <div className="relative overflow-hidden rounded-xl border border-[var(--lt-line)] bg-black">
                {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
                <video
                  ref={videoRef}
                  className="max-h-[50vh] w-full object-contain"
                  style={{ transform: `rotate(${rotation}deg)` }}
                  muted
                  playsInline
                />
                {state !== "ready" ? (
                  <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/70 px-4 text-center text-[12px] text-white">
                    {state === "starting" ? (
                      <>
                        <Loader2 size={18} className="animate-spin" />
                        正在打开摄像头…
                      </>
                    ) : (
                      <>
                        <VideoOff size={20} />
                        <span>{errorText || "摄像头不可用，请上传图片。"}</span>
                      </>
                    )}
                  </div>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CameraDevicePicker
                  devices={devices}
                  deviceId={deviceId}
                  onChange={switchDevice}
                  disabled={state === "starting"}
                  starting={state === "starting"}
                />
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    className="lt-btn lt-btn-soft lt-btn-sm"
                    onClick={() => setRotation((r) => (r + 90) % 360)}
                    title="画面拍歪时旋转，快门会按旋转后的方向保存"
                  >
                    <RotateCw size={13} /> 旋转
                  </button>
                  <button
                    type="button"
                    className="lt-btn lt-btn-soft lt-btn-sm"
                    onClick={() => fileRef.current?.click()}
                  >
                    <FileUp size={13} /> 上传图片
                  </button>
                  <button
                    type="button"
                    className="lt-btn lt-btn-primary"
                    onClick={takePhoto}
                    disabled={state !== "ready"}
                  >
                    <Camera size={14} /> 拍照
                  </button>
                </div>
              </div>
              {readError ? (
                <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
                  {readError}
                </div>
              ) : null}
              <p className="text-[11px] text-[var(--lt-muted)]">
                也可以把作文/笔记图片直接上传；拍照后先预览确认，再点“识别文字”插入编辑器。
              </p>
            </div>
          )}
        </div>

        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          className="hidden"
          onChange={(event) => void pickImage(event.target.files)}
        />
      </div>
    </div>
  );
}
