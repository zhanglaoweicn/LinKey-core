"use client";
/**
 * 手动拉正（透视校正）——2026-11-26。
 *
 * 自动检测在两种情况下会失效：纸边被取景框切掉、纸和桌面颜色太接近。
 * 这时让用户拖四个角，按这四个点做透视变换，比"重拍一张"现实。
 *
 * 坐标一律存百分比（0–100），和图片显示尺寸解耦；提交时再换算成原图像素。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, ScanLine } from "lucide-react";
import { correctPageImage, warpPageImage } from "@/lib/homework-api";

type Pt = { x: number; y: number };

const DEFAULT_CORNERS: Pt[] = [
  { x: 6, y: 6 },
  { x: 94, y: 6 },
  { x: 94, y: 94 },
  { x: 6, y: 94 },
];

const HANDLE_LABEL = ["左上", "右上", "右下", "左下"];

export default function PageDeskew({
  src,
  onApply,
}: {
  src: string;
  onApply: (dataUrl: string) => void;
}) {
  const imgRef = useRef<HTMLImageElement | null>(null);
  const [corners, setCorners] = useState<Pt[]>(DEFAULT_CORNERS);
  const [natural, setNatural] = useState({ w: 0, h: 0 });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const draggingRef = useRef<number | null>(null);

  useEffect(() => {
    setCorners(DEFAULT_CORNERS);
    setMessage("");
  }, [src]);

  const moveCorner = useCallback((index: number, clientX: number, clientY: number) => {
    const img = imgRef.current;
    if (!img) return;
    const rect = img.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const x = Math.max(0, Math.min(100, ((clientX - rect.left) / rect.width) * 100));
    const y = Math.max(0, Math.min(100, ((clientY - rect.top) / rect.height) * 100));
    setCorners((prev) => prev.map((p, i) => (i === index ? { x, y } : p)));
  }, []);

  const detect = useCallback(async () => {
    setBusy(true);
    setMessage("");
    try {
      const res = await correctPageImage(src);
      if (res.corners && res.corners.length === 4 && natural.w && natural.h) {
        setCorners(
          res.corners.map(([px, py]) => ({
            x: (px / natural.w) * 100,
            y: (py / natural.h) * 100,
          })),
        );
        setMessage("已找到纸边，可以拖动微调，再点「按四个角拉正」。");
      } else if (res.corrected) {
        setMessage("这张图是斜的但纸边被切掉了，请手动拖四个角。");
      } else {
        setMessage("没自动找到纸边，请手动把四个角拖到纸的四个角上。");
      }
    } finally {
      setBusy(false);
    }
  }, [natural.h, natural.w, src]);

  const apply = useCallback(async () => {
    if (!natural.w || !natural.h) return;
    setBusy(true);
    setMessage("");
    try {
      const px = corners.map((p) => [
        Math.round((p.x / 100) * natural.w),
        Math.round((p.y / 100) * natural.h),
      ]) as Array<[number, number]>;
      const res = await warpPageImage(src, px);
      if (res.corrected) {
        onApply(res.imageDataUrl);
      } else {
        setMessage("这四个角拉不正（可能顺序反了或角太小），请对角重新拖一下。");
      }
    } finally {
      setBusy(false);
    }
  }, [corners, natural.h, natural.w, onApply, src]);

  return (
    <div className="space-y-2.5">
      <div className="relative select-none overflow-hidden rounded-xl border border-[var(--lt-line)] bg-black">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          ref={imgRef}
          src={src}
          alt="待拉正的照片"
          draggable={false}
          onLoad={(e) =>
            setNatural({
              w: e.currentTarget.naturalWidth,
              h: e.currentTarget.naturalHeight,
            })
          }
          className="mx-auto block h-auto max-h-[52vh] w-auto max-w-full touch-none"
        />
        <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox="0 0 100 100" preserveAspectRatio="none">
          <polygon
            points={corners.map((p) => `${p.x},${p.y}`).join(" ")}
            fill="rgba(225,91,56,0.12)"
            stroke="rgba(255,255,255,0.85)"
            strokeWidth={0.4}
          />
        </svg>
        {corners.map((p, i) => (
          <button
            key={i}
            type="button"
            aria-label={`拖动${HANDLE_LABEL[i]}角`}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              draggingRef.current = i;
            }}
            onPointerMove={(e) => {
              if (draggingRef.current === i) moveCorner(i, e.clientX, e.clientY);
            }}
            onPointerUp={(e) => {
              e.currentTarget.releasePointerCapture(e.pointerId);
              draggingRef.current = null;
            }}
            onPointerCancel={() => {
              draggingRef.current = null;
            }}
            style={{ left: `${p.x}%`, top: `${p.y}%` }}
            className="absolute z-10 grid h-7 w-7 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border-2 border-white bg-[var(--lt-coral)] text-[9px] font-bold text-white shadow-lg"
          >
            {i + 1}
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() => void detect()}
          className="lt-btn lt-btn-soft lt-btn-sm disabled:opacity-45"
        >
          {busy ? <Loader2 size={13} className="animate-spin" /> : <ScanLine size={13} />}
          自动找纸边
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => void apply()}
          className="lt-btn lt-btn-primary lt-btn-sm disabled:opacity-45"
        >
          {busy ? <Loader2 size={13} className="animate-spin" /> : null}
          按四个角拉正
        </button>
        <span className="text-[11px] text-[var(--lt-muted)]">
          把 1–4 号圆点拖到卷子的四个角，顺序是左上 → 右上 → 右下 → 左下。
        </span>
      </div>

      {message ? (
        <p className="rounded-xl bg-[rgba(47,138,119,0.08)] px-3 py-2 text-[11.5px] leading-relaxed text-[var(--lt-teal)]">
          {message}
        </p>
      ) : null}
    </div>
  );
}
