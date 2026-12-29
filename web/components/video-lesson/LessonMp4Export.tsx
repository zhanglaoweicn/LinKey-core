"use client";

import { useEffect, useRef, useState } from "react";
import { Download, Loader2 } from "lucide-react";
import { apiFetch, apiUrl } from "@/shared/api/client";

export default function LessonMp4Export({ url, title, version }: { url: string; title: string; version?: string }) {
  const active = useRef<AbortController | null>(null);
  const [review, setReview] = useState(false);
  const [quality, setQuality] = useState("");
  const [busy, setBusy] = useState(false);
  const [size,setSize]=useState(0);
  const [error, setError] = useState("");
  const turn = /^\/files\/outputs\/workspace\/chat\/video_lesson\/([A-Za-z0-9_-]{1,80})\/artifacts\/lesson\.html(?:[?#].*)?$/.exec(url)?.[1];

  useEffect(() => {
    setBusy(false);
    setReview(false);
    setError("");
    setQuality("");
    setSize(0);
    return () => { active.current?.abort(); active.current = null; };
  }, [turn,version]);
  if (!turn) return null;

  async function download() {
    if (active.current) {
      active.current.abort();
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError("");
    setQuality("");
    setSize(0);
    try {
      const params = new URLSearchParams();
      if (version) params.set("version", version);
      if (review) params.set("review", "ark");
      const query = params.toString();
      const response = await apiFetch(apiUrl("/files/outputs/export-mp4/" + turn + (query ? "?" + query : "")), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: "{}", signal: controller.signal,
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail || "无法导出此课件，请重新生成后再试。");
      }
      const blob = await response.blob();
      if (!blob.size || !blob.type.startsWith("video/mp4")) throw new Error("未收到 MP4 视频。");
      if (controller.signal.aborted) return;
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = (title || "LinKey").replace(/[\\/:*?"<>|]/g, "_").slice(0, 90) + ".mp4";
      document.body.append(link);
      link.click();
      link.remove();
      setSize(blob.size);
      if (review) {
        const status = response.headers.get("X-LinKey-Quality");
        const rounds = response.headers.get("X-LinKey-Rounds");
        const scores = response.headers.get("X-LinKey-Teaching");
        const rubric = scores && /^[1-5](,[1-5]){3}$/.test(scores) ? " · AI 教学评价（满分 5）" +
          scores.split(",").map((n,i) => ["递进","负荷控制","引导","同步"][i]+n).join(" / ") : "";
        setQuality((rounds ? rounds + " 轮审课 · " : "") + (status === "clear" ? "抽样未发现问题"
          : status === "repaired" ? "已修复并复审" : "请人工复核，仍有未确认项") + rubric);
      }
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    } catch (e) {
      if (!controller.signal.aborted && active.current===controller) setError(e instanceof Error ? e.message : "导出失败，请重试。");
    } finally {
      if (active.current === controller) {
        active.current = null;
        setBusy(false);
      }
    }
  }

  return <div className="flex flex-wrap items-center gap-1 text-xs">
    <label className="flex items-center gap-1">
      <input type="checkbox" checked={review} disabled={busy} onChange={e => setReview(e.currentTarget.checked)} />
      方舟自动审课与修复
    </label>
    {review && <span className="max-w-64">导出时向火山方舟发送成片抽帧、对应讲稿和动画参数，最多 24 句。</span>}
    <button type="button" onClick={download} title="本机渲染可能需要几分钟。保留正片、配音和字幕，互动请使用原课件。"
      className="inline-flex shrink-0 items-center gap-1 rounded-lg border px-2 py-1 hover:bg-black/5">
      {busy ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />}
      {busy ? "导出中 · 取消" : version ? "导出修订版 MP4" : "导出 MP4"}
    </button>
    {busy ? <span role="status" className="max-w-56">{review ? "正在生成、审课并按需局部重绘…" : "正在本机合成画面、旁白和字幕。互动练习保留在原课件。"}</span>
      : size>0 ? <span role="status" className="max-w-56">已请求下载 · {(size/1048576).toFixed(1)} MB · 互动请打开原课件</span> : null}
    {quality && <span role="status">{quality}</span>}
    {error && <span role="alert" className="max-w-64 text-red-700">{error}</span>}
  </div>;
}
