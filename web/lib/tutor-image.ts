/**
 * LinkTutor 拍照/选图归一化（2026-12-02 去重）。
 *
 * `toJpeg` + `normalizeImage` 曾在 capture 与 training 各存一份，逻辑等价、
 * 仅错误文案不同。这里收敛为一份；错误字符串 `"not image"` / `"too large"`
 * 被调用方用 `err.message === ...` 判断，保持不变。
 */

/** 长边上限：与读题上传统一（2026-12-10），见 lib/image-fit。 */
import { READ_JPEG_QUALITY, READ_MAX_EDGE } from "./image-fit";

export const DEFAULT_MAX_EDGE = READ_MAX_EDGE;

/** 原图字节上限：超过直接拒绝，避免解出巨大位图。 */
export const DEFAULT_MAX_BYTES = 30 * 1024 * 1024;

/**
 * 把任意图片源按长边等比压到 maxEdge，白底导出 JPEG（data URL）。
 * JPEG 无透明通道，先铺白底，否则 PNG 透明区会变黑。
 */
export function toJpeg(
  source: CanvasImageSource,
  width: number,
  height: number,
  maxEdge: number = DEFAULT_MAX_EDGE,
  /** 从源图裁一块再压；拍照预览是竖屏时用它保证“看到多少拍多少”。 */
  sourceRect?: { x: number; y: number; w: number; h: number },
): string {
  const scale = Math.min(1, maxEdge / Math.max(1, width, height));
  const w = Math.max(1, Math.round(width * scale));
  const h = Math.max(1, Math.round(height * scale));
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("canvas unavailable");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, w, h);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(
    source,
    sourceRect?.x ?? 0,
    sourceRect?.y ?? 0,
    sourceRect?.w ?? width,
    sourceRect?.h ?? height,
    0,
    0,
    w,
    h,
  );
  return canvas.toDataURL("image/jpeg", READ_JPEG_QUALITY);
}

/**
 * 读图前统一方向与尺寸。手机照片常带 EXIF 旋转；直接按原始字节上传时，
 * 服务端 PIL 不会自动转正，模型可能读到横躺的卷子。这里用 createImageBitmap
 * 的 from-image 方向解码再转 JPEG；浏览器解不了的格式（如 HEIC）会明确失败。
 *
 * 抛出 `"not image"`（非图片）或 `"too large"`（超体积），调用方据此提示。
 */
export async function normalizeImage(
  file: File,
  opts: { maxBytes?: number; maxEdge?: number } = {},
): Promise<string> {
  const maxBytes = opts.maxBytes ?? DEFAULT_MAX_BYTES;
  const maxEdge = opts.maxEdge ?? DEFAULT_MAX_EDGE;
  if (!/^image\//i.test(file.type || "")) throw new Error("not image");
  if (file.size > maxBytes) throw new Error("too large");
  try {
    const bitmap = await createImageBitmap(file, {
      imageOrientation: "from-image",
    } as ImageBitmapOptions);
    try {
      return toJpeg(bitmap, bitmap.width, bitmap.height, maxEdge);
    } finally {
      bitmap.close();
    }
  } catch {
    /* 某些浏览器不支持 createImageBitmap 选项，退回 <img> 解码 */
  }
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const node = new Image();
      node.onload = () => resolve(node);
      node.onerror = () => reject(new Error("decode failed"));
      node.src = url;
    });
    return toJpeg(img, img.naturalWidth || img.width, img.naturalHeight || img.height, maxEdge);
  } finally {
    URL.revokeObjectURL(url);
  }
}
