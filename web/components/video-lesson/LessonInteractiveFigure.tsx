"use client";
/**
 * 做实验（课件内嵌的离线交互实验）。
 *
 * 实验是独立离线 HTML：操作 → 观察 → 解释（Teachable Figures 试点页支持先预测）。
 * iframe 只用 allow-scripts + allow-forms（不授予 same-origin），并由后端 CSP 禁止联网，
 * 生成/内置的实验都不能读写 LinKey 页面或访问本地桌面 API。
 */

import { useState } from "react";
import Link from "next/link";
import { ChevronDown, ChevronUp, FlaskConical, RotateCcw } from "lucide-react";
import { apiUrl } from "@/lib/api";

export interface InteractiveFigureData {
  id: string;
  title: string;
  subject?: string;
  grade?: string;
  description?: string;
  model?: string;
  controls?: string[];
  license?: string;
  source_url?: string;
  attribution?: string;
  html_url: string;
}

export default function LessonInteractiveFigure({
  figure,
  className = "mt-4",
}: {
  figure?: InteractiveFigureData | null;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  if (!figure?.id || !figure.html_url) return null;
  const controls = (figure.controls ?? []).filter(Boolean).slice(0, 5);
  return (
    <section
      className={`${className} rounded-2xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-4`}
      data-testid="lesson-interactive-figure"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-[11px] font-semibold tracking-[0.12em] text-[var(--lt-teal)]">
            <FlaskConical size={13} /> 做实验 · 动手操作，看见原理
          </p>
          <h2 className="mt-1 text-[14px] font-semibold text-[var(--lt-ink)]">
            {figure.title}
          </h2>
          {figure.description ? (
            <p className="mt-1 max-w-[70ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
              {figure.description}
            </p>
          ) : null}
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
          <Link
            href={`/tutor/experiments/${encodeURIComponent(figure.id)}`}
            className="inline-flex items-center gap-1 rounded-xl px-2 py-1.5 text-[12px] font-medium text-[var(--lt-teal)] transition-colors hover:bg-[rgba(47,143,131,0.08)]"
          >
            在「做实验」中打开 →
          </Link>
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-[var(--lt-line)] px-3 py-1.5 text-[12px] font-medium text-[var(--lt-ink-2)] transition-colors hover:border-[var(--lt-teal)]/50 hover:text-[var(--lt-teal)]"
          >
            {open ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
            {open ? "收起实验" : "做实验"}
          </button>
        </div>
      </div>

      {controls.length > 0 ? (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--lt-muted)]">
          <span className="inline-flex items-center gap-1 font-medium">
            <RotateCcw size={11} /> 可操作
          </span>
          {controls.map((item) => (
            <span
              key={item}
              className="rounded-full border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-2 py-0.5"
            >
              {item}
            </span>
          ))}
        </div>
      ) : null}

      {open ? (
        <div className="mt-3">
          <iframe
            src={apiUrl(figure.html_url)}
            title={figure.title}
            sandbox="allow-scripts allow-forms"
            loading="lazy"
            className="h-[640px] w-full rounded-xl border border-[var(--lt-line)] bg-white"
          />
          <p className="mt-2 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
            实验为离线教学模型，只用于课堂探究；模型假设与适用范围以页面内说明为准。
            {figure.attribution ? ` · ${figure.attribution}` : ""}
          </p>
        </div>
      ) : null}
    </section>
  );
}
