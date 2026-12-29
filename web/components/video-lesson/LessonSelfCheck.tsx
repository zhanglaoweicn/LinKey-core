"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Lightbulb, Loader2, PenLine } from "lucide-react";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import {
  fetchLessonChecks,
  submitLessonSelfCheck,
  type LessonChecksPayload,
  type LessonRetell,
} from "@/lib/k12-study-api";

/**
 * 课后自检：把知识卡例题作为“先自己想、再对照”的短检查，
 * 并把结果写入 K12 证据账本（有进行中的学习会话时同步记事件）。
 */
export default function LessonSelfCheck({ turnId }: { turnId: string }) {
  const { activeProfile } = useTutorProfile();
  const childId = activeProfile?.id || "default";
  const [payload, setPayload] = useState<LessonChecksPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [hints, setHints] = useState<Record<string, boolean>>({});
  const [revealed, setRevealed] = useState<Record<string, boolean>>({});
  const [reported, setReported] = useState<Record<string, "correct" | "incorrect">>({});
  const [retellText, setRetellText] = useState("");
  const [showRetellRef, setShowRetellRef] = useState(false);
  const [retellDone, setRetellDone] = useState<"full" | "partial" | "none" | null>(null);
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    fetchLessonChecks(turnId)
      .then((res) => {
        if (alive) setPayload(res);
      })
      .catch(() => {
        if (alive) setPayload(null);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [turnId]);

  if (loading) {
    return (
      <div className="mt-4 flex items-center gap-2 rounded-2xl border border-[var(--lt-line)] bg-[var(--lt-surface)] px-4 py-3 text-[11.5px] text-[var(--lt-muted)]">
        <Loader2 size={13} className="animate-spin" /> 正在准备课后自检…
      </div>
    );
  }
  if (!payload || !payload.ok) return null;
  const checks = payload.checks ?? [];
  const retell = payload.retell ?? null;
  if (!checks.length && !retell) return null;

  const reportCheck = async (checkId: string, correct: boolean) => {
    if (busy) return;
    setBusy(`check:${checkId}`);
    setError("");
    try {
      const wroteAnswer = Boolean((answers[checkId] || "").trim());
      const res = await submitLessonSelfCheck(turnId, {
        kind: "check",
        check_id: checkId,
        correct,
        hints_level: hints[checkId] ? 1 : wroteAnswer ? 0 : 1,
        child_id: childId,
      });
      setReported((prev) => ({ ...prev, [checkId]: correct ? "correct" : "incorrect" }));
      setNotice(
        res.session_logged
          ? "自评已记入学习记录并同步到今日会话（自评不计入掌握度）。"
          : "自评已记入学习记录（自评不计入掌握度）。",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "记录失败，请稍后再试。");
    } finally {
      setBusy("");
    }
  };

  const reportRetell = async (quality: "full" | "partial" | "none") => {
    if (busy) return;
    setBusy("retell");
    setError("");
    try {
      const res = await submitLessonSelfCheck(turnId, {
        kind: "retell",
        quality,
        text: retellText.trim(),
        child_id: childId,
      });
      setRetellDone(quality);
      setNotice(
        res.via === "session_event"
          ? "复述已记入今日学习会话。"
          : "复述已记入学习证据。",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "记录失败，请稍后再试。");
    } finally {
      setBusy("");
    }
  };

  return (
    <section className="mt-4 rounded-2xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="text-[11px] font-semibold tracking-[0.12em] text-[var(--lt-coral)]">
            课后自检
          </p>
          <h2 className="mt-1 text-[15px] font-semibold">先自己作答，再对照答案</h2>
        </div>
        <span className="text-[10.5px] text-[var(--lt-muted)]">
          自评只作学习记录{payload.card_id ? ` · ${payload.card_id}` : ""}
        </span>
      </div>

      <div className="mt-3 space-y-3">
        {checks.map((check) => {
          const isRevealed = Boolean(revealed[check.id]);
          const isReported = reported[check.id];
          const isBusy = busy === `check:${check.id}`;
          return (
            <div
              key={check.id}
              className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-bg)] p-3"
            >
              <div className="flex items-start gap-2">
                <span className="mt-0.5 grid h-5 w-5 flex-none place-items-center rounded-full bg-[rgba(225,91,56,0.1)] text-[10px] font-semibold text-[var(--lt-coral)]">
                  <PenLine size={11} />
                </span>
                <p className="whitespace-pre-wrap text-[12.5px] font-medium leading-relaxed">
                  {check.prompt}
                </p>
              </div>
              <textarea data-voice="off"
                value={answers[check.id] || ""}
                onChange={(event) =>
                  setAnswers((prev) => ({ ...prev, [check.id]: event.target.value }))
                }
                rows={2}
                placeholder="先写下你的答案或关键步骤，再对照答案自评"
                className="mt-2 w-full resize-y rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2.5 py-2 text-[12px] leading-relaxed outline-none focus:border-[var(--lt-coral)]/60"
              />
              <TutorInputAssist
                className="mt-1.5"
                compact
                onText={(text) =>
                  setAnswers((prev) => ({
                    ...prev,
                    [check.id]: `${prev[check.id] || ""}${prev[check.id] ? "\n" : ""}${text}`,
                  }))
                }
              />
              <div className="mt-2 flex flex-wrap items-center gap-2">
                {check.hint && !isRevealed ? (
                  <button
                    type="button"
                    onClick={() =>
                      setHints((prev) => ({ ...prev, [check.id]: !prev[check.id] }))
                    }
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11px] text-[var(--lt-muted)] hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
                  >
                    <Lightbulb size={11} /> {hints[check.id] ? "收起提示" : "看提示"}
                  </button>
                ) : null}
                {!isRevealed ? (
                  <button
                    type="button"
                    onClick={() =>
                      setRevealed((prev) => ({ ...prev, [check.id]: true }))
                    }
                    className="inline-flex items-center gap-1 rounded-lg bg-[var(--lt-coral)] px-2.5 py-1 text-[11px] font-medium text-white hover:opacity-90"
                  >
                    对照答案
                  </button>
                ) : null}
              </div>
              {hints[check.id] && check.hint && !isRevealed ? (
                <p className="mt-2 rounded-lg bg-[rgba(221,154,46,0.08)] px-2.5 py-1.5 text-[11px] leading-relaxed text-[#8a6a24]">
                  提示：{check.hint}
                </p>
              ) : null}
              {isRevealed ? (
                <div className="mt-2 space-y-1.5 rounded-lg bg-[rgba(43,150,128,0.06)] px-2.5 py-2 text-[11.5px] leading-relaxed">
                  <p>
                    <span className="font-semibold text-[var(--lt-teal)]">参考答案：</span>
                    {check.answer}
                  </p>
                  {check.explanation ? (
                    <p className="text-[var(--lt-muted)]">验算/依据：{check.explanation}</p>
                  ) : null}
                </div>
              ) : null}
              {isRevealed && !isReported ? (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <span className="text-[11px] text-[var(--lt-muted)]">对照后：</span>
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void reportCheck(check.id, true)}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-teal)]/40 px-2.5 py-1 text-[11px] text-[var(--lt-teal)] hover:bg-[rgba(43,150,128,0.08)] disabled:opacity-50"
                  >
                    {isBusy ? <Loader2 size={11} className="animate-spin" /> : <CheckCircle2 size={11} />}
                    我做对了
                  </button>
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void reportCheck(check.id, false)}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11px] text-[var(--lt-muted)] hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)] disabled:opacity-50"
                  >
                    还没做对
                  </button>
                </div>
              ) : null}
              {isReported ? (
                <p className="mt-2 text-[11px] text-[var(--lt-muted)]">
                  已记录：{isReported === "correct" ? "这次自检答对了" : "这次自检还没答对"}
                </p>
              ) : null}
            </div>
          );
        })}
      </div>

      {retell ? (
        <RetellGate
          retell={retell}
          text={retellText}
          onText={setRetellText}
          showRef={showRetellRef}
          onToggleRef={() => setShowRetellRef((value) => !value)}
          done={retellDone}
          busy={busy === "retell"}
          onReport={reportRetell}
        />
      ) : null}

      {notice ? (
        <p className="mt-3 rounded-lg bg-[rgba(43,150,128,0.08)] px-2.5 py-1.5 text-[11px] text-[var(--lt-teal)]">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p className="mt-2 text-[11px] text-[var(--lt-coral)]">{error}</p>
      ) : null}
      <p className="mt-3 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
        对照后的自评只作为学习记录，不计入知识点掌握度；真正掌握以独立复测和老师/错题本反馈为准。
      </p>
    </section>
  );
}

