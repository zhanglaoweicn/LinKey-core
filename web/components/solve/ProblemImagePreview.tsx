"use client";
/**
 * 题目图片放大预览（2026-12-08）。
 *
 * 读题结果里的缩略图只有 56×80，看不清图上标注的元件/坐标/化学式。
 * 点缩略图后按原 bbox 重新裁一张大图（默认长边 1800），铺满弹窗；
 * 再点一次可在「适应窗口 / 原尺寸」之间切换，原尺寸时容器可滚动。
 */

import { useEffect, useState } from "react";
import { Loader2, Maximize2, Minimize2, X } from "lucide-react";

import { cropProblemImage } from "@/lib/problem-crop";

export default function ProblemImagePreview({
  image,
  bbox,
  figureBBox,
  exact = false,
  label,
  onClose,
}: {
  image: string;
  bbox?: number[] | null;
  figureBBox?: number[] | null;
  exact?: boolean;
  label: string;
  onClose: () => void;
}) {
  const [url, setUrl] = useState("");
  const [actualSize, setActualSize] = useState(false);
  const bboxKey = bbox ? bbox.join(",") : "";
  const figureKey = figureBBox ? figureBBox.join(",") : "";

  useEffect(() => {
    let alive = true;
    setUrl("");
    void cropProblemImage(image, bbox, 1800, figureBBox, exact ? 0 : undefined).then((next) => {
      if (alive) setUrl(next);
    });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [image, bboxKey, figureKey, exact]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-[150] flex items-center justify-center bg-black/80 p-3"
      role="dialog"
      aria-modal="true"
      aria-label={`${label} 图片预览`}
      onClick={onClose}
    >
      <div
        className="relative flex max-h-[94vh] w-full max-w-[min(1180px,96vw)] flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--popover)] shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-4 py-2.5">
          <span className="text-[13.5px] font-medium">{label} · 原题图</span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setActualSize((v) => !v)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-2.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
            >
              {actualSize ? <Minimize2 size={13} /> : <Maximize2 size={13} />}
              {actualSize ? "适应窗口" : "原尺寸"}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
              aria-label="关闭预览"
            >
              <X size={16} strokeWidth={2} />
            </button>
          </div>
        </div>
        {actualSize ? (
          <div className="min-h-0 flex-1 overflow-auto bg-[#f6f4ef] p-3">
            {url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={url}
                alt={`${label} 原题图`}
                className="max-w-none cursor-zoom-out"
                onClick={() => setActualSize(false)}
              />
            ) : (
              <div className="flex h-[60vh] items-center justify-center text-[var(--muted-foreground)]">
                <Loader2 size={18} className="animate-spin" />
              </div>
            )}
          </div>
        ) : (
          <div className="flex min-h-0 flex-1 items-center justify-center bg-[#f6f4ef] p-3">
            {url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={url}
                alt={`${label} 原题图`}
                className="max-h-[80vh] max-w-full cursor-zoom-in object-contain"
                onClick={() => setActualSize(true)}
              />
            ) : (
              <div className="flex h-[60vh] items-center justify-center text-[var(--muted-foreground)]">
                <Loader2 size={18} className="animate-spin" />
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
