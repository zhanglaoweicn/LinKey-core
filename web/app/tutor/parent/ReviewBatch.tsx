"use client";

import { useEffect, useRef, useState } from "react";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { mistakeSnapshotUrl } from "@/lib/homework-api";

type Decision = "correct" | "incorrect";
type Item = {
  id: string;
  question_text: string;
  options?: Record<string, string>;
  wrong_answer?: string;
  correct_answer?: string;
  mistake_analysis?: string;
  has_snapshot?: boolean;
  revision?: string;
};

export default function ReviewBatch({ items, owner, onComplete }: {
  items: Item[];
  owner: string;
  onComplete: (count: number) => void;
}) {
  const [draft, setDraft] = useState<Record<string, Decision>>({});
  const [done, setDone] = useState<string[]>([]);
  const [failed, setFailed] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [broken, setBroken] = useState<string[]>([]);
  const active = useRef(false);
  const running = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  const rows = items.filter(m => !done.includes(m.id));
  const selected = rows.filter(m => draft[m.id]);

  async function submit() {
    if (!owner || running.current || !selected.length) return;
    running.current = true;
    setBusy(true);
    const saved: string[] = [];
    const errors: Record<string, string> = {};
    for (const m of selected) {
      if (!active.current) return;
      try {
        const response = await fetch("/api/parent/mistake-verdict", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: m.id, child_id: owner, verdict: draft[m.id], revision: m.revision }),
          signal: AbortSignal.timeout(15000),
        });
        if (response.status === 401 || response.status === 403) {
          errors[m.id] = "请重新解锁家长页，核对尚未提交的记录。";
          break;
        }
        const data = await response.json();
        if (response.ok && data?.ok === true) saved.push(m.id);
        else errors[m.id] = data?.message || "保存失败，请刷新后核对。";
      } catch {
        errors[m.id] = "未收到保存结果，请刷新核对后再提交。";
        break;
      }
    }
    if (!active.current) return;
    running.current = false;
    setBusy(false);
    setDone(prev => [...prev, ...saved]);
    setFailed(errors);
    if (!Object.keys(errors).length) onComplete(done.length + saved.length);
  }

  return <section id="grading" tabIndex={-1} className="lt-card scroll-mt-28 p-4">
    <h2 className="lt-section-title">核对批改结果 · {rows.length} 道待确认</h2>
    <p className="my-2 text-sm">AI 初判仅供参考。请逐题对照原卷，拿不准的可以跳过。提交前可改判或撤销选择。</p>
    {rows.map((m, i) => <article key={m.id} className="my-3 rounded-xl border border-[var(--border)] p-3">
      <h3 className="mb-2 text-sm font-medium">第 {i+1} 题 · 待家长确认</h3>
      <div className="grid gap-3 md:grid-cols-2">
        {m.has_snapshot && !broken.includes(m.id) ? (
          <a href={mistakeSnapshotUrl(m.id, owner)} target="_blank" rel="noreferrer" aria-label="放大原图">
            <img className="max-h-64 w-full rounded-lg bg-white object-contain" loading="lazy"
              alt="原卷裁图" src={mistakeSnapshotUrl(m.id, owner)}
              onError={() => setBroken(prev => [...prev, m.id])}/>
          </a>
        ) : <p className="rounded-lg bg-[var(--secondary)] p-3 text-sm">暂无可用裁图，请对照纸质原卷。</p>}
        <div className="min-w-0 space-y-2 break-words text-sm">
          <RichInlineMarkdown content={m.question_text} />
          {Object.entries(m.options || {}).map(([k,v]) => <RichInlineMarkdown key={k} content={k+". "+v}/>)}
          <p>识别作答：{m.wrong_answer || "未识别"}</p>
          <p>参考答案：{m.correct_answer || "待核对"}</p>
          {m.mistake_analysis && <div className="border-l-2 border-[var(--primary)] pl-2">
            <span>AI 判分依据</span><RichInlineMarkdown content={m.mistake_analysis} />
          </div>}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        {(["correct", "incorrect"] as const).map(value => <button key={value} type="button"
          className="rounded-lg border px-3 py-2 text-sm aria-pressed:bg-[var(--primary)] aria-pressed:text-white"
          disabled={busy} aria-pressed={draft[m.id] === value}
          onClick={() => setDraft(prev => ({ ...prev, [m.id]: value }))}>
          {value === "correct" ? "其实做对了" : "确认是错题"}
        </button>)}
        {draft[m.id] && <button type="button" className="lt-link" disabled={busy}
          onClick={() => setDraft(prev => { const next = {...prev}; delete next[m.id]; return next; })}>撤销选择</button>}
      </div>
      {failed[m.id] && <p role="alert" className="mt-2 text-sm">{failed[m.id]}</p>}
    </article>)}
    <div className="flex flex-wrap items-center justify-between gap-2">
      <span role="status" className="text-sm">已提交 {done.length} 道 · 已选 {selected.length} 道</span>
      <button type="button" disabled={!selected.length || busy || !owner} onClick={() => void submit()}
        className="rounded-lg bg-[var(--primary)] px-4 py-2 text-sm text-white disabled:opacity-50">
        {busy ? "正在保存…" : "提交已选结果"}
      </button>
    </div>
  </section>;
}
