"use client";
/**
 * MistakeCoachDialog —— 错题进阶闭环：下一步动作 + 苏格拉底追问 + 复述笔记。
 * “追问比给答案有用”：这里只给下一步该问的问题与训练动作，不直接泄答案。
 */
import { useCallback, useEffect, useState } from "react";
import { Lightbulb, Loader2, Save, X } from "lucide-react";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { getMistakeCoach, saveMistakeNote, type MistakeCoachView, type MistakeEntry } from "@/lib/homework-api";

const ACTION_LABELS: Record<string, string> = {
  confirm_verdict: "先确认判分",
  tag: "先打错因标签",
  diagnose: "补一句错因",
  variants: "练同陷阱变式",
  think_train: "独立重做 + 复述",
  review: "到期复习",
  self_test: "进入自测卷",
  done: "已订正",
};

export default function MistakeCoachDialog({
  open,
  mistake,
  onClose,
  onOpenPhysics,
}: {
  open: boolean;
  mistake: MistakeEntry | null;
  onClose: () => void;
  onOpenPhysics?: (mistake: MistakeEntry) => void;
}) {
  const [data, setData] = useState<MistakeCoachView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    if (!mistake) return;
    setLoading(true);
    setError("");
    try {
      const res = await getMistakeCoach(mistake.id);
      if (!res.ok) {
        setError(res.error || "读取错题诊断失败");
        return;
      }
      setData(res);
      setNote(res.student_note || mistake.student_note || "");
    } catch {
      setError("读取错题诊断失败，请稍后重试。");
    } finally {
      setLoading(false);
    }
  }, [mistake]);

  useEffect(() => {
    if (!open || !mistake) return;
    setData(null);
    void load();
  }, [open, mistake, load]);

  if (!open || !mistake) return null;

  const save = async () => {
    if (saving) return;
    setSaving(true);
    setError("");
    try {
      const res = await saveMistakeNote(mistake.id, note.trim());
      if (!res.ok) {
        setError(res.error || "保存笔记失败");
        return;
      }
      setData(res);
    } catch {
      setError("保存笔记失败，请稍后重试。");
    } finally {
      setSaving(false);
    }
  };

  const causeLabel = (data?.error_tags || mistake.error_tags || []).join(" / ");

  return (
    <div
      className="fixed inset-0 z-[120] flex items-center justify-center bg-black/45 p-4"
      onClick={onClose}
    >
      <div
        className="lt-card flex max-h-[90vh] w-full max-w-[680px] flex-col overflow-hidden p-0"
        role="dialog"
        aria-modal="true"
        aria-label="错题进阶辅导"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-[var(--lt-line)] px-4 py-3">
          <Lightbulb size={15} className="text-[var(--lt-coral)]" />
          <div className="min-w-0 flex-1">
            <div className="text-[13.5px] font-semibold">这道错题下一步怎么练</div>
            <div className="mt-0.5 text-[10.5px] text-[var(--lt-muted)]">
              把错题变成提分线索：追问 → 独立重做 → 复述 → 变式 → 自测
            </div>
          </div>
          <button type="button" onClick={onClose} aria-label="关闭" className="grid h-8 w-8 place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]">
            <X size={16} />
          </button>
        </div>

        <div className="lt-scroll min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-8 text-[12.5px] text-[var(--lt-muted)]">
              <Loader2 size={15} className="animate-spin" /> 正在分析这道错题的下一步…
            </div>
          ) : error && !data ? (
            <p className="rounded-lg border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">{error}</p>
          ) : data ? (
            <>
              <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-2.5">
                <div className="text-[11px] text-[var(--lt-muted)]">下一步</div>
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <span className="lt-chip" data-tone="coral">
                    {ACTION_LABELS[data.next_action || ""] || data.next_action || "继续练习"}
                  </span>
                  {causeLabel ? <span className="text-[11px] text-[var(--lt-muted)]">错因：{causeLabel}</span> : null}
                </div>
                {data.why ? <p className="mt-1.5 text-[12px] leading-relaxed text-[var(--lt-ink-2)]">{data.why}</p> : null}
              </div>

              {data.thinking_prompts?.length ? (
                <div>
                  <div className="text-[11px] font-medium text-[var(--lt-muted)]">先问自己 / 讲给自己听（比直接看答案有用）</div>
                  <div className="mt-1.5 space-y-1.5">
                    {data.thinking_prompts.map((item, index) => (
                      <div key={item.id || index} className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12px] leading-relaxed">
                        <span className="mr-1 font-medium text-[var(--lt-coral)]">{item.label || `追问 ${index + 1}`}</span>
                        {item.prompt}
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              {data.hints?.length ? (
                <div className="rounded-xl border border-dashed border-[var(--lt-line)] px-3 py-2 text-[12px] leading-relaxed text-[var(--lt-muted)]">
                  <span className="font-medium text-[var(--lt-ink-2)]">只看一级提示：</span>
                  {data.hints[0]}
                </div>
              ) : null}

              <div>
                <label htmlFor="mistake-coach-note" className="text-[11px] font-medium text-[var(--lt-muted)]">
                  复述 / 追问笔记（用自己的话说一遍，AI 后续会参考）
                </label>
                <textarea data-voice="off"
                  id="mistake-coach-note"
                  value={note}
                  onChange={(event) => setNote(event.target.value.slice(0, 600))}
                  className="mt-1 min-h-[80px] w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12.5px] leading-relaxed outline-none focus:border-[var(--lt-coral)]/50"
                  placeholder="例如：我先错在没画运动过程图；下次先分段写初速度、加速度、时间……"
                />
                <TutorInputAssist
                  className="mt-1.5"
                  compact
                  disabled={saving}
                  onText={(text) => setNote((prev) => `${prev}${prev ? "\n" : ""}${text}`.slice(0, 600))}
                />
              </div>
              {error ? (
                <p className="rounded-lg border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">{error}</p>
              ) : null}
            </>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--lt-line)] px-4 py-3">
          {onOpenPhysics && mistake.subject === "physics" ? (
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenPhysics(mistake);
              }}
              className="lt-btn lt-btn-soft lt-btn-sm"
            >
              生成物理过程动画
            </button>
          ) : null}
          <button type="button" onClick={onClose} className="lt-btn lt-btn-soft lt-btn-sm">关闭</button>
          <button type="button" onClick={() => void save()} disabled={saving || !data} className="lt-btn lt-btn-primary lt-btn-sm">
            {saving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />}
            {saving ? "保存中…" : "保存笔记"}
          </button>
        </div>
      </div>
    </div>
  );
}
