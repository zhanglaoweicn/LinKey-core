"use client";
/**
 * AnswerVerifyDialog —— 解法交叉验证。
 * 教辅标准答案作为已知锚点 → 独立模型重解 → 第二模型复核 → 可选官方来源核对。
 * 任何「未核对」状态都如实展示，不把无来源说成已验证。
 */
import { useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, Loader2, ShieldCheck, X } from "lucide-react";
import { verifySolution, type AnswerVerificationResult } from "@/lib/homework-api";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { getActiveChildId } from "@/lib/tutor-profile-api";

const CHECK_LABELS: Record<string, string> = {
  standard_answer: "标准答案锚点",
  anchor_models: "锚点 vs 独立模型",
  cross_model: "第二模型一致性",
  arithmetic: "算术复核",
  algebra: "代数复核",
  subject: "学科硬检查",
  steps: "步骤结构",
  solution: "原解法判定",
  answer_consistency: "选项一致性",
  answer_recompute: "确定性重算",
  tiebreak: "第三方仲裁",
  physics_stages: "运动阶段",
  physics_force_analysis: "受力分析",
  physics_critical_state: "临界状态",
  physics_numeric_consistency: "运动学数值",
};

function checkTone(status?: string): string {
  if (status === "pass") return "text-emerald-700 bg-emerald-50 border-emerald-200";
  if (status === "fail") return "text-red-700 bg-red-50 border-red-200";
  if (status === "differ") return "text-amber-700 bg-amber-50 border-amber-200";
  return "text-[var(--lt-muted)] bg-[var(--lt-surface-2)] border-[var(--lt-line)]";
}

