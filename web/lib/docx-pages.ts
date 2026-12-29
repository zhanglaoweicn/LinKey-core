/**
 * Word（.docx）导入 → 逐页 JPEG（2026-12-04）。
 *
 * 拍照 / 图片 / PDF 之外的最后一种入口：老师发来的电子卷常常是 Word。
 * 读题管线只认"页图"，所以这里在浏览器里把 docx 排成 A4 再切成页图，
 * 与后端 PDF 转页（PyMuPDF 150dpi）产出同构的 `HomeworkPdfPage`。
 *
 * 为什么客户端转：
 * - 后端要 docx→PDF 得依赖 LibreOffice / Word COM，桌面端不保证有；
 * - docx-preview 已经随预览器打包，html2canvas 也在依赖里，零新增依赖；
 * - 卷子本身只有文字和插图，浏览器排版足够，不上传原文件也更省心。
 *
 * 分页策略：docx-preview 只按"显式分页符/节"分页，不会按纸高重排（Word
 * 存盘时的 lastRenderedPageBreak 不可靠）。这里先把页高约束拆掉，让内容
 * 连续排下来，再按 A4 高度自己切——切口选窗口内"墨量最少"的一行，
 * 避免把一行字拦腰截断。
 */

import type { HomeworkPdfPage } from "./homework-api";

/** A4 纵向比例：宽 210mm、高 297mm。 */
const A4_RATIO = 297 / 210;
/** 与后端 PDF 转页同档：210mm @150dpi ≈ 1240px。 */
const PAGE_WIDTH = 1240;
/** 与拍照页 MAX_SHOTS 对齐；超出部分由调用方提示。 */
export const DOCX_MAX_PAGES = 12;
/** 切页时向上/下探多少像素找空白行。 */
const CUT_WINDOW = 28;

export type DocxErrorCode = "legacy" | "empty" | "render";

export interface DocxPagesResult {
  ok: boolean;
  pages?: HomeworkPdfPage[];
  total?: number;
  code?: DocxErrorCode;
}

/** 逐行墨量（按 1/8 宽度采样），用于找干净的切页位置。 */
function rowInk(canvas: HTMLCanvasElement): { rows: Float32Array; ratio: number } {
  const smallW = 160;
  const ratio = canvas.width / smallW;
  const smallH = Math.max(1, Math.round(canvas.height / ratio));
  const probe = document.createElement("canvas");
  probe.width = smallW;
  probe.height = smallH;
  const ctx = probe.getContext("2d");
  if (!ctx) return { rows: new Float32Array(smallH), ratio };
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, smallW, smallH);
  ctx.drawImage(canvas, 0, 0, canvas.width, canvas.height, 0, 0, smallW, smallH);
  const { data } = ctx.getImageData(0, 0, smallW, smallH);
  const rows = new Float32Array(smallH);
  for (let y = 0; y < smallH; y++) {
    let ink = 0;
    for (let x = 0; x < smallW; x++) {
      const i = (y * smallW + x) * 4;
      // 只关心"有多黑"：白纸 255，墨字接近 0
      ink += 255 - (data[i] * 0.299 + data[i + 1] * 0.587 + data[i + 2] * 0.114);
    }
    rows[y] = ink;
  }
  return { rows, ratio };
}

/** 在 target 附近挑墨量最少的一行当切口，找不到就退回 target。 */
function snapCut(rows: Float32Array, ratio: number, target: number, lower: number): number {
  const center = Math.round(target / ratio);
  const span = Math.max(2, Math.round(CUT_WINDOW / ratio));
  const floor = Math.round(lower / ratio);
  const top = Math.max(floor + 1, center - span);
  const bottom = Math.min(rows.length - 1, center + span);
  if (bottom <= top) return target;
  let best = center;
  let bestInk = Number.POSITIVE_INFINITY;
  for (let y = top; y <= bottom; y++) {
    // 同等墨量时取更靠下的位置：宁可这页多留白，也不把整行挤到下页
    if (rows[y] < bestInk || (rows[y] === bestInk && y > best)) {
      bestInk = rows[y];
      best = y;
    }
  }
  return Math.round(best * ratio);
}

