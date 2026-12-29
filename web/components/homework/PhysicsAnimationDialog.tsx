"use client";
/**
 * PhysicsAnimationDialog —— 把一道物理题的解答生成 HTML 过程动画。
 * 底部翻页：第1小问动画 → 第1小问解析 → 第2小问动画 → ……
 */
import { useEffect, useState } from "react";
import { Loader2, Play, X } from "lucide-react";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { generatePhysicsAnimation } from "@/lib/homework-api";

export default function PhysicsAnimationDialog({
  open,
  initialQuestion,
  initialSolution,
  subject = "physics",
  title,
  onClose,
}: {
  open: boolean;
  initialQuestion: string;
  initialSolution: string;
  subject?: string;
  title?: string;
  onClose: () => void;
}) {
  const [question, setQuestion] = useState(initialQuestion);
  const [solution, setSolution] = useState(initialSolution);
  const [html, setHtml] = useState("");
  const [pages, setPages] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setQuestion(initialQuestion);
    setSolution(initialSolution);
    setHtml("");
    setPages(0);
    setError("");
  }, [open, initialQuestion, initialSolution]);

  if (!open) return null;

  const generate = async () => {
    if (!solution.trim() || loading) {
      setError("请先填写或粘贴完整解答，再生成动画。");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const res = await generatePhysicsAnimation({
        question_text: question.trim(),
        solution_text: solution.trim(),
        subject,
        title: title || "物理过程动画解析",
      });
      if (!res.ok || !res.html) {
        setError(res.error || "动画生成失败，请稍后重试。");
        return;
      }
      setHtml(res.html);
      setPages(res.pages || 0);
    } catch {
      setError("生成动画失败，请稍后重试。");
    } finally {
      setLoading(false);
    }
  };

  const download = () => {
    if (!html) return;
    const blob = new Blob([html], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "物理过程动画解析.html";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div
      className="fixed inset-0 z-[120] flex items-center justify-center bg-black/45 p-4"
      onClick={onClose}
    >
      <div
        className="lt-card flex max-h-[92vh] w-full max-w-[980px] flex-col overflow-hidden p-0"
        role="dialog"
        aria-modal="true"
        aria-label="物理过程动画解析"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-[var(--lt-line)] px-4 py-3">
          <Play size={15} className="text-[var(--lt-coral)]" />
          <div className="min-w-0 flex-1">
            <div className="text-[13.5px] font-semibold">物理过程动画解析</div>
            <div className="mt-0.5 text-[10.5px] text-[var(--lt-muted)]">
              按小问交替展示「动画 → 解析」，底部可翻页；先看过程，再对推导。
            </div>
          </div>
          <button type="button" onClick={onClose} aria-label="关闭" className="grid h-8 w-8 place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]">
            <X size={16} />
          </button>
        </div>

        <div className="lt-scroll min-h-0 flex-1 overflow-y-auto p-4">
          {!html ? (
            <div className="space-y-3">
              <div>
                <label htmlFor="physics-anim-question" className="text-[11px] font-medium text-[var(--lt-muted)]">题目</label>
                <textarea data-voice="off"
                  id="physics-anim-question"
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  className="mt-1 min-h-[72px] w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12.5px] outline-none focus:border-[var(--lt-coral)]/50"
                  placeholder="题干（可选）"
                />
                <TutorInputAssist
                  className="mt-1.5"
                  compact
                  disabled={loading}
                  onText={(text) => setQuestion((prev) => `${prev}${prev ? "\n" : ""}${text}`)}
                />
              </div>
              <div>
                <label htmlFor="physics-anim-solution" className="text-[11px] font-medium text-[var(--lt-muted)]">解答过程（按 (1)/(2)/第1问 分小问）</label>
                <textarea data-voice="off"
                  id="physics-anim-solution"
                  value={solution}
                  onChange={(event) => setSolution(event.target.value)}
                  className="mt-1 min-h-[180px] w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12.5px] leading-relaxed outline-none focus:border-[var(--lt-coral)]/50"
                  placeholder={"(1) 物体先做匀加速直线运动……\n(2) 撤去拉力后做匀减速运动……"}
                />
                <TutorInputAssist
                  className="mt-1.5"
                  compact
                  disabled={loading}
                  onText={(text) => setSolution((prev) => `${prev}${prev ? "\n" : ""}${text}`)}
                />
              </div>
              {error ? (
                <p className="rounded-lg border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">{error}</p>
              ) : null}
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => void generate()}
                  disabled={loading}
                  className="lt-btn lt-btn-primary lt-btn-sm"
                >
                  {loading ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />}
                  {loading ? "生成中…" : "生成动画解析"}
                </button>
              </div>
            </div>
          ) : (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--lt-muted)]">
                <span>共 {pages} 页 · 底部导航翻页</span>
                <div className="flex gap-2">
                  <button type="button" onClick={() => setHtml("")} className="lt-btn lt-btn-soft lt-btn-sm">修改解答</button>
                  <button type="button" onClick={download} className="lt-btn lt-btn-soft lt-btn-sm">下载 HTML</button>
                </div>
              </div>
              <iframe
                title="物理过程动画解析"
                srcDoc={html}
                sandbox="allow-scripts"
                className="h-[68vh] min-h-[420px] w-full rounded-xl border border-[var(--lt-line)] bg-white"
              />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
