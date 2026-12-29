"use client";
/**
 * ShotCropper — 在拍好的整页照片上框选一道题(focus_box 契约)。
 *
 * 与 k12 homework confirmCrop 同源的几何纪律(见 lib/figure-crop.ts):
 *  - <img> 绝不用 object-fit: contain(留边会让归一化 bbox 参照系偏移),
 *    这里把图按 contain 内容盒绝对定位,覆盖层与内容盒同矩形;
 *  - 归一化坐标相对【图像矩形】而不是容器;
 *  - 框选结果 = 整页归一化 {x,y,w,h}(0–1),交给 /homework/read 的 focus_box。
 *
 * 交互(2026-11-12 重写):
 *  - 拖空白处 = 新框;拖框内 = 移动整框;拖 8 个手柄 = 调整对应边/角。
 *    旧版任何新拖拽都会重画,且覆盖层定位把 rect 直接除以内容盒全宽——
 *    百分比相对内层(缩放)div 解析,偏离画面中心时显示框向中心位移,
 *    用户"只能选到部分"。现在覆盖层与手柄一律用内层坐标系定位。
 *  - 缩放时坐标换算以内层 div 自身中心为缩放pivot(contain 居中时与
 *    框中心重合,与 normBox 的 inv() 一致)。
 *  - 框尺寸经 ResizeObserver 进 state(React 19 禁止渲染期读 ref)。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { Hand, Maximize2, Scan, ZoomIn, ZoomOut } from "lucide-react";
import { useTranslation } from "react-i18next";
import { dataUrlToBlob } from "@/lib/pending-prompt";

export interface NormalizedBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

const MIN_ZOOM = 0.35;
const MAX_ZOOM = 3.5;
const HANDLE_HIT = 12; // 命中判定:距边/角多少屏幕像素算抓到手柄

interface Rect {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

type Handle = "nw" | "n" | "ne" | "e" | "se" | "s" | "sw" | "w";

const HANDLES: Handle[] = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];

export interface ShotCropperProps {
  src: string;
  alt: string;
  /** 确认框选;box=null 表示读整页。croppedDataUrl 是按 bbox 裁出的题图(整页时为 null) */
  onConfirm: (box: NormalizedBox | null, croppedDataUrl: string | null) => void;
  /** 底部两个按钮的文案；默认是拍题读题的“读整页/读框选”。 */
  wholeLabel?: string;
  confirmLabel?: string;
  /**
   * 不放「读整页」按钮（2026-12-09）。
   *
   * 拍照/导入的主流程已经自动整页切题，进到这个框选器只意味着一件事：
   * 自动切得不准、用户要自己圈一道。这时候再摆一个「识别整页所有题」，
   * 等于把人又送回他刚离开的那一步，白绕一圈。
   */
  hideWhole?: boolean;
  /**
   * 放进高度受限的弹窗（拍照框选）时用矮一点的画布，让下方
   * 「读整页 / 读框选」按钮留在可视区里（2026-11-27 真机：按钮被
   * overflow-hidden 的媒体框裁掉，只剩「拉正 / 上一步」，学生不知道下一步）。
   */
  compact?: boolean;
  /** 放进已有固定高度的弹窗时，画布填满剩余空间（配合大尺寸裁切窗）。 */
  fill?: boolean;
}