export default function AnswerVerifyDialog({
  open,
  questionText,
  solutionText,
  subject,
  gradeBand,
  onClose,
}: {
  open: boolean;
  questionText: string;
  solutionText: string;
  subject?: string;
  gradeBand?: string;
  onClose: () => void;
}) {
  const [standardAnswer, setStandardAnswer] = useState("");
  const [standardSource, setStandardSource] = useState("教辅练习册答案");
  const [secondModel, setSecondModel] = useState("");
  const [verifyOnline, setVerifyOnline] = useState(false);
  const [result, setResult] = useState<AnswerVerificationResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setResult(null);
    setError("");
  }, [open, questionText]);

  if (!open) return null;

  const run = async () => {
    if (!solutionText.trim() || loading) {
      setError("这道题还没有可验证的解答文本。");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const res = await verifySolution({
        question_text: questionText,
        solution_text: solutionText,
        child_id: getActiveChildId(),
        subject: subject || undefined,
        grade_band: gradeBand || undefined,
        standard_answer: standardAnswer.trim() || undefined,
        standard_answer_source: standardSource.trim() || undefined,
        second_model: secondModel.trim() || undefined,
        verify_online: verifyOnline,
      });
      if (!res.ok) {
        setError(res.error || "交叉验证失败，请稍后重试。");
        return;
      }
      setResult(res);
    } catch {
      setError("连接本地验证服务失败，请稍后重试。");
    } finally {
      setLoading(false);
    }
  };

  const anchor = result?.anchor;
  const sourceCheck = result?.source_check;

  return (
    <div className="fixed inset-0 z-[130] flex items-center justify-center bg-black/45 p-4" onClick={onClose}>
      <div
        className="lt-card flex max-h-[92vh] w-full max-w-[760px] flex-col overflow-hidden p-0"
        role="dialog"
        aria-modal="true"
        aria-label="解法交叉验证"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-[var(--lt-line)] px-4 py-3">
          <ShieldCheck size={15} className="text-[var(--lt-coral)]" />
          <div className="min-w-0 flex-1">
            <div className="text-[13.5px] font-semibold">交叉验证</div>
            <div className="mt-0.5 text-[10.5px] text-[var(--lt-muted)]">
              教辅标准答案作为已知锚点 → 独立重解 → 第二模型复核 → 可选官方来源核对
            </div>
          </div>
          <button type="button" onClick={onClose} aria-label="关闭" className="grid h-8 w-8 place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]">
            <X size={16} />
          </button>
        </div>

        <div className="lt-scroll min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="verify-standard-answer" className="text-[11px] font-medium text-[var(--lt-muted)]">
                教辅标准答案（已知锚点，可选）
              </label>
              <input data-voice="off"
                id="verify-standard-answer"
                value={standardAnswer}
                onChange={(event) => setStandardAnswer(event.target.value.slice(0, 120))}
                placeholder="例如：C 或 68π"
                className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 text-[12px] outline-none focus:border-[var(--lt-coral)]/50"
              />
              <TutorInputAssist
                className="mt-1.5"
                compact
                onText={(text) => setStandardAnswer((prev) => `${prev}${prev ? " " : ""}${text}`.slice(0, 120))}
              />
            </div>
            <div>
              <label htmlFor="verify-standard-source" className="text-[11px] font-medium text-[var(--lt-muted)]">
                答案来源
              </label>
              <input data-voice="off"
                id="verify-standard-source"
                value={standardSource}
                onChange={(event) => setStandardSource(event.target.value.slice(0, 80))}
                placeholder="例如：练习册第 32 页答案"
                className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 text-[12px] outline-none focus:border-[var(--lt-coral)]/50"
              />
              <TutorInputAssist
                className="mt-1.5"
                compact
                showPhoto={false}
                onText={(text) => setStandardSource((prev) => `${prev}${prev ? " " : ""}${text}`.slice(0, 80))}
              />
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="verify-second-model" className="text-[11px] font-medium text-[var(--lt-muted)]">
                复核模型（可选，需已配置）
              </label>
              <input
                id="verify-second-model"
                value={secondModel}
                onChange={(event) => setSecondModel(event.target.value.slice(0, 80))}
                placeholder="例如：qwen3-max；留空自动选第二模型"
                className="mt-1 h-9 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 text-[12px] outline-none focus:border-[var(--lt-coral)]/50"
              />
            </div>
            <label className="mt-5 inline-flex cursor-pointer items-center gap-2 text-[12px] text-[var(--lt-ink-2)]">
              <input
                type="checkbox"
                checked={verifyOnline}
                onChange={(event) => setVerifyOnline(event.target.checked)}
                className="accent-[var(--lt-coral)]"
              />
              联网核对官方/教育来源
            </label>
          </div>

          <div className="flex justify-end">
            <button type="button" onClick={() => void run()} disabled={loading} className="lt-btn lt-btn-primary lt-btn-sm">
              {loading ? <Loader2 size={13} className="animate-spin" /> : <ShieldCheck size={13} />}
              {loading ? "多模型核对中…" : "开始交叉验证"}
            </button>
          </div>

          {error ? (
            <p className="rounded-lg border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">{error}</p>
          ) : null}

          {result ? (
            <div className="space-y-3">
              <div className={`rounded-xl border px-3 py-2.5 ${result.consistent ? "border-emerald-200 bg-emerald-50" : "border-amber-200 bg-amber-50"}`}>
                <div className="flex flex-wrap items-center gap-2 text-[12.5px] font-semibold">
                  {result.consistent ? <CheckCircle2 size={15} className="text-emerald-700" /> : <ShieldCheck size={15} className="text-amber-700" />}
                  <span>{result.consistent ? "交叉验证一致" : "需要人工核对"}</span>
                  <span className="text-[11px] font-normal text-[var(--lt-muted)]">置信度：{result.confidence || "未知"}</span>
                  {result.needs_review ? <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10.5px] text-amber-800">待复核</span> : null}
                </div>
                {result.message ? <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-ink-2)]">{result.message}</p> : null}
                {result.models?.length ? (
                  <p className="mt-1 text-[10.5px] text-[var(--lt-muted)]">参与模型：{result.models.join(" / ")}</p>
                ) : null}
              </div>

              {anchor?.provided ? (
                <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2.5 text-[12px] leading-relaxed">
                  <div className="font-medium">标准答案锚点：{anchor.answer || "—"}</div>
                  <div className="mt-0.5 text-[11px] text-[var(--lt-muted)]">
                    来源：{anchor.source || "未注明"} · 原解法匹配：{anchor.solution_matches === true ? "是" : anchor.solution_matches === false ? "否" : "无法判断"}
                    {anchor.status === "mismatch" ? " · 与锚点不一致" : ""}
                  </div>
                </div>
              ) : null}

              {result.checks?.length ? (
                <div className="flex flex-wrap gap-1.5">
                  {result.checks.map((check, index) => (
                    <span key={`${check.name}-${index}`} className={`inline-flex items-center rounded-lg border px-2 py-1 text-[11px] ${checkTone(check.status)}`} title={check.detail || ""}>
                      {CHECK_LABELS[check.name || ""] || check.name || "检查"}：{check.status || "?"}
                    </span>
                  ))}
                </div>
              ) : null}

              {result.physics_review?.status && result.physics_review.status !== "pass" ? (
                <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2.5 text-[12px] leading-relaxed text-amber-900">
                  <div className="font-medium">物理过程自检：{result.physics_review.status === "fail" ? "发现内部矛盾" : "建议补全检查"}</div>
                  {result.physics_review.contradictions?.length ? (
                    <ul className="mt-1 list-disc space-y-0.5 pl-4">
                      {result.physics_review.contradictions.map((item, index) => <li key={index}>{item.detail || item.equation}</li>)}
                    </ul>
                  ) : null}
                  {result.physics_review.issues?.length ? (
                    <ul className="mt-1 list-disc space-y-0.5 pl-4">
                      {result.physics_review.issues.map((item, index) => <li key={index}>{item.detail}</li>)}
                    </ul>
                  ) : null}
                </div>
              ) : null}

              {result.second_model?.requested || result.second_model?.used ? (
                <div className="rounded-xl border border-[var(--lt-line)] px-3 py-2 text-[11px] text-[var(--lt-muted)]">
                  第二模型：请求「{result.second_model.requested || "自动"}」 · 使用「{result.second_model.used || "无"}」 · 状态 {result.second_model.status || "unknown"}
                </div>
              ) : null}

              {result.warnings?.length ? (
                <div className="space-y-1">
                  {result.warnings.map((warning, index) => (
                    <p key={index} className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-[11px] text-amber-800">{warning}</p>
                  ))}
                </div>
              ) : null}

              {sourceCheck ? (
                <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2.5 text-[12px]">
                  <div className="font-medium">官方来源核对：{sourceCheck.status || "unknown"}</div>
                  {sourceCheck.reason ? <div className="mt-0.5 text-[11px] text-[var(--lt-muted)]">原因：{sourceCheck.reason}</div> : null}
                  {sourceCheck.query ? <div className="mt-0.5 break-all text-[11px] text-[var(--lt-muted)]">检索：{sourceCheck.query}</div> : null}
                  {(sourceCheck.citations || []).length ? (
                    <div className="mt-1.5 space-y-1">
                      {sourceCheck.citations!.slice(0, 5).map((citation, index) => (
                        <div key={`${citation.url}-${index}`} className="text-[11.5px] leading-relaxed">
                          <span className={`mr-1 rounded px-1.5 py-0.5 text-[10px] ${citation.official ? "bg-emerald-100 text-emerald-800" : "bg-[var(--lt-surface-2)] text-[var(--lt-muted)]"}`}>
                            {citation.official ? "官方/教育" : "其他来源"}
                          </span>
                          {citation.url ? (
                            <a href={citation.url} target="_blank" rel="noreferrer" className="text-[var(--lt-blue)] hover:underline">
                              {citation.title || citation.url}
                              <ExternalLink size={10} className="ml-0.5 inline" />
                            </a>
                          ) : (
                            <span>{citation.title}</span>
                          )}
                          {citation.snippet ? <div className="text-[10.5px] text-[var(--lt-muted)]">{citation.snippet}</div> : null}
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              ) : null}

              {result.followups?.length ? (
                <div>
                  <div className="text-[11px] font-medium text-[var(--lt-muted)]">别只看答案：试着追问</div>
                  <div className="mt-1.5 space-y-1.5">
                    {result.followups.map((item, index) => (
                      <div key={item.id || index} className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-[12px] leading-relaxed">
                        <span className="mr-1 font-medium text-[var(--lt-coral)]">{item.label || `追问 ${index + 1}`}</span>
                        {item.prompt}
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>

        <div className="flex justify-end gap-2 border-t border-[var(--lt-line)] px-4 py-3">
          <button type="button" onClick={onClose} className="lt-btn lt-btn-soft lt-btn-sm">关闭</button>
        </div>
      </div>
    </div>
  );
}
