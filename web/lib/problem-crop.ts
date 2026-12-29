/**
 * 把「这一页原图 + 这道题的 bbox」裁成一张题图（2026-11-27）。
 *
 * 为什么需要：讲解只拿文字时，图标题（"图中①②③④指什么"）模型只能按教材常见
 * 画法猜，答对是运气。画布本来就保存了原卷页图和每题 bbox，裁一张图随讲解一起
 * 发给模型，题面就和学生看到的一致了。
 *
 * 输出 JPEG dataURL；任何一步失败返回空串，调用方按"无图"继续，绝不阻断讲题。
 */

import { bbox1000 } from "./bbox";

export function normalizeBox(bbox?: number[] | null, pad = 0.028): [number, number, number, number] | null {
  const grid = bbox1000(bbox);
  if (!grid) return null;
  const [x, y, w, h] = grid.map(v => v / 1000);
  const left = Math.max(0, x - pad);
  const top = Math.max(0, y - pad);
  return [left, top, Math.min(1, x + w + pad) - left, Math.min(1, y + h + pad) - top];
}

// 高拍仪纸边阴影可能被识别成贯穿整页的狭长附图。
export function isPageEdgeStrip(bbox?: number[] | null) {
  const rect = normalizeBox(bbox, 0);
  if (!rect) return false;
  const [x,y,w,h] = rect;
  return y <= 0.01 && y+h >= 0.99 && w <= 0.24 && (x <= 0.01 || x+w >= 0.99);
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("image load failed"));
    img.src = url;
  });
}

function coverRatio(
  a: [number, number, number, number],
  b: [number, number, number, number],
): number {
  const [ax, ay, aw, ah] = a;
  const [bx, by, bw, bh] = b;
  const iw = Math.min(ax + aw, bx + bw) - Math.max(ax, bx);
  const ih = Math.min(ay + ah, by + bh) - Math.max(ay, by);
  if (iw <= 0 || ih <= 0) return 0;
  return (iw * ih) / (bw * bh);
}

/**
 * 裁题图；返回 data:image/jpeg;base64,... （失败返回 ""）。
 *
 * `figureBBox` 是后端从版面里标出的配图区域（0–1 或 0–1000）。题干在左、
 * 图在右/上时，单裁 bbox 会把图切掉；给了配图就用"题干在上、图在下"的
 * 一张图，模型一次看到题面和图件。
 */
export async function cropProblemImage(
  pageImageUrl: string,
  bbox?: number[] | null,
  maxSide = 1400,
  figureBBox?: number[] | null,
  padding = 0.028,
): Promise<string> {
  const box = normalizeBox(bbox, padding);
  if (!pageImageUrl || !box) return "";
  let figure = isPageEdgeStrip(figureBBox) ? null : normalizeBox(figureBBox);
  // 图已经在题目框里（比例够高）就不重复拼一张。
  if (figure && coverRatio(box, figure) >= 0.98) figure = null;
  try {
    const img = await loadImage(pageImageUrl);
    const nw = img.naturalWidth || img.width;
    const nh = img.naturalHeight || img.height;
    if (!nw || !nh) return "";
    const [x, y, w, h] = box;
    const sx = Math.round(x * nw);
    const sy = Math.round(y * nh);
    const sw = Math.min(nw - sx, Math.max(1, Math.round(w * nw)));
    const sh = Math.min(nh - sy, Math.max(1, Math.round(h * nh)));

    if (!figure) {
      const scale = Math.min(1, maxSide / Math.max(sw, sh));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(16, Math.round(sw * scale));
      canvas.height = Math.max(16, Math.round(sh * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) return "";
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/jpeg", 0.9);
    }

    const [fx, fy, fw, fh] = figure;
    // 图块是"墨迹"的紧框，图注（"图2"）和轴标签常在墨迹外一圈：
    // 左右/上留 1.5% 页宽，底部留 5% 页高，别把图注裁掉。
    const mx = Math.round(nw * 0.015);
    const my = Math.round(nh * 0.015);
    const mb = Math.round(nh * 0.05);
    const fsx = Math.max(0, Math.round(fx * nw) - mx);
    const fsy = Math.max(0, Math.round(fy * nh) - my);
    const fsw = Math.min(nw - fsx, Math.round(fw * nw) + mx * 2);
    let fsh = Math.min(nh - fsy, Math.round(fh * nh) + my + mb);
    // 2026-12-07 地理卷：材料图在题目上方时，底部 5% 图注留边会一路裁到
    // 题目文字，拼出来的图里第 15 题出现两次、还带进第 16 题。图块底边
    // 一旦越过题干顶部，就停在题干上方。
    if (fy + fh <= y + 0.028 && fsy < sy && fsy + fsh > sy) {
      fsh = Math.max(16, sy - fsy - Math.round(nh * 0.004));
    }

    // 两段同宽：先按较长边定宽，再按总高收一次，别让长图超出预算。
    let width = Math.min(maxSide, Math.max(sw, fsw));
    const gap = 12;
    let qH = Math.round((width * sh) / sw);
    let fH = Math.round((width * fsh) / fsw);
    const maxTotal = Math.round(maxSide * 1.5);
    if (qH + gap + fH > maxTotal) {
      const k = maxTotal / (qH + gap + fH);
      width = Math.max(64, Math.round(width * k));
      qH = Math.round((width * sh) / sw);
      fH = Math.round((width * fsh) / fsw);
    }
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = qH + gap + fH;
    const ctx = canvas.getContext("2d");
    if (!ctx) return "";
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, sx, sy, sw, sh, 0, 0, width, qH);
    ctx.drawImage(img, fsx, fsy, fsw, fsh, 0, qH + gap, width, fH);
    return canvas.toDataURL("image/jpeg", 0.9);
  } catch {
    return "";
  }
}

// Leave at least half of every detected inter-question gap untouched.
// A manual selection or unknown neighbouring box must never be expanded.
export function safeCropMargin(
  item: {bbox?:number[]|null;id?:unknown},
  items: {bbox?:number[]|null;id?:unknown}[],
) {
  if (String(item.id).startsWith("manual-")) return 0;
  if (items.length < 2) return undefined;
  const box = bbox1000(item.bbox);
  if (!box) return 0;
  const [x,y,w,h] = box;
  let margin = 14;
  for (const peer of items) {
    if (peer === item) continue;
    const other = bbox1000(peer.bbox);
    if (!other) return 0;
    const [a,b,c,d] = other;
    const gap = Math.max(a-x-w,x-a-c,b-y-h,y-b-d,0);
    margin = Math.min(margin, Math.floor(gap/2));
  }
  return margin/1000;
}
