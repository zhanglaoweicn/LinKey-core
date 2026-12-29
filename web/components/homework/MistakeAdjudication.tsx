"use client";

/**
 * 错题判分申诉 / 补充答案（2026-12-20）。
 *
 * 对应后端 `/homework/mistakes/{id}/dispute|supplement`：
 * - 申诉：勾选「我觉得我是对的」，可填理由，带原卷图重新批改；
 * - 补充：提交更清晰的答案文字（可附作答照片），重新判分。
 * 两种模式都支持现场拍照/上传更清晰的作答照片；改判正确会把这道题移出错题队列。
 */

import { useState } from "react";
import { Camera, CheckCircle2, Loader2, ShieldAlert, X } from "lucide-react";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import {
  disputeMistake,
  supplementMistake,
  type MistakeAdjudicationResult,
  type MistakeEntry,
} from "@/lib/homework-api";
import { preflightImage } from "@/lib/image-preflight";

const PHOTO_MAX_SIDE = 1600;

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("读取照片失败"));
    reader.readAsDataURL(file);
  });
}

/** 压缩成最长边 1600 的 JPEG，控制上传体积；失败退回原图。 */
async function preparePhoto(file: File): Promise<string> {
  const original = await readFileAsDataUrl(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("图片无法解析"));
      el.src = original;
    });
    const w = img.naturalWidth || img.width;
    const h = img.naturalHeight || img.height;
    if (!w || !h) return original;
    const scale = Math.min(1, PHOTO_MAX_SIDE / Math.max(w, h));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(w * scale));
    canvas.height = Math.max(1, Math.round(h * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) return original;
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.86);
  } catch {
    return original;
  }
}

