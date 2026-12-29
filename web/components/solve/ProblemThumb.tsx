"use client";
/**
 * 题图缩略图（2026-12-07）。
 *
 * 读题文字经常被 OCR 切碎（“yog (3x 2)域是()”），只靠文字用户无法判断
 * 自己选的是哪道题。这里用原图 + bbox 在浏览器里裁一张保持比例的小图，
 * 粘贴弹窗和相机读题结果共用。
 */

import { useEffect, useState } from "react";
import { bbox1000 } from "@/lib/bbox";

// bbox 归一化收拢到 lib/bbox（2026-12-09）：按分量判栅格/归一化单位。

export default function ProblemThumb({
  image,
  bbox,
  className = "",
}: {
  image: string;
  bbox?: number[] | null;
  className?: string;
}) {
  const valid = Boolean(bbox1000(bbox));
  const [thumb, setThumb] = useState("");

  useEffect(() => {
    if (!valid) return;
    const v = bbox1000(bbox);
    if (!v) return;
    let cancelled = false;
    const img = new Image();
    img.onload = () => {
      if (cancelled) return;
      const width = 120;
      const height = 90;
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      const sx = (v[0] / 1000) * img.naturalWidth;
      const sy = (v[1] / 1000) * img.naturalHeight;
      const sw = Math.max(1, (v[2] / 1000) * img.naturalWidth);
      const sh = Math.max(1, (v[3] / 1000) * img.naturalHeight);
      const scale = Math.min(width / sw, height / sh);
      const dw = Math.max(1, sw * scale);
      const dh = Math.max(1, sh * scale);
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, width, height);
      ctx.drawImage(img, sx, sy, sw, sh, (width - dw) / 2, (height - dh) / 2, dw, dh);
      setThumb(canvas.toDataURL("image/jpeg", 0.82));
    };
    img.onerror = () => {
      if (!cancelled) setThumb("");
    };
    img.src = image;
    return () => {
      cancelled = true;
      img.onload = null;
      img.onerror = null;
    };
  }, [bbox, image, valid]);

  return (
    <span className={`relative block overflow-hidden rounded-md border border-[var(--border)] bg-white ${className}`}>
      {valid && thumb ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={thumb} alt="" draggable={false} className="h-full w-full object-contain" />
      ) : null}
    </span>
  );
}
