"use client";
/**
 * 原卷画布手写层（2026-11-20）。
 *
 * 归一化坐标 0–1000，覆盖在页面图片上；支持红笔、荧光笔、橡皮。
 * 笔画由页面组件保存（localStorage），这里只负责采样和渲染。
 */

import { useRef, useState } from "react";

export type AnnotationTool = "pen" | "highlight" | "eraser";

export interface AnnotationPoint {
  x: number;
  y: number;
}

export interface AnnotationStroke {
  id: string;
  tool: "pen" | "highlight";
  color: string;
  width: number;
  points: AnnotationPoint[];
}

function newId(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

function pointOf(event: React.PointerEvent<SVGSVGElement>): AnnotationPoint {
  const rect = event.currentTarget.getBoundingClientRect();
  const x = ((event.clientX - rect.left) / Math.max(1, rect.width)) * 1000;
  const y = ((event.clientY - rect.top) / Math.max(1, rect.height)) * 1000;
  return { x: Math.round(x), y: Math.round(y) };
}

function hitStroke(stroke: AnnotationStroke, point: AnnotationPoint): boolean {
  return stroke.points.some(
    (p) => Math.abs(p.x - point.x) <= 10 && Math.abs(p.y - point.y) <= 10,
  );
}

export function CanvasAnnotationLayer({
  strokes,
  tool,
  onChange,
  scale = 1,
}: {
  strokes: AnnotationStroke[];
  tool: AnnotationTool | null;
  onChange: (next: AnnotationStroke[]) => void;
  /** 页面缩放：笔画宽度跟随缩放，但仍保持横竖一致。 */
  scale?: number;
}) {
  const [draft, setDraft] = useState<AnnotationStroke | null>(null);
  const draftRef = useRef<AnnotationStroke | null>(null);

  const commitDraft = () => {
    const value = draftRef.current;
    draftRef.current = null;
    setDraft(null);
    if (value && value.points.length > 1) {
      onChange([...strokes, value]);
    }
  };

  return (
    <svg
      className="absolute inset-0 h-full w-full"
      viewBox="0 0 1000 1000"
      preserveAspectRatio="none"
      style={{
        pointerEvents: tool ? "auto" : "none",
        touchAction: "none",
        cursor: tool === "eraser" ? "not-allowed" : "crosshair",
        zIndex: 5,
      }}
      data-no-pan
      onPointerDown={(event) => {
        if (!tool) return;
        event.stopPropagation();
        event.preventDefault();
        const point = pointOf(event);
        if (tool === "eraser") {
          onChange(strokes.filter((stroke) => !hitStroke(stroke, point)));
          return;
        }
        event.currentTarget.setPointerCapture(event.pointerId);
        const stroke: AnnotationStroke = {
          id: newId(),
          tool,
          color: tool === "highlight" ? "#f4c542" : "#c53a2c",
          width: tool === "highlight" ? 22 : 4,
          points: [point],
        };
        draftRef.current = stroke;
        setDraft(stroke);
      }}
      onPointerMove={(event) => {
        if (!draftRef.current) return;
        event.stopPropagation();
        const point = pointOf(event);
        const current = draftRef.current;
        const last = current.points[current.points.length - 1];
        if (Math.abs(last.x - point.x) + Math.abs(last.y - point.y) < 3) return;
        const next = { ...current, points: [...current.points, point] };
        draftRef.current = next;
        setDraft(next);
      }}
      onPointerUp={(event) => {
        if (!draftRef.current) return;
        event.stopPropagation();
        commitDraft();
      }}
      onPointerLeave={() => {
        if (draftRef.current) commitDraft();
      }}
    >
      {[...strokes, ...(draft ? [draft] : [])].map((stroke) => (
        <polyline
          key={stroke.id}
          points={stroke.points.map((p) => `${p.x},${p.y}`).join(" ")}
          fill="none"
          stroke={stroke.color}
          strokeWidth={stroke.width * scale}
          vectorEffect="non-scaling-stroke"
          strokeLinecap="round"
          strokeLinejoin="round"
          opacity={stroke.tool === "highlight" ? 0.35 : 0.9}
          style={stroke.tool === "highlight" ? { mixBlendMode: "multiply" } : undefined}
        />
      ))}
    </svg>
  );
}
