"use client";
/**
 * 「新增实验」弹窗：把一份离线交互 HTML + 教学元数据保存到本机。
 *
 * 用户不需要改代码或 manifest：填写名称/学科/说明，选择或粘贴 HTML 即可。
 * 后端会把文件写到用户数据目录（不覆盖随包内置实验）并立即出现在目录里。
 */

import { useRef, useState } from "react";
import { FileUp, FlaskConical, Loader2, Wand2, X } from "lucide-react";
import { createExperiment, type ExperimentMeta } from "@/lib/experiments-api";
import { EXPERIMENT_HTML_TEMPLATE } from "@/lib/experiment-template";

const SUBJECTS: Array<[string, string]> = [
  ["physics", "物理"],
  ["math", "数学"],
  ["chemistry", "化学"],
  ["biology", "生物"],
  ["geography", "地理"],
];

const GRADES: Array<[string, string]> = [
  ["初中", "初中"],
  ["高中", "高中"],
  ["初中-高中", "初中-高中"],
  ["跨学段", "跨学段"],
];

function splitList(value: string): string[] {
  return value
    .split(/[\n,，、;；]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

export default function ExperimentCreateDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (experiment: ExperimentMeta) => void;
}) {
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("physics");
  const [grade, setGrade] = useState("初中");
  const [description, setDescription] = useState("");
  const [objectives, setObjectives] = useState("");
  const [controls, setControls] = useState("");
  const [readouts, setReadouts] = useState("");
  const [misconceptions, setMisconceptions] = useState("");
  const [keywords, setKeywords] = useState("");
  const [html, setHtml] = useState("");
  const [fileName, setFileName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  if (!open) return null;

  const resetForm = () => {
    setTitle("");
    setSubject("physics");
    setGrade("初中");
    setDescription("");
    setObjectives("");
    setControls("");
    setReadouts("");
    setMisconceptions("");
    setKeywords("");
    setHtml("");
    setFileName("");
    setError("");
  };

  const close = () => {
    if (busy) return;
    resetForm();
    onClose();
  };

  const readFile = async (file: File | null) => {
    if (!file) return;
    setError("");
    try {
      if (file.size > 2_500_000) {
        setError("HTML 文件不能超过 2.5 MB");
        return;
      }
      const text = await file.text();
      setHtml(text);
      setFileName(file.name);
      if (!title.trim()) {
        const baseName = file.name.replace(/\.html?$/i, "").trim();
        if (baseName) setTitle(baseName);
      }
    } catch {
      setError("读取 HTML 文件失败，请重试");
    }
  };

  const submit = async () => {
    setError("");
    if (!title.trim()) {
      setError("请先填写实验名称");
      return;
    }
    if (!html.trim()) {
      setError("请上传 HTML 文件，或点「填入示例模板」再修改");
      return;
    }
    setBusy(true);
    try {
      const result = await createExperiment({
        title: title.trim(),
        subject,
        grade,
        description: description.trim(),
        objectives: splitList(objectives),
        controls: splitList(controls),
        readouts: splitList(readouts),
        misconceptions: splitList(misconceptions),
        keywords: splitList(keywords),
        html,
      });
      onCreated(result.experiment);
      resetForm();
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "保存失败，请重试");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="lt-app lt-dialog-backdrop fixed inset-0 z-[90] flex items-center justify-center p-3 sm:p-5"
      role="presentation"
      onKeyDown={(event) => {
        if (event.key === "Escape") close();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="新增实验"
        className="lt-card flex max-h-[92vh] w-full max-w-[720px] flex-col overflow-hidden"
      >
        <div className="flex items-start gap-3 border-b border-[var(--lt-line)] px-5 py-4">
          <span className="grid h-9 w-9 flex-none place-items-center rounded-xl bg-[rgba(225,91,56,0.12)] text-[var(--lt-coral)]">
            <FlaskConical size={17} strokeWidth={1.9} />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-[16px] font-semibold text-[var(--lt-ink)]">新增实验</h2>
            <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-muted)]">
              上传一个可离线运行的交互 HTML，填写教学信息后保存到本机；不会覆盖内置实验。
            </p>
          </div>
          <button type="button" onClick={close} className="lt-btn lt-btn-ghost lt-btn-sm" aria-label="关闭">
            <X size={15} />
          </button>
        </div>

        <div className="lt-scroll min-h-0 flex-1 space-y-3 overflow-y-auto px-5 py-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-[12px] font-medium text-[var(--lt-ink-2)]">
              实验名称 <span className="text-[var(--lt-coral)]">*</span>
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                maxLength={120}
                placeholder="例如：弹簧伸长与拉力的关系"
                className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 text-[13px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
              />
            </label>
            <div className="grid grid-cols-2 gap-2">
              <label className="block text-[12px] font-medium text-[var(--lt-ink-2)]">
                学科 <span className="text-[var(--lt-coral)]">*</span>
                <select
                  value={subject}
                  onChange={(event) => setSubject(event.target.value)}
                  className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-2.5 text-[13px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
                >
                  {SUBJECTS.map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-[12px] font-medium text-[var(--lt-ink-2)]">
                年级
                <select
                  value={grade}
                  onChange={(event) => setGrade(event.target.value)}
                  className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-2.5 text-[13px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
                >
                  {GRADES.map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </div>

          <label className="block text-[12px] font-medium text-[var(--lt-ink-2)]">
            简介
            <textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              rows={2}
              placeholder="一句话说明这个实验让学生看到什么。"
              className="mt-1 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2 text-[13px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
            />
          </label>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-[12px] font-medium text-[var(--lt-ink-2)]">
              学习目标 <span className="text-[11px] font-normal text-[var(--lt-muted)]">（每行一条）</span>
              <textarea
                value={objectives}
                onChange={(event) => setObjectives(event.target.value)}
                rows={2}
                placeholder="说出拉力与伸长量的关系"
                className="mt-1 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2 text-[12.5px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
              />
            </label>
            <label className="block text-[12px] font-medium text-[var(--lt-ink-2)]">
              可调变量 / 操作项 <span className="text-[11px] font-normal text-[var(--lt-muted)]">（每行一条）</span>
              <textarea
                value={controls}
                onChange={(event) => setControls(event.target.value)}
                rows={2}
                placeholder={"拉力 F\n劲度系数 k"}
                className="mt-1 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2 text-[12.5px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
              />
            </label>
            <label className="block text-[12px] font-medium text-[var(--lt-ink-2)]">
              重点观察 / 读数 <span className="text-[11px] font-normal text-[var(--lt-muted)]">（每行一条）</span>
              <textarea
                value={readouts}
                onChange={(event) => setReadouts(event.target.value)}
                rows={2}
                placeholder={"弹簧伸长 Δx\n拉力 F"}
                className="mt-1 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2 text-[12.5px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
              />
            </label>
            <label className="block text-[12px] font-medium text-[var(--lt-ink-2)]">
              易错点 <span className="text-[11px] font-normal text-[var(--lt-muted)]">（每行一条）</span>
              <textarea
                value={misconceptions}
                onChange={(event) => setMisconceptions(event.target.value)}
                rows={2}
                placeholder="拉力越大，弹簧一定越长"
                className="mt-1 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2 text-[12.5px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
              />
            </label>
          </div>

          <label className="block text-[12px] font-medium text-[var(--lt-ink-2)]">
            搜索关键词 <span className="text-[11px] font-normal text-[var(--lt-muted)]">（逗号或换行分隔）</span>
            <input
              value={keywords}
              onChange={(event) => setKeywords(event.target.value)}
              placeholder="弹簧, 胡克定律, 伸长量"
              className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 text-[13px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
            />
          </label>

          <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[12px] font-medium text-[var(--lt-ink-2)]">
                实验 HTML <span className="text-[var(--lt-coral)]">*</span>
                {fileName ? (
                  <span className="ml-2 font-normal text-[var(--lt-muted)]">已读取：{fileName}</span>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  ref={fileRef}
                  type="file"
                  accept=".html,.htm,text/html"
                  className="hidden"
                  onChange={(event) => void readFile(event.target.files?.[0] ?? null)}
                />
                <button
                  type="button"
                  onClick={() => fileRef.current?.click()}
                  className="lt-btn lt-btn-soft lt-btn-sm"
                >
                  <FileUp size={13} /> 选择 HTML 文件
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setHtml(EXPERIMENT_HTML_TEMPLATE);
                    setFileName("示例模板.html");
                    setError("");
                  }}
                  className="lt-btn lt-btn-soft lt-btn-sm"
                >
                  <Wand2 size={13} /> 填入示例模板
                </button>
              </div>
            </div>
            <textarea
              value={html}
              onChange={(event) => {
                setHtml(event.target.value);
                setFileName("");
              }}
              rows={5}
              spellCheck={false}
              placeholder="选择 .html 文件，或点「填入示例模板」后直接修改。"
              className="mt-2 w-full rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 font-mono text-[11px] leading-relaxed text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
            />
            <p className="mt-1.5 text-[11px] leading-relaxed text-[var(--lt-muted)]">
              要求：单个离线 HTML（4 KB–2.5 MB），带 viewport meta，包含 <code>data-part=</code>、
              <code>data-zh=</code> 和 &lt;button&gt; 互动标记；禁止外链脚本、图片与 fetch/WebSocket
              等联网调用。模板已经满足全部要求，可直接替换里面的物理模型。
            </p>
          </div>

          {error ? (
            <div className="rounded-xl border border-[rgba(217,72,15,.35)] bg-[rgba(217,72,15,.08)] px-3 py-2 text-[12px] leading-relaxed text-[#a53a12]">
              {error}
            </div>
          ) : null}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-[var(--lt-line)] px-5 py-3">
          <button type="button" onClick={close} disabled={busy} className="lt-btn lt-btn-soft">
            取消
          </button>
          <button type="button" onClick={() => void submit()} disabled={busy} className="lt-btn lt-btn-primary">
            {busy ? <Loader2 size={14} className="animate-spin" /> : <FlaskConical size={14} />}
            {busy ? "正在保存…" : "保存并开始实验"}
          </button>
        </div>
      </div>
    </div>
  );
}
