/**
 * 统一摄像头入口（2026-11-20）。
 *
 * 高拍仪在系统里就是普通 UVC 摄像头。所有页面共用：
 * - 同一个设备选择 localStorage key；
 * - 同一套 2560×1920 请求；
 * - 同一套旧 deviceId 失效回退；
 * - 同一套错误分类与中文提示。
 */

import { classifyFile } from "./doc-attachments";
import { READ_JPEG_QUALITY, READ_MAX_EDGE } from "./image-fit";

export const CAMERA_DEVICE_KEY = "linkey.camera.deviceId";
export const CAMERA_IDEAL = { width: 2560, height: 1920 } as const;

export type CameraFailure = "denied" | "unavailable" | "busy" | "unknown";

export class CameraOpenError extends Error {
  code: CameraFailure;

  constructor(message: string, code: CameraFailure = "unknown") {
    super(message);
    this.name = "CameraOpenError";
    this.code = code;
  }
}

export function readCameraDeviceId(): string {
  if (typeof window === "undefined") return "";
  try {
    return window.localStorage.getItem(CAMERA_DEVICE_KEY) || "";
  } catch {
    return "";
  }
}

export function saveCameraDeviceId(deviceId: string): void {
  if (typeof window === "undefined") return;
  try {
    if (deviceId) window.localStorage.setItem(CAMERA_DEVICE_KEY, deviceId);
    else window.localStorage.removeItem(CAMERA_DEVICE_KEY);
  } catch {
    /* ignore */
  }
}

async function requestStream(deviceId?: string): Promise<MediaStream> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new CameraOpenError("当前环境不支持摄像头", "unavailable");
  }
  // 2026-11-21 真机修复：S1086L 高拍仪首档输出 3264×2448 Mjpeg，WebView2 的
  // 视频采集对该超高分辨率 Mjpeg 流协商失败（"无法播放媒体"，黑屏+拍摄禁用）。
  // ideal 是软约束拦不住设备选首档，必须用 max 硬上限逼驱动降到稳妥档，
  // 失败再逐级降档（读题 1920 长边已够，前端还会压到 2200px）。
  const attempts: Array<{ w: number; h: number } | null> = [
    { w: 2560, h: 1920 },
    { w: 1920, h: 1440 },
    { w: 1280, h: 960 },
    null, // 无约束兜底：让浏览器完全自协商
  ];

  async function tryOpen(max: { w: number; h: number } | null): Promise<MediaStream> {
    const video: MediaTrackConstraints = max
      ? { width: { ideal: max.w, max: max.w }, height: { ideal: max.h, max: max.h } }
      : {};
    if (deviceId) video.deviceId = { exact: deviceId };
    return navigator.mediaDevices.getUserMedia({ video, audio: false });
  }

  let lastError: unknown = null;
  for (const level of attempts) {
    try {
      return await tryOpen(level);
    } catch (error) {
      lastError = error;
      const name = (error as DOMException)?.name || "";
      // Keep the chosen device through every resolution fallback. Never open a
      // different camera silently when the requested ID is unavailable.
      // 权限拒绝/不可用不必逐级重试
      if (name === "NotAllowedError" || name === "SecurityError" || name === "NotSupportedError") {
        break;
      }
    }
  }
  if (deviceId && ["NotFoundError","OverconstrainedError"].includes((lastError as DOMException)?.name)) {
    throw new CameraOpenError("所选摄像头不可用，请重新选择设备。", "unavailable");
  }
  throw classify(lastError);
}

function classify(error: unknown): CameraOpenError {
  const name = (error as DOMException)?.name || "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return new CameraOpenError(
      "相机权限被拒绝：请在地址栏/系统设置里允许相机，然后重试。",
      "denied",
    );
  }
  if (name === "NotReadableError" || name === "AbortError") {
    return new CameraOpenError(
      "相机被其他程序占用，先关闭占用摄像头的软件再试。",
      "busy",
    );
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") {
    return new CameraOpenError("没有找到可用的摄像头", "unavailable");
  }
  return new CameraOpenError("相机启动失败，请改用上传照片。", "unknown");
}

export async function openCameraStream(preferredDeviceId?: string): Promise<{
  stream: MediaStream;
  deviceId: string;
  devices: MediaDeviceInfo[];
}> {
  const preferred = String(preferredDeviceId ?? readCameraDeviceId()).trim();
  const stream = await requestStream(preferred || undefined);
  const settingsId = stream.getVideoTracks()[0]?.getSettings?.().deviceId || "";
  let devices: MediaDeviceInfo[] = [];
  try {
    const list = await navigator.mediaDevices.enumerateDevices();
    devices = list.filter((device) => device.kind === "videoinput");
  } catch {
    /* 枚举失败不影响已经拿到的画面 */
  }
  const actual = [settingsId, preferred, ...devices.map((d) => d.deviceId)].find(
    (id) => id && devices.some((d) => d.deviceId === id),
  ) || settingsId || preferred;
  if (actual) saveCameraDeviceId(actual);
  return { stream, deviceId: actual, devices };
}

export function cameraErrorMessage(error: unknown, fallback = "相机启动失败，请改用上传照片。"): string {
  return error instanceof CameraOpenError ? error.message : fallback;
}

// 上传分辨率与质量统一由 lib/image-fit 决定（2026-12-10）：读题后端只要
// 2.2 秒，慢的是这张图本身传得太久。
const MAX_UPLOAD_EDGE = READ_MAX_EDGE;
const MAX_UPLOAD_BYTES = 30 * 1024 * 1024;

function drawUploadJpeg(source: CanvasImageSource, width: number, height: number): string {
  const scale = Math.min(1, MAX_UPLOAD_EDGE / Math.max(1, width, height));
  const w = Math.max(1, Math.round(width * scale));
  const h = Math.max(1, Math.round(height * scale));
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("canvas unavailable");
  // JPEG 没有透明通道：先铺白底，避免 PNG 透明区变黑。
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, w, h);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, 0, 0, w, h);
  return canvas.toDataURL("image/jpeg", READ_JPEG_QUALITY);
}

/**
 * 上传图片统一入口（2026-11-25）：EXIF 方向转正、压到长边 2200px、转 JPEG。
 *
 * 拍整页/训练页各自有一份私有实现；聊天里的单图附件以前直接 FileReader，
 * 4K/HEIC 或带 EXIF 旋转的照片会原样进入框选，WebView2 里可能黑图或方向
 * 错误。这里给聊天附件复用同一纪律。
 */
export async function normalizeImageFile(file: File): Promise<string> {
  if (classifyFile(file) !== "image" || !file.size) throw new Error("not an image");
  if (file.size > MAX_UPLOAD_BYTES) throw new Error("image too large");
  try {
    const bitmap = await createImageBitmap(file, {
      imageOrientation: "from-image",
    } as ImageBitmapOptions);
    try {
      return drawUploadJpeg(bitmap, bitmap.width, bitmap.height);
    } finally {
      bitmap.close();
    }
  } catch {
    /* 某些 WebView 不支持 createImageBitmap 的方向参数，退回 <img> 解码 */
  }
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const node = new Image();
      node.onload = () => resolve(node);
      node.onerror = () => reject(new Error("decode failed"));
      node.src = url;
    });
    return drawUploadJpeg(img, img.naturalWidth || img.width, img.naturalHeight || img.height);
  } finally {
    URL.revokeObjectURL(url);
  }
}
