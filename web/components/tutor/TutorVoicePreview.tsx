"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch, apiUrl } from "@/lib/api";
import { claimSpeech, releaseSpeech } from "@/lib/speech-focus";

const samples = [
  ["小学数学", "把蛋糕平均分成四份，拿走两份。想一想，还剩几分之几？"],
  ["初中物理", "速度是 5 m/s。先预测一下，三秒后小车走了多远？"],
  ["高中化学", "二氧化碳和水反应生成碳酸。注意，这是一个可逆反应。"],
  ["英语跟读", "先听一遍：Where is the library? 现在跟我读：It is next to the science building."],
  ["鼓励纠错", "做得好！这里容易混淆。别着急，再看一看分母。"],
  ["化学方程式", "氢气燃烧的化学方程式是 2H2 + O2 → 2H2O。"],
];

const voices = [
  ["zh_female_vv_uranus_bigtts", "Vivi"],
  ["zh_female_tianmeitaozi_uranus_bigtts", "甜美桃子"],
];

export default function TutorVoicePreview({ ready, model, agentPlan, onSaved }: {
  agentPlan?: boolean;
  onSaved?: () => Promise<void>;
  ready: boolean;
  model?: { model?: string; voice?: string; speed?: number };
}) {
  const canCompare = agentPlan && model?.model === "seed-tts-2.0";
  const [voice, choose] = useState(model?.voice || voices[0][0]);
  const [saving, setSaving] = useState(false);
  const clips = useRef(new Map<string, string>());
  const [index, select] = useState(0);
  const [url, setUrl] = useState("");
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const [rate, setRate] = useState(1);
  const audio = useRef<HTMLAudioElement>(null);
  const request = useRef<AbortController | null>(null);
  const owner = useRef({});
  useEffect(() => {
    const id = owner.current;
    const cached = clips.current;
    return () => {
      request.current?.abort();
      releaseSpeech(id);
      cached.forEach(src => URL.revokeObjectURL(src));
      cached.clear();
    };
  }, []);

  function switchSample(next: number, speaker: string) {
    audio.current?.pause();
    releaseSpeech(owner.current);
    if (index !== next) {
      clips.current.forEach(src => URL.revokeObjectURL(src));
      clips.current.clear();
    }
    choose(speaker);
    select(next);
    setMessage("");
    setUrl(clips.current.get(speaker) || "");
  }

  async function save() {
    if (!canCompare || saving || !url) return;
    setSaving(true);
    try {
      const res = await apiFetch(apiUrl("/api/settings/agent-plan/voice"), {
        method: "PUT", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({voice, previous: model?.voice || ""}),
      });
      if (!res.ok) throw new Error();
      await onSaved?.();
      setMessage("已保存，新的朗读和课件将使用此音色。");
    } catch {
      setMessage("保存失败，请确认设置权限并刷新页面后重试。");
    } finally {
      setSaving(false);
    }
  }

  async function generate() {
    if (request.current || !ready) return;
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setMessage("");
    const timer = window.setTimeout(() => controller.abort(), 90000);
    try {
      const response = await apiFetch(apiUrl("/api/voice/tts"), {
        method: "POST", signal: controller.signal,
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({text: samples[index][1], ...(canCompare ? {voice} : {})}),
      });
      if (!response.ok) throw new Error();
      const blob = await response.blob();
      if (!blob.size || !blob.type.startsWith("audio/")) throw new Error();
      if (!controller.signal.aborted) {
        const src = URL.createObjectURL(blob);
        clips.current.set(voice, src);
        setUrl(src);
      }
    } catch {
      if (request.current === controller)
        setMessage(controller.signal.aborted ? "试听超时，请稍后重试。" : "合成失败，请检查网络、音色和套餐权限。");
    } finally {
      window.clearTimeout(timer);
      if (request.current === controller) {
        request.current = null;
        setPending(false);
      }
    }
  }

  return <section className="mt-4 rounded-xl border border-[var(--lt-line)] p-4 space-y-3" aria-label="课堂试听">
    <h3 className="font-semibold text-sm">课堂试听</h3>
    <p className="text-xs text-[var(--lt-muted)]">{ready
      ? "当前配置 · " + [model?.model || "当前语音模型", model?.voice || "默认音色", (model?.speed ?? 1) + "×"].join(" · ")
      : "请先在快速配置中启用语音合成。"}</p>
    {canCompare && <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">对比音色
        {voices.map(([id, label]) => <button type="button" key={id} disabled={pending || saving}
          className={"lt-btn lt-btn-sm " + (voice === id ? "lt-btn-primary" : "lt-btn-soft")}
          aria-pressed={voice === id} onClick={() => switchSample(index,id)}>
          {label}{id === model?.voice ? " · 默认" : ""}{clips.current.has(id) ? " · 已生成" : ""}
        </button>)}
      </div>
      <p className="text-xs text-[var(--lt-muted)]">同一示例可切换已生成的音色反复听。切换题目会清空试听。音色可用性取决于套餐权限。</p>
      {voice !== model?.voice && url && <button type="button" className="lt-btn lt-btn-soft lt-btn-sm"
        disabled={saving} onClick={() => void save()}>{saving ? "保存中…" : "设为本机默认音色（所有档案）"}</button>}
    </div>}
    <div className="flex flex-wrap gap-2">{samples.map(([label], i) =>
      <button type="button" key={label} className={"lt-btn lt-btn-sm " + (i === index ? "lt-btn-primary" : "lt-btn-soft")}
        aria-pressed={i === index} disabled={pending || saving} onClick={() => {
          if (i !== index) switchSample(i, voice);
        }}>{label}</button>)}</div>
    <p className="text-sm">{samples[index][1]}</p>
    {!url ? <div className="flex flex-wrap items-center gap-2 text-xs">
      <button type="button" disabled={!ready} className="lt-btn lt-btn-primary lt-btn-sm"
        onClick={() => {
          if (!pending) { void generate(); return; }
          request.current?.abort();
          request.current = null;
          setPending(false);
        }}>{pending ? "取消合成" : "生成试听"}</button>
      仅发送上方示例，合成可能消耗额度。
    </div> : <>
      <audio key={url} controls ref={audio} src={url} className="w-full" aria-label="试听音频"
        onPlay={e => {
          const player = e.currentTarget;
          player.playbackRate = rate;
          claimSpeech(owner.current, () => player.pause());
        }}
        onPause={() => releaseSpeech(owner.current)}
        onError={() => { URL.revokeObjectURL(url); clips.current.delete(voice); setUrl(""); setMessage("音频无法播放，请检查输出格式。"); }}/>
      <div className="flex flex-wrap gap-2 items-center text-xs">本地变速，不重新合成
        {[0.85,1,1.15,1.25].map(v => <button type="button" key={v} aria-pressed={v === rate}
          className={"lt-btn lt-btn-sm " + (v === rate ? "lt-btn-primary" : "lt-btn-soft")}
          onClick={() => {setRate(v); if (audio.current) audio.current.playbackRate = v;}}>{v}×</button>)}
      </div>
    </>}
    {message && <p className="text-xs" role="alert">{message}</p>}
  </section>;
}
