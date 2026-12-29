"use client";

/**
 * 课件长图导出：把标题 / 题干 / 章节大纲 / 讲解边界做成一张可保存的竖版长图。
 *
 * 复用现有 html2canvas 依赖（不新增包），在离屏 DOM 上渲染后下载 PNG；
 * 长图底部固定带「内容均为 AI 生成」标识，便于家长/同学转发时保留来源说明。
 */

import { useCallback, useRef, useState } from "react";
import { Download, Loader2 } from "lucide-react";

export interface LongImageLesson {
  title: string;
  question?: string;
  summary?: string;
  subject?: string;
  duration_s?: number;
  model_limits?: string[];
  chapters?: Array<{ index: number; title: string; start_s?: number }>;
}

function fmtSec(seconds?: number): string {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function safeFilename(title: string): string {
  const cleaned = String(title || "课件")
    .replace(/[\s\\/:*?"<>|]+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 48);
  return cleaned || "lesson";
}

export default function LessonLongImageExport({
  lesson,
  chapters,
}: {
  lesson: LongImageLesson;
  chapters: Array<{ index: number; title: string; start_s?: number }>;
}) {
  const cardRef = useRef<HTMLDivElement | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const exportImage = useCallback(async () => {
    if (busy || !cardRef.current) return;
    setBusy(true);
    setError("");
    try {
      const { default: html2canvas } = await import("html2canvas");
      const canvas = await html2canvas(cardRef.current, {
        scale: 2,
        backgroundColor: "#fdfcf9",
        useCORS: true,
        logging: false,
      });
      const url = canvas.toDataURL("image/png");
      const link = document.createElement("a");
      link.href = url;
      link.download = `${safeFilename(lesson.title)}-长图.png`;
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (err) {
      setError(err instanceof Error ? `导出失败：${err.message}` : "导出失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }, [busy, lesson.title]);

  return (
    <div>
      <button
        type="button"
        onClick={() => void exportImage()}
        disabled={busy}
        className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11.5px] text-[var(--lt-muted)] transition-colors hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)] disabled:opacity-50"
      >
        {busy ? <Loader2 size={12} className="animate-spin" /> : <Download size={12} />}
        {busy ? "生成长图…" : "导出长图"}
      </button>
      {error ? (
        <span role="alert" className="ml-2 text-[10.5px] text-red-600">
          {error}
        </span>
      ) : null}

      {/* 离屏长图卡片：宽度固定 720，导出时按 2x 采样；不可见但不 display:none。 */}
      <div
        aria-hidden="true"
        style={{
          position: "fixed",
          left: -10000,
          top: 0,
          width: 720,
          pointerEvents: "none",
          opacity: 0.01,
        }}
      >
        <div
          ref={cardRef}
          style={{
            width: 720,
            padding: "48px 44px 40px",
            background: "#fdfcf9",
            color: "#1c1816",
            fontFamily:
              '"Geist", "PingFang SC", "Microsoft YaHei", "Noto Sans SC", system-ui, sans-serif',
            boxSizing: "border-box",
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              fontSize: 13,
              letterSpacing: "0.16em",
              color: "#b0501e",
              fontWeight: 600,
              textTransform: "uppercase",
            }}
          >
            <span>LinKey · 视频讲解</span>
            <span style={{ letterSpacing: 0, fontWeight: 400, color: "#8a857e" }}>
              {[lesson.subject, lesson.duration_s ? `约 ${Math.max(1, Math.round(lesson.duration_s / 60))} 分钟` : ""]
                .filter(Boolean)
                .join(" · ")}
            </span>
          </div>

          <h1
            style={{
              margin: "22px 0 0",
              fontFamily: '"Lora", "Songti SC", serif',
              fontSize: 40,
              lineHeight: 1.25,
              fontWeight: 600,
            }}
          >
            {lesson.title || "未命名课件"}
          </h1>

          {lesson.question ? (
            <div
              style={{
                marginTop: 22,
                padding: "16px 18px",
                borderRadius: 14,
                background: "#f5f2ea",
                fontSize: 17,
                lineHeight: 1.7,
                whiteSpace: "pre-wrap",
              }}
            >
              <div style={{ fontSize: 11, fontWeight: 600, color: "#8a857e", marginBottom: 6 }}>
                题目
              </div>
              {lesson.question}
            </div>
          ) : null}

          {lesson.summary ? (
            <p style={{ marginTop: 18, fontSize: 15, lineHeight: 1.75, color: "#3b3430" }}>
              {lesson.summary}
            </p>
          ) : null}

          {chapters.length ? (
            <div style={{ marginTop: 26 }}>
              <div style={{ fontSize: 11, fontWeight: 600, letterSpacing: "0.12em", color: "#8a857e" }}>
                讲解步骤
              </div>
              <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 8 }}>
                {chapters.map((chapter) => (
                  <div
                    key={chapter.index}
                    style={{
                      display: "flex",
                      gap: 12,
                      alignItems: "baseline",
                      padding: "10px 12px",
                      borderRadius: 10,
                      border: "1px solid #e6decc",
                      background: "#ffffff",
                    }}
                  >
                    <span
                      style={{
                        flex: "none",
                        width: 22,
                        height: 22,
                        borderRadius: 11,
                        background: "rgba(225,91,56,0.12)",
                        color: "#b0501e",
                        fontSize: 12,
                        fontWeight: 600,
                        display: "inline-flex",
                        alignItems: "center",
                        justifyContent: "center",
                      }}
                    >
                      {chapter.index}
                    </span>
                    <span style={{ flex: 1, fontSize: 15, lineHeight: 1.55 }}>{chapter.title}</span>
                    <span style={{ flex: "none", fontSize: 12, color: "#8a857e" }}>
                      {fmtSec(chapter.start_s)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          {lesson.model_limits?.length ? (
            <div style={{ marginTop: 24, fontSize: 12.5, lineHeight: 1.7, color: "#6d645a" }}>
              <b style={{ color: "#3b3430" }}>本题做了哪些简化</b>
              <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                {lesson.model_limits.slice(0, 3).map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <div
            style={{
              marginTop: 34,
              paddingTop: 14,
              borderTop: "1px solid #e6decc",
              display: "flex",
              justifyContent: "space-between",
              fontSize: 11.5,
              color: "#8a857e",
            }}
          >
            <span>内容均为 AI 生成 · 仅作学习参考</span>
            <span>LinKey</span>
          </div>
        </div>
      </div>
    </div>
  );
}