/**
 * .docx → 逐页 JPEG dataURL。`code` 供调用方翻译：
 * - legacy：老式二进制 .doc，浏览器解不了，需另存为 .docx
 * - empty：文档里没有任何可渲染内容
 * - render：渲染/截图失败（字体或画布不可用）
 */
export async function docxToPages(file: File): Promise<DocxPagesResult> {
  if (!/\.docx$/i.test(file.name || "")) return { ok: false, code: "legacy" };

  const host = document.createElement("div");
  host.setAttribute("aria-hidden", "true");
  // 留在视口内（z-index 压到页面底下）：html2canvas 对 display:none /
  // 完全移出视口的元素容易截出空白，这里靠层级隐藏而不是几何隐藏。
  host.style.cssText =
    "position:fixed;left:0;top:0;z-index:-1;background:#ffffff;padding:0;margin:0;width:794px;";
  document.body.appendChild(host);

  try {
    const { renderAsync } = await import("docx-preview");
    const buffer = await file.arrayBuffer();
    await renderAsync(buffer, host, undefined, {
      className: "docx",
      inWrapper: false,
      breakPages: false,
      ignoreLastRenderedPageBreak: true,
      useBase64URL: true,
    });

    const sections = Array.from(host.querySelectorAll<HTMLElement>("section.docx"));
    if (!sections.length) return { ok: false, code: "empty" };

    // 拆掉固定页高：内容一旦超过一页会溢出到框外，固定高度截出来就是断的。
    for (const section of sections) {
      section.style.height = "auto";
      section.style.minHeight = "0";
      section.style.margin = "0";
      section.style.boxShadow = "none";
      section.style.overflow = "visible";
    }
    if (document.fonts?.ready) {
      try {
        await document.fonts.ready;
      } catch {
        /* 字体就绪失败不阻塞排版 */
      }
    }

    const width = Math.max(1, Math.ceil(host.scrollWidth));
    const height = Math.max(1, Math.ceil(host.scrollHeight));
    const { default: html2canvas } = await import("html2canvas");
    const shot = await html2canvas(host, {
      backgroundColor: "#ffffff",
      scale: Math.max(1, PAGE_WIDTH / width),
      width,
      height,
      windowWidth: width,
      windowHeight: height,
      logging: false,
      useCORS: true,
    });
    if (!shot.width || !shot.height) return { ok: false, code: "render" };

    const pageH = Math.round(shot.width * A4_RATIO);
    const total = Math.max(1, Math.ceil((shot.height - 6) / pageH));
    const { rows, ratio } = rowInk(shot);

    const pages: HomeworkPdfPage[] = [];
    let y = 0;
    for (let i = 0; i < total && pages.length < DOCX_MAX_PAGES; i++) {
      const isLast = i === total - 1;
      const target = y + pageH;
      const end = isLast ? shot.height : snapCut(rows, ratio, target, y + Math.round(pageH * 0.5));
      const h = Math.max(1, end - y);
      if (h < 24) break;

      const page = document.createElement("canvas");
      page.width = shot.width;
      page.height = h;
      const ctx = page.getContext("2d");
      if (!ctx) return { ok: false, code: "render" };
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, page.width, page.height);
      ctx.drawImage(shot, 0, y, shot.width, h, 0, 0, shot.width, h);
      pages.push({
        page: pages.length + 1,
        data_url: page.toDataURL("image/jpeg", 0.92),
        width: page.width,
        height: page.height,
      });
      y = end;
    }
    if (!pages.length) return { ok: false, code: "empty" };
    return { ok: true, pages, total };
  } catch {
    return { ok: false, code: "render" };
  } finally {
    host.remove();
  }
}