export default function ShotCropper({
  src,
  alt,
  onConfirm,
  wholeLabel,
  confirmLabel,
  hideWhole = false,
  compact = false,
  fill = false,
}: ShotCropperProps) {
  const { t } = useTranslation();
  const frameRef = useRef<HTMLDivElement | null>(null);
  const [frameSize, setFrameSize] = useState({ w: 0, h: 0 });
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [panMode, setPanMode] = useState(false);
  const panRef = useRef({ x: 0, y: 0 });
  const panDragRef = useRef<{
    startX: number;
    startY: number;
    origX: number;
    origY: number;
  } | null>(null);
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null);
  const [rect, setRect] = useState<Rect | null>(null);
  const dragRef = useRef<{
    mode: "new" | "move" | "resize";
    handle: Handle | null;
    start: { x: number; y: number };
    orig: Rect | null;
  } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [cursor, setCursor] = useState("default");

  useEffect(() => {
    const frame = frameRef.current;
    if (!frame) return;
    const observer = new ResizeObserver(() => {
      setFrameSize({ w: frame.clientWidth, h: frame.clientHeight });
    });
    observer.observe(frame);
    setFrameSize({ w: frame.clientWidth, h: frame.clientHeight });
    return () => observer.disconnect();
  }, []);

  // contain 内容盒:图在框内的实际显示区域(覆盖层贴这个矩形,不是容器)
  const content = (() => {
    const { w: fw, h: fh } = frameSize;
    if (!(fw > 0 && fh > 0) || !natural) return null;
    const a = natural.w / natural.h;
    let cw = fw;
    let ch = fh;
    let cx0 = 0;
    let cy0 = 0;
    if (fw / fh > a) {
      ch = fh;
      cw = fh * a;
      cx0 = (fw - cw) / 2;
    } else {
      cw = fw;
      ch = fw / a;
      cy0 = (fh - ch) / 2;
    }
    return { cw, ch, cx0, cy0, fw, fh };
  })();

  // 框坐标(frame 屏幕 px)⇄ 内层 div 坐标(覆盖层/手柄的定位坐标系)。
  // 内层被 scale(zoom) 缩放、pivot 为自身中心;contain 居中时该中心与框中心重合。
  const toInner = useCallback(
    (px: number, py: number) => {
      if (!content) return { ix: 0, iy: 0 };
      return {
        ix: (px - pan.x - content.fw / 2) / zoom + content.fw / 2 - content.cx0,
        iy: (py - pan.y - content.fh / 2) / zoom + content.fh / 2 - content.cy0,
      };
    },
    [content, pan.x, pan.y, zoom],
  );

  const normBox = useCallback((): NormalizedBox | null => {
    if (!rect || !natural || !content) return null;
    // 屏幕矩形(含 zoom,相对框)→ 图像归一化坐标:先减框中心与内容盒偏移,除 zoom
    const inv = (px: number, py: number) => {
      const fx = (px - pan.x - content.fw / 2) / zoom + content.fw / 2 - content.cx0;
      const fy = (py - pan.y - content.fh / 2) / zoom + content.fh / 2 - content.cy0;
      return { u: fx / content.cw, v: fy / content.ch };
    };
    const a = inv(Math.min(rect.x0, rect.x1), Math.min(rect.y0, rect.y1));
    const b = inv(Math.max(rect.x0, rect.x1), Math.max(rect.y0, rect.y1));
    const x = Math.max(0, Math.min(1, Math.min(a.u, b.u)));
    const y = Math.max(0, Math.min(1, Math.min(a.v, b.v)));
    const w = Math.max(0, Math.min(1 - x, Math.max(a.u, b.u) - x));
    const h = Math.max(0, Math.min(1 - y, Math.max(a.v, b.v) - y));
    if (w < 0.02 || h < 0.02) return null; // 误触而不是框选
    return { x, y, w, h };
  }, [content, natural, pan.x, pan.y, rect, zoom]);

  const cropPreview = useCallback(async (): Promise<string | null> => {
    const box = normBox();
    if (!box || !src || !natural || !content) return null;
    const blob = dataUrlToBlob(src);
    if (!blob) return null;
    // normBox 已经相对【图像内容盒】归一化；不要再乘整个取景框，
    // 否则框选坐标会被二次缩放，裁出来的题图和实际框不一致。
    const sx = Math.max(0, Math.round(box.x * natural.w));
    const sy = Math.max(0, Math.round(box.y * natural.h));
    const sw = Math.min(natural.w - sx, Math.round(box.w * natural.w));
    const sh = Math.min(natural.h - sy, Math.round(box.h * natural.h));
    if (sw < 4 || sh < 4) return null;
    const rectPx = { sx, sy, sw, sh };
    const img = await new Promise<HTMLImageElement | null>((resolve) => {
      const im = new Image();
      const url = URL.createObjectURL(blob);
      im.onload = () => {
        URL.revokeObjectURL(url);
        resolve(im);
      };
      im.onerror = () => {
        URL.revokeObjectURL(url);
        resolve(null);
      };
      im.src = url;
    });
    if (!img) return null;
    const canvas = document.createElement("canvas");
    canvas.width = rectPx.sw;
    canvas.height = rectPx.sh;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.drawImage(img, rectPx.sx, rectPx.sy, rectPx.sw, rectPx.sh, 0, 0, rectPx.sw, rectPx.sh);
    return canvas.toDataURL("image/jpeg", 0.9);
  }, [content, natural, normBox, src, zoom]);

  const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

  // 放大后允许平移，但画布不能被拖出可视区；平移量以内容盒中心为原点。
  const clampPan = useCallback(
    (next: { x: number; y: number }) => {
      if (!content || zoom <= 1.001) return { x: 0, y: 0 };
      const maxX = Math.max(0, (content.cw * zoom - content.fw) / 2);
      const maxY = Math.max(0, (content.ch * zoom - content.fh) / 2);
      return {
        x: clamp(next.x, -maxX, maxX),
        y: clamp(next.y, -maxY, maxY),
      };
    },
    [content, zoom],
  );

  useEffect(() => {
    const next = clampPan(panRef.current);
    if (next.x === panRef.current.x && next.y === panRef.current.y) return;
    panRef.current = next;
    setPan(next);
  }, [clampPan]);

  const onPointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const frame = frameRef.current;
      if (!frame) return;
      const b = frame.getBoundingClientRect();
      const px = e.clientX - b.left;
      const py = e.clientY - b.top;
      if (panMode && zoom > 1.001) {
        panDragRef.current = {
          startX: px,
          startY: py,
          origX: panRef.current.x,
          origY: panRef.current.y,
        };
        setDragging(true);
        setCursor("grabbing");
        frame.setPointerCapture(e.pointerId);
        return;
      }
      setRect((current) => {
        let mode: "new" | "move" | "resize" = "new";
        let handle: Handle | null = null;
        let orig: Rect | null = current;
        if (current) {
          const x0 = Math.min(current.x0, current.x1);
          const x1 = Math.max(current.x0, current.x1);
          const y0 = Math.min(current.y0, current.y1);
          const y1 = Math.max(current.y0, current.y1);
          const near = (v: number, edge: number) => Math.abs(v - edge) <= HANDLE_HIT;
          const inX = px >= x0 && px <= x1;
          const inY = py >= y0 && py <= y1;
          const h = (() => {
            if (near(px, x0) && near(py, y0)) return "nw" as Handle;
            if (near(px, x1) && near(py, y0)) return "ne" as Handle;
            if (near(px, x1) && near(py, y1)) return "se" as Handle;
            if (near(px, x0) && near(py, y1)) return "sw" as Handle;
            if (near(py, y0) && inX) return "n" as Handle;
            if (near(py, y1) && inX) return "s" as Handle;
            if (near(px, x0) && inY) return "w" as Handle;
            if (near(px, x1) && inY) return "e" as Handle;
            return null;
          })();
          if (h) {
            mode = "resize";
            handle = h;
          } else if (inX && inY) {
            mode = "move";
          }
          orig = { ...current };
        }
        dragRef.current = {
          mode,
          handle,
          start: { x: px, y: py },
          orig: mode === "new" ? null : orig,
        };
        if (mode === "new") {
          return { x0: px, y0: py, x1: px, y1: py };
        }
        return current;
      });
      setDragging(true);
      setCursor("crosshair");
      frame.setPointerCapture(e.pointerId);
    },
    [panMode, zoom],
  );

  const onPointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const frame = frameRef.current;
      if (!frame) return;
      const b = frame.getBoundingClientRect();
      const px = e.clientX - b.left;
      const py = e.clientY - b.top;
      const pd = panDragRef.current;
      if (pd) {
        const next = clampPan({
          x: pd.origX + (px - pd.startX),
          y: pd.origY + (py - pd.startY),
        });
        const dx = next.x - panRef.current.x;
        const dy = next.y - panRef.current.y;
        panRef.current = next;
        setPan(next);
        if (dx || dy) {
          // 框选跟着画面一起走，避免平移后选框“粘”在窗口上。
          setRect((r) =>
            r
              ? {
                  x0: r.x0 + dx,
                  y0: r.y0 + dy,
                  x1: r.x1 + dx,
                  y1: r.y1 + dy,
                }
              : r,
          );
        }
        return;
      }
      const d = dragRef.current;
      if (d) {
        const dx = px - d.start.x;
        const dy = py - d.start.y;
        if (d.mode === "new") {
          setRect((r) => (r ? { ...r, x1: px, y1: py } : r));
        } else if (d.mode === "move" && d.orig) {
          // 平移量按框边界收敛,保持宽高不变形
          const dxc = clamp(dx, -d.orig.x0, frame.clientWidth - d.orig.x1);
          const dyc = clamp(dy, -d.orig.y0, frame.clientHeight - d.orig.y1);
          setRect({
            x0: d.orig.x0 + dxc,
            y0: d.orig.y0 + dyc,
            x1: d.orig.x1 + dxc,
            y1: d.orig.y1 + dyc,
          });
        } else if (d.mode === "resize" && d.orig && d.handle) {
          let { x0, y0, x1, y1 } = d.orig;
          if (d.handle.includes("w")) x0 = px;
          if (d.handle.includes("e")) x1 = px;
          if (d.handle.includes("n")) y0 = py;
          if (d.handle.includes("s")) y1 = py;
          setRect({ x0, y0, x1, y1 });
        }
        return;
      }
      // 非拖拽:悬停位置给光标反馈
      setRect((current) => {
        if (!current) {
          setCursor("default");
          return current;
        }
        const x0 = Math.min(current.x0, current.x1);
        const x1 = Math.max(current.x0, current.x1);
        const y0 = Math.min(current.y0, current.y1);
        const y1 = Math.max(current.y0, current.y1);
        const near = (v: number, edge: number) => Math.abs(v - edge) <= HANDLE_HIT;
        const inX = px >= x0 && px <= x1;
        const inY = py >= y0 && py <= y1;
        const onEdge =
          (near(px, x0) && near(py, y0)) ||
          (near(px, x1) && near(py, y0)) ||
          (near(px, x1) && near(py, y1)) ||
          (near(px, x0) && near(py, y1))
            ? "corner"
            : (near(py, y0) && inX) || (near(py, y1) && inX) || (near(px, x0) && inY) || (near(px, x1) && inY)
              ? "edge"
              : "";
        setCursor(
          onEdge === "corner"
            ? "nwse-resize"
            : onEdge === "edge"
              ? "move"
              : inX && inY
                ? "move"
                : "crosshair",
        );
        return current;
      });
    },
    [clampPan],
  );

  const onPointerUp = useCallback(() => {
    dragRef.current = null;
    panDragRef.current = null;
    setDragging(false);
    setCursor(panMode ? "grab" : "default");
    setRect((r) => {
      if (r && Math.abs(r.x1 - r.x0) < 6 && Math.abs(r.y1 - r.y0) < 6) return null; // 误触清空
      return r;
    });
  }, [panMode]);

  // 鼠标滚轮缩放（2026-12-02）：放大试卷才能看清并框选；此前只有按钮，
  // 学生很容易忽略百分比、拖不动框。以中心为 pivot 缩放，与 ZoomIn/Out
  // 按钮同纪律，避免带平移导致归一化 bbox 参照系漂移。
  // React 的合成 onWheel 是 passive 监听，preventDefault 不生效；这里用
  // 原生 listener + { passive: false } 才能在缩放时阻止页面跟着滚动。
  useEffect(() => {
    const frame = frameRef.current;
    if (!frame) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const delta = event.deltaY;
      if (!delta) return;
      const factor = delta < 0 ? 1.12 : 1 / 1.12;
      setZoom((z) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, z * factor)));
    };
    frame.addEventListener("wheel", onWheel, { passive: false });
    return () => frame.removeEventListener("wheel", onWheel);
  }, []);

  const confirm = useCallback(
    async (wholePage: boolean) => {
      const box = wholePage ? null : normBox();
      if (!box) {
        setRect(null);
        onConfirm(null, null);
        return;
      }
      const cropped = await cropPreview();
      // 读题/返回后不能还留着上一题的黄框。
      setRect(null);
      setZoom(1);
      panRef.current = { x: 0, y: 0 };
      setPan({ x: 0, y: 0 });
      setPanMode(false);
      onConfirm(box, cropped);
    },
    [cropPreview, normBox, onConfirm],
  );

  // src 变化时的复位由父组件用 key={shot.id} 重挂载实现(React 19 禁止 effect 内 setState)

  // 覆盖层与手柄:内层坐标系(rect 先从 frame 坐标换算进来)
  const innerRect = (() => {
    if (!rect || !content) return null;
    const a = toInner(Math.min(rect.x0, rect.x1), Math.min(rect.y0, rect.y1));
    const b = toInner(Math.max(rect.x0, rect.x1), Math.max(rect.y0, rect.y1));
    return {
      x: Math.min(a.ix, b.ix),
      y: Math.min(a.iy, b.iy),
      w: Math.abs(b.ix - a.ix),
      h: Math.abs(b.iy - a.iy),
    };
  })();

  const pct = (v: number, base: number) => `${(v / (base || 1)) * 100}%`;

  return (
    <div className={`flex w-full flex-col gap-2 ${fill ? "h-full min-h-0" : ""}`}>
      <div
        ref={frameRef}
        className={`relative flex w-full items-center justify-center overflow-hidden rounded-xl border border-[var(--border)] bg-black/85 ${
          fill
            ? "min-h-[280px] flex-1"
            : compact
              ? "h-[min(44vh,520px)]"
              : "h-[min(64vh,640px)]"
        }`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        style={{
          touchAction: "none",
          cursor:
            panMode && zoom > 1.001
              ? dragging
                ? "grabbing"
                : "grab"
              : cursor,
        }}
      >
        {/* 内容盒内层:图与覆盖层同矩形(归一化 bbox 的参照系) */}
        {content && natural ? (
          <div
            className="absolute"
            style={{
              left: content.cx0,
              top: content.cy0,
              width: content.cw,
              height: content.ch,
              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
              transformOrigin: "center",
            }}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={src}
              alt={alt}
              className="block h-full w-full select-none"
              draggable={false}
              onLoad={(e) => {
                const im = e.currentTarget;
                setNatural({ w: im.naturalWidth, h: im.naturalHeight });
              }}
            />
            {innerRect ? (
              <>
                <div
                  className="pointer-events-none absolute border-2 border-amber-400 bg-amber-400/15"
                  style={{
                    left: pct(innerRect.x, content.cw),
                    top: pct(innerRect.y, content.ch),
                    width: pct(innerRect.w, content.cw),
                    height: pct(innerRect.h, content.ch),
                  }}
                />
                {/* 8 个调整手柄:纯视觉,命中判定统一在框的 pointerdown 里做 */}
                {HANDLES.map((h) => {
                  const cx =
                    h.includes("w") ? innerRect.x : h.includes("e") ? innerRect.x + innerRect.w : innerRect.x + innerRect.w / 2;
                  const cy =
                    h.includes("n") ? innerRect.y : h.includes("s") ? innerRect.y + innerRect.h : innerRect.y + innerRect.h / 2;
                  return (
                    <span
                      key={h}
                      className="pointer-events-none absolute h-2.5 w-2.5 rounded-sm border border-amber-500 bg-white"
                      style={{
                        left: pct(cx, content.cw),
                        top: pct(cy, content.ch),
                        transform: "translate(-50%, -50%)",
                      }}
                    />
                  );
                })}
              </>
            ) : null}
          </div>
        ) : (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={src}
            alt={alt}
            className="max-h-full max-w-full object-contain"
            draggable={false}
            onLoad={(e) => {
              const im = e.currentTarget;
              setNatural({ w: im.naturalWidth, h: im.naturalHeight });
            }}
          />
        )}
        {!rect && !dragging ? (
          <span className="pointer-events-none absolute bottom-3 left-1/2 -translate-x-1/2 rounded-lg bg-black/60 px-2.5 py-1 text-[12px] text-white/85">
            {zoom > 1.001
              ? panMode
                ? t("Drag to move the enlarged page")
                : t("Zoomed in — switch to Pan image to reach the edges")
              : t("Drag a box around one problem — drag inside to move, handles to resize")}
          </span>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setZoom((z) => Math.max(MIN_ZOOM, z * 0.85))}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
          aria-label={t("Zoom out")}
        >
          <ZoomOut size={15} strokeWidth={1.9} />
        </button>
        <span className="min-w-[3.2em] text-center text-[12.5px] text-[var(--muted-foreground)]">
          {Math.round(zoom * 100)}%
        </span>
        <button
          type="button"
          onClick={() => setZoom((z) => Math.min(MAX_ZOOM, z * 1.15))}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
          aria-label={t("Zoom in")}
        >
          <ZoomIn size={15} strokeWidth={1.9} />
        </button>
        <button
          type="button"
          onClick={() =>
            setPanMode((v) => {
              const next = !v;
              setCursor(next ? "grab" : "default");
              return next;
            })
          }
          disabled={zoom <= 1.001}
          aria-pressed={panMode}
          className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[12.5px] transition-colors disabled:opacity-40 ${
            panMode
              ? "border-[var(--primary)] bg-[var(--primary)]/10 text-[var(--primary)]"
              : "border-[var(--border)] text-[var(--muted-foreground)] hover:bg-[var(--muted)]/55"
          }`}
        >
          <Hand size={14} strokeWidth={1.9} />
          {panMode ? t("Select area") : t("Pan image")}
        </button>
        <button
          type="button"
          onClick={() => {
            setZoom(1);
            panRef.current = { x: 0, y: 0 };
            setPan({ x: 0, y: 0 });
            setPanMode(false);
            setCursor("default");
          }}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-2.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
        >
          <Maximize2 size={14} strokeWidth={1.9} />
          {t("Fit to window")}
        </button>
        {rect ? (
          <button
            type="button"
            onClick={() => setRect(null)}
            className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] px-2.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
          >
            {t("Clear selection")}
          </button>
        ) : null}
        <span className="flex-1" />
        {hideWhole ? null : (
          <button
            type="button"
            onClick={() => void confirm(true)}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] transition-colors hover:bg-[var(--muted)]/55"
          >
            {wholeLabel ?? t("Read whole page")}
          </button>
        )}
        <button
          type="button"
          onClick={() => void confirm(false)}
          disabled={!rect || !normBox()}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 text-[13px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-40"
        >
          <Scan size={14} strokeWidth={2} />
          {confirmLabel ?? t("Read selected problem")}
        </button>
      </div>
    </div>
  );
}