function RetellGate({
  retell,
  text,
  onText,
  showRef,
  onToggleRef,
  done,
  busy,
  onReport,
}: {
  retell: LessonRetell;
  text: string;
  onText: (value: string) => void;
  showRef: boolean;
  onToggleRef: () => void;
  done: "full" | "partial" | "none" | null;
  busy: boolean;
  onReport: (quality: "full" | "partial" | "none") => void;
}) {
  return (
    <div className="mt-4 border-t border-[var(--lt-line)] pt-3">
      <div className="flex items-start gap-2">
        <span className="mt-0.5 grid h-5 w-5 flex-none place-items-center rounded-full bg-[rgba(43,150,128,0.12)] text-[10px] font-semibold text-[var(--lt-teal)]">
          讲
        </span>
        <p className="text-[12.5px] font-medium leading-relaxed">{retell.prompt}</p>
      </div>
      <textarea data-voice="off"
        value={text}
        onChange={(event) => onText(event.target.value)}
        rows={3}
        placeholder="合上讲稿，用自己的话讲一遍关键步骤和依据…"
        className="mt-2 w-full resize-y rounded-lg border border-[var(--lt-line)] bg-[var(--lt-bg)] px-2.5 py-2 text-[12px] leading-relaxed outline-none focus:border-[var(--lt-teal)]/60"
      />
      <TutorInputAssist
        className="mt-1.5"
        compact
        onText={(value) => onText(`${text}${text ? "\n" : ""}${value}`)}
      />
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={onToggleRef}
          className="rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11px] text-[var(--lt-muted)] hover:border-[var(--lt-teal)]/40 hover:text-[var(--lt-teal)]"
        >
          {showRef ? "收起参考要点" : "看参考要点"}
        </button>
        {!done ? (
          <>
            <span className="text-[11px] text-[var(--lt-muted)]">讲得怎么样：</span>
            <button
              type="button"
              disabled={busy}
              onClick={() => onReport("full")}
              className="rounded-lg border border-[var(--lt-teal)]/40 px-2.5 py-1 text-[11px] text-[var(--lt-teal)] hover:bg-[rgba(43,150,128,0.08)] disabled:opacity-50"
            >
              讲清楚了
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onReport("partial")}
              className="rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11px] text-[var(--lt-muted)] hover:border-[var(--lt-teal)]/40 disabled:opacity-50"
            >
              讲了一部分
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onReport("none")}
              className="rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11px] text-[var(--lt-muted)] hover:border-[var(--lt-coral)]/40 disabled:opacity-50"
            >
              还没讲清
            </button>
          </>
        ) : (
          <span className="text-[11px] text-[var(--lt-teal)]">
            已记录复述：
            {done === "full" ? "讲清楚了" : done === "partial" ? "讲了一部分" : "还没讲清"}
          </span>
        )}
      </div>
      {showRef ? (
        <div className="mt-2 whitespace-pre-wrap rounded-lg bg-[rgba(221,154,46,0.08)] px-2.5 py-2 text-[11.5px] leading-relaxed text-[#8a6a24]">
          {retell.reference ||
            (retell.points || []).map((point) => `· ${point}`).join("\n")}
        </div>
      ) : null}
    </div>
  );
}