export default function MistakeAdjudication({
  mistake,
  onUpdated,
}: {
  mistake: MistakeEntry;
  onUpdated: () => void;
}) {
  const [mode, setMode] = useState<"" | "dispute" | "supplement">("");
  const [reason, setReason] = useState("");
  const [answer, setAnswer] = useState(mistake.wrong_answer || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<MistakeAdjudicationResult | null>(null);
  const [photo, setPhoto] = useState("");
  const [photoBusy, setPhotoBusy] = useState(false);
  const [photoHint, setPhotoHint] = useState("");

  if (String(mistake.status || "") === "archived" || mistake.correction_status === "overturned") {
    return null;
  }
  const disputesLeft = mistake.disputes_left ?? 2;
  const supplementsLeft = mistake.supplements_left ?? 2;
  if (disputesLeft <= 0 && supplementsLeft <= 0 && !mode) return null;

  const submit = async () => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const image_base64 = photo || undefined;
      const next =
        mode === "dispute"
          ? await disputeMistake(mistake.id, { reason: reason.trim(), image_base64 })
          : await supplementMistake(mistake.id, { answer: answer.trim(), image_base64 });
      if (!next.ok) {
        setError(next.error || "操作没有成功，请稍后再试。");
        return;
      }
      setResult(next);
      setMode("");
      setReason("");
      setPhoto("");
      setPhotoHint("");
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作失败，请稍后再试。");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-bg)] p-3">
      {result ? (
        <p
          role="status"
          className={`flex items-start gap-1.5 text-[11.5px] leading-relaxed ${
            result.overturned ? "text-[#236b44]" : "text-[var(--lt-muted)]"
          }`}
        >
          {result.overturned ? <CheckCircle2 size={13} className="mt-0.5 flex-none" /> : null}
          <span>
            {result.overturned
              ? "已改判为正确，这道题移出错题队列。"
              : result.verdict?.reason
                ? `重新批改：${result.verdict.reason}`
                : "重新批改完成，判定仍未改变。"}
            {!result.overturned && result.verdict?.value === "incorrect"
              ? `（剩余申诉 ${result.disputes_left ?? 0} 次 / 补充 ${result.supplements_left ?? 0} 次）`
              : ""}
          </span>
        </p>
      ) : null}

      {!mode ? (
        <div className="flex flex-wrap items-center gap-2">
          <ShieldAlert size={12} className="text-[var(--lt-muted)]" />
          <button
            type="button"
            disabled={disputesLeft <= 0}
            onClick={() => {
              setMode("dispute");
              setError("");
            }}
            className="rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11px] text-[var(--lt-muted)] hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)] disabled:opacity-40"
          >
            我觉得我是对的（剩 {disputesLeft} 次）
          </button>
          <button
            type="button"
            disabled={supplementsLeft <= 0}
            onClick={() => {
              setMode("supplement");
              setError("");
            }}
            className="rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11px] text-[var(--lt-muted)] hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)] disabled:opacity-40"
          >
            补充答案（剩 {supplementsLeft} 次）
          </button>
        </div>
      ) : (
        <div className="space-y-2">
          <div className="text-[11.5px] font-medium">
            {mode === "dispute" ? "申诉理由（可选）" : "补充的答案"}
          </div>
          {mode === "dispute" ? (
            <>
              <textarea data-voice="off"
                value={reason}
                onChange={(event) => setReason(event.target.value.slice(0, 300))}
                rows={2}
                placeholder="说说为什么你觉得这道题做对了…"
                className="w-full resize-y rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2.5 py-2 text-[12px] leading-relaxed outline-none focus:border-[var(--lt-coral)]/60"
              />
              <TutorInputAssist
                compact
                showPhoto={false}
                disabled={busy}
                onText={(text) => setReason((prev) => `${prev}${prev ? " " : ""}${text}`.slice(0, 300))}
              />
            </>
          ) : (
            <>
              <input data-voice="off"
                value={answer}
                onChange={(event) => setAnswer(event.target.value.slice(0, 500))}
                placeholder="重新写一遍答案"
                className="w-full rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2.5 py-2 text-[12px] outline-none focus:border-[var(--lt-coral)]/60"
              />
              <TutorInputAssist
                compact
                showPhoto={false}
                disabled={busy}
                onText={(text) => setAnswer((prev) => `${prev}${prev ? " " : ""}${text}`.slice(0, 500))}
              />
            </>
          )}
          <div className="rounded-lg border border-dashed border-[var(--lt-line)] p-2">
            {photo ? (
              <div className="flex items-start gap-2">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={photo}
                  alt="作答照片预览"
                  className="h-20 w-20 rounded-md border border-[var(--lt-line)] object-cover"
                />
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="text-[11px] text-[var(--lt-muted)]">
                    会用这张照片重新批改（比文字更准）。
                  </p>
                  {photoHint ? (
                    <p className="text-[11px] text-amber-700">{photoHint}</p>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => {
                      setPhoto("");
                      setPhotoHint("");
                    }}
                    className="inline-flex items-center gap-1 text-[11px] text-[var(--lt-muted)] hover:text-[var(--lt-ink)]"
                  >
                    <X size={11} /> 移除照片
                  </button>
                </div>
              </div>
            ) : (
              <label className="flex cursor-pointer items-center gap-1.5 text-[11.5px] text-[var(--lt-muted)] hover:text-[var(--lt-ink)]">
                <Camera size={13} />
                {photoBusy ? "照片处理中…" : "拍照 / 上传更清晰的作答照片（可选）"}
                <input
                  type="file"
                  accept="image/*"
                  capture="environment"
                  className="sr-only"
                  disabled={photoBusy || busy}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = "";
                    if (!file) return;
                    setPhotoBusy(true);
                    setError("");
                    void (async () => {
                      try {
                        const dataUrl = await preparePhoto(file);
                        setPhoto(dataUrl);
                        const report = await preflightImage(dataUrl);
                        setPhotoHint(
                          report.ok && report.issues.length
                            ? report.suggestion || "照片可能不够清晰，建议重拍。"
                            : "",
                        );
                      } catch (err) {
                        setError(err instanceof Error ? err.message : "照片读取失败");
                      } finally {
                        setPhotoBusy(false);
                      }
                    })();
                  }}
                />
              </label>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy || photoBusy || (mode === "supplement" && !answer.trim())}
              onClick={() => void submit()}
              className="inline-flex items-center gap-1 rounded-lg bg-[var(--lt-coral)] px-3 py-1 text-[11.5px] font-medium text-white hover:opacity-90 disabled:opacity-50"
            >
              {busy ? <Loader2 size={11} className="animate-spin" /> : null}
              {busy ? "重新批改中…" : mode === "dispute" ? "提交申诉" : "提交补充"}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setMode("");
                setError("");
              }}
              className="text-[11px] text-[var(--lt-muted)] hover:text-[var(--lt-ink)]"
            >
              取消
            </button>
          </div>
        </div>
      )}

      {error ? (
        <p role="alert" className="mt-2 text-[11px] text-red-600">
          {error}
        </p>
      ) : null}
    </div>
  );
}
