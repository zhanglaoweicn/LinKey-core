/**
 * figure-crop —— 本地真裁题图（V62-02，双链路契约的 figure_bbox 链路）。
 *
 * 契约（docs/k12/diagram-spec.md §双链路）：裁图只给孩子看，不参与读题；
 * 必须携带 source_page_id + bbox + generation 可回溯到原帧；原图不被修改。
 *
 * 坐标数学与 homework confirmCrop 同源（逆 pan/zoom 变换 → 原图像素），
 * 抽成纯函数以便单测（V62-05）。
 */

export interface CropRect {
  /** 归一化 0–1（左上原点），相对取景框 */
  x: number
  y: number
  w: number
  h: number
}

export interface SourceRect {
  /** 原图像素 */
  sx: number
  sy: number
  sw: number
  sh: number
}

/** 裁图元数据：可回溯到原帧 */
export interface FigureMeta {
  /** 生成序号（同一页多次裁图时递增） */
  generation: number
  /** 归一化 bbox（回原帧用） */
  bbox: CropRect
  /** 原帧页 id（当前为会话内页序号；多页快照落地后换 pageId） */
  source_page_id: string
}

/**
 * 把归一化裁选框经 pan/zoom 逆变换映射回原图像素。
 * 与 homework confirmCrop 同一算法（contain 内容盒 + 缩放平移逆变换）。
 */
export function computeSourceRect(args: {
  cropRect: CropRect
  zoom: number
  pan: { x: number; y: number }
  /** 取景框显示尺寸（px） */
  frameW: number
  frameH: number
  /** 原图自然尺寸（px） */
  naturalW: number
  naturalH: number
}): SourceRect | null {
  const { cropRect, zoom, pan, frameW, frameH, naturalW, naturalH } = args
  if (!(frameW > 0 && frameH > 0 && naturalW > 0 && naturalH > 0)) return null
  const a = naturalW / naturalH
  // contain 内容盒：图在框内的实际显示区域
  let cw = frameW
  let ch = frameH
  let cx0 = 0
  let cy0 = 0
  if (frameW / frameH > a) {
    ch = frameH
    cw = frameH * a
    cx0 = (frameW - cw) / 2
  } else {
    cw = frameW
    ch = frameW / a
    cy0 = (frameH - ch) / 2
  }
  // 逆变换：显示坐标 = (原图归一化坐标 × 内容盒) × zoom + pan + 框中心偏移
  const inv = (fx: number, fy: number) => ({
    ux: (fx - pan.x - frameW / 2) / zoom + frameW / 2,
    uy: (fy - pan.y - frameH / 2) / zoom + frameH / 2,
  })
  const c1 = inv(cropRect.x * frameW, cropRect.y * frameH)
  const c2 = inv((cropRect.x + cropRect.w) * frameW, (cropRect.y + cropRect.h) * frameH)
  const ux0 = Math.min(c1.ux, c2.ux)
  const ux1 = Math.max(c1.ux, c2.ux)
  const uy0 = Math.min(c1.uy, c2.uy)
  const uy1 = Math.max(c1.uy, c2.uy)
  const sx = Math.max(0, Math.round(((ux0 - cx0) / cw) * naturalW))
  const sy = Math.max(0, Math.round(((uy0 - cy0) / ch) * naturalH))
  const sw = Math.min(naturalW - sx, Math.round(((ux1 - ux0) / cw) * naturalW))
  const sh = Math.min(naturalH - sy, Math.round(((uy1 - uy0) / ch) * naturalH))
  if (sw < 4 || sh < 4) return null
  return { sx, sy, sw, sh }
}

/**
 * 从原 blob 裁出独立题图（canvas 绘制，不改原图）。
 * 返回 dataURL（题图卡展示）+ 可回溯元数据。
 */
export async function cropFigure(
  blob: Blob,
  cropRect: CropRect,
  meta: { zoom: number; pan: { x: number; y: number }; frameW: number; frameH: number; sourcePageId: string; generation: number },
): Promise<{ dataUrl: string; meta: FigureMeta } | null> {
  if (typeof document === 'undefined') return null // SSR 保护
  const img = await new Promise<HTMLImageElement | null>(resolve => {
    const im = new Image()
    const url = URL.createObjectURL(blob)
    im.onload = () => {
      URL.revokeObjectURL(url)
      resolve(im)
    }
    im.onerror = () => {
      URL.revokeObjectURL(url)
      resolve(null)
    }
    im.src = url
  })
  if (!img) return null
  const rect = computeSourceRect({
    cropRect,
    zoom: meta.zoom,
    pan: meta.pan,
    frameW: meta.frameW,
    frameH: meta.frameH,
    naturalW: img.naturalWidth,
    naturalH: img.naturalHeight,
  })
  if (!rect) return null
  const canvas = document.createElement('canvas')
  canvas.width = rect.sw
  canvas.height = rect.sh
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.drawImage(img, rect.sx, rect.sy, rect.sw, rect.sh, 0, 0, rect.sw, rect.sh)
  return {
    dataUrl: canvas.toDataURL('image/jpeg', 0.9),
    meta: {
      generation: meta.generation,
      bbox: { ...cropRect },
      source_page_id: meta.sourcePageId,
    },
  }
}
