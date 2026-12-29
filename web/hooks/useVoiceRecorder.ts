"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { constraints } from "@/lib/voice-device";
import { recognize,voiceTiming } from "@/lib/voice-stream";
import { stopSpeech } from "@/lib/speech-focus";
import { apiFetch, apiUrl } from "@/lib/api";
import { stripAudioMimeParameters } from "@/lib/voice-mime";

export type RecorderState = "idle" | "recording" | "transcribing";

/** Number of waveform bars the overlay draws (matches VoiceRecordOverlay). */
export const RECORD_LEVELS = 44;

/** 单次录音上限：2 分钟；到点自动结束并转写。 */
const MAX_RECORD_MS = 120_000;
/** 客户端与后端 25MB 上限对齐，留 5MB 余量。 */
const MAX_RECORD_BYTES = 20 * 1024 * 1024;

interface BrowserRecognitionResult {
  isFinal?: boolean;
  readonly length: number;
  [index: number]: { transcript: string };
}
interface BrowserRecognitionEvent {
  results: { readonly length: number; [index: number]: BrowserRecognitionResult };
}
interface BrowserRecognition {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: BrowserRecognitionEvent) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  abort?: () => void;
  start: () => void;
  stop: () => void;
}
type BrowserRecognitionCtor = new () => BrowserRecognition;

/**
 * Microphone capture → backend transcription. Records via MediaRecorder, posts
 * the clip to ``/api/voice/stt`` (which uses the admin-configured STT
 * provider), and hands the transcript back through ``onTranscript``.
 *
 * While recording it also publishes `levels` (0..1 per bar) from an
 * AnalyserNode so the UI can draw a live waveform instead of a static badge.
 */
export function useVoiceRecorder(onTranscript: (text: string) => void) {
  const [partial,setPartial]=useState("");
  const [state, setState] = useState<RecorderState>("idle");
  const [error, setError] = useState<string | null>(null);
  // 波形数据放 ref：录音时每秒 ~60 次的采样只驱动浮层自己重绘，
  // 不让整块 ChatComposer 跟着重渲染。
  const levelsRef = useRef<number[]>(new Array(RECORD_LEVELS).fill(0));
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const session = useRef(0);
  const pending = useRef(false);
  const request = useRef<AbortController | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);
  const timerRef = useRef<number | null>(null);
  const recognitionRef = useRef<BrowserRecognition | null>(null);
  const [browserSttAvailable, setBrowserSttAvailable] = useState(false);
  const onTranscriptRef = useRef(onTranscript);
  onTranscriptRef.current = onTranscript;

  const releaseStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }, []);

  const clearRecordingTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  useEffect(() => {
    const w = window as unknown as {
      SpeechRecognition?: BrowserRecognitionCtor;
      webkitSpeechRecognition?: BrowserRecognitionCtor;
    };
    setBrowserSttAvailable(Boolean(w.SpeechRecognition || w.webkitSpeechRecognition));
  }, []);

  const stopMeter = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    const ctx = audioCtxRef.current;
    audioCtxRef.current = null;
    if (ctx && ctx.state !== "closed") void ctx.close().catch(() => undefined);
    levelsRef.current = new Array(RECORD_LEVELS).fill(0);
  }, []);

  const startMeter = useCallback((stream: MediaStream) => {
    try {
      const AudioCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtor) return;
      const ctx = new AudioCtor();
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 128;
      analyser.smoothingTimeConstant = 0.75;
      source.connect(analyser);
      audioCtxRef.current = ctx;
      const bins = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        analyser.getByteFrequencyData(bins);
        // Average the useful low/mid bins into RECORD_LEVELS buckets.
        const usable = Math.max(1, Math.floor(bins.length * 0.6));
        const bucket = usable / RECORD_LEVELS;
        const next: number[] = new Array(RECORD_LEVELS);
        for (let i = 0; i < RECORD_LEVELS; i++) {
          const from = Math.floor(i * bucket);
          const to = Math.max(from + 1, Math.floor((i + 1) * bucket));
          let sum = 0;
          for (let j = from; j < to && j < bins.length; j++) sum += bins[j];
          next[i] = Math.min(1, sum / (to - from) / 200);
        }
        levelsRef.current = next;
        rafRef.current = requestAnimationFrame(tick);
      };
      rafRef.current = requestAnimationFrame(tick);
    } catch {
      /* Visualization is cosmetic; never block recording. */
    }
  }, []);

  const start = useCallback(async () => {
    if (state !== "idle" || pending.current || recorderRef.current || recognitionRef.current || request.current) return;
    setError(null);
    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      setError("当前环境不支持录音，请改用键盘输入。");
      return;
    }
    const id = ++session.current;
    pending.current = true;
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia(constraints());
    } catch {
      if (id !== session.current) return;
      setError("麦克风权限被拒绝，请在系统/浏览器设置里允许后重试。");
      return;
    } finally {
      if (id === session.current) pending.current = false;
    }
    if (id !== session.current) {
      stream.getTracks().forEach(track => track.stop());
      return;
    }
    streamRef.current = stream;
    let recorder: MediaRecorder;
    try {
      recorder = new MediaRecorder(stream);
    } catch {
      releaseStream();
      setError("当前环境不支持这种录音格式，请改用键盘输入。");
      return;
    }
    chunksRef.current = [];
    recorder.ondataavailable = (event) => {
      if (id === session.current && event.data && event.data.size > 0) chunksRef.current.push(event.data);
    };
    recorder.onstop = async () => {
      if (id !== session.current) return;
      recorderRef.current = null;
      clearRecordingTimer();
      const mimeType = stripAudioMimeParameters(recorder.mimeType);
      stopMeter();
      releaseStream();
      const blob = new Blob(chunksRef.current, { type: mimeType });
      chunksRef.current = [];

      if (!blob.size) {
        setError("没有录到声音，请检查麦克风后重试。");
        setState("idle");
        return;
      }
      if (blob.size > MAX_RECORD_BYTES) {
        setError("录音文件过大（超过 20MB），请缩短后重试。");
        setState("idle");
        return;
      }
      setState("transcribing");
      try {
        const controller = new AbortController();
        request.current = controller;
        const ext = mimeType.includes("ogg")
          ? "ogg"
          : mimeType.includes("mp4")
            ? "mp4"
            : "webm";
        const form = new FormData();
        form.append("file", blob, `recording.${ext}`);
        const start=performance.now();
        let seen=false;
        const resp = await apiFetch(apiUrl("/api/voice/stt"), {
          headers:{Accept:"application/x-ndjson"},
          method: "POST",
          body: form,
          signal: controller.signal,
        });
        if (!resp.ok) {
          const detail = (await resp.json().catch(() => null)) as {
            detail?: string;
          } | null;
          throw new Error(
            detail?.detail || `语音转写失败（HTTP ${resp.status}），请检查语音模型配置。`,
          );
        }
        const text=await recognize(resp,controller.signal,value=>{
          if(id!==session.current)return;
          if(!seen){voiceTiming("stt_first_partial",start);seen=true}
          setPartial(value);
        });
        if (id === session.current)voiceTiming("stt_final",start);
        if (id !== session.current) return;
        if (text) onTranscriptRef.current(text);
        else setError("没听清这次录音，请靠近麦克风再说一次。");
      } catch (err) {
        if (id !== session.current) return;
        setError(err instanceof Error ? err.message : "语音转写失败，请重试。");
      } finally {
        if (id === session.current) {
          setPartial("");
          request.current = null;
          setState("idle");
        }
      }
    };
    recorder.onerror = () => {
      if (id !== session.current) return;
      session.current++;
      recorderRef.current = null;
      chunksRef.current = [];
      clearRecordingTimer();
      releaseStream();
      stopMeter();
      setError("录音中断，请检查麦克风后重试。");
      setState("idle");
    };
    try {
      stopSpeech();
      recorder.start();
    } catch {
      releaseStream();
      setError("录音启动失败，请检查麦克风后重试。");
      return;
    }
    recorderRef.current = recorder;
    setState("recording");
    startMeter(stream);
    timerRef.current = window.setTimeout(() => {
      setError("录音已到 2 分钟上限，已自动结束并转写。");
      if (recorder.state !== "inactive") recorder.stop();
    }, MAX_RECORD_MS);
  }, [clearRecordingTimer, releaseStream, startMeter, state, stopMeter]);

  const stop = useCallback(() => {
    clearRecordingTimer();
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.stop(); // fires onstop → transcribe
    }
  }, [clearRecordingTimer]);

  /** 后端 STT 不可用/失败时，改用浏览器自带听写；需要用户再说一次。 */
  const startBrowserFallback = useCallback(() => {
    if (state !== "idle" || pending.current || request.current || recorderRef.current || recognitionRef.current) return false;
    const w = window as unknown as {
      SpeechRecognition?: BrowserRecognitionCtor;
      webkitSpeechRecognition?: BrowserRecognitionCtor;
    };
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Ctor) {
      setError("当前环境不支持系统听写，请改用键盘输入。");
      return false;
    }
    try {
      const id = ++session.current;
      const recognition = new Ctor();
      recognition.lang = String(document.documentElement.lang || "").startsWith("en")
        ? "en-US"
        : "zh-CN";
      recognition.interimResults = true;
      let sent=false;
      recognition.maxAlternatives = 1;
      recognition.onresult = (event) => {
        if (id !== session.current) return;
        let text = "";
        for (let i = 0; i < event.results.length; i += 1) {
          text += event.results[i]?.[0]?.transcript || "";
        }
        const clean = text.trim();
        if(!event.results.length || event.results[event.results.length-1].isFinal===false){
          setPartial(clean);return;
        }
        if (clean && !sent){sent=true;setPartial("");onTranscriptRef.current(clean)}
      };
      recognition.onerror = () => {
        if (id !== session.current) return;
        setError("系统听写失败，请改用键盘输入。");
      };
      recognition.onend = () => {
        if (id !== session.current) return;
        setPartial("");
        recognitionRef.current = null;
        setState("idle");
      };
      recognitionRef.current = recognition;
      setError(null);
      setState("transcribing");
      stopSpeech();
      recognition.start();
      return true;
    } catch {
      recognitionRef.current = null;
      setError("系统听写启动失败，请改用键盘输入。");
      setState("idle");
      return false;
    }
  }, [state]);

  /** Throw the clip away: no transcription, no draft text. */
  const dispose = useCallback(() => {
    session.current++;
    pending.current = false;
    request.current?.abort();
    request.current = null;
    clearRecordingTimer();
    stopMeter();
    const recorder = recorderRef.current;
    recorderRef.current = null;
    chunksRef.current = [];
    releaseStream();
    if (recorder && recorder.state !== "inactive") recorder.stop();
    const recognition = recognitionRef.current;
    recognitionRef.current = null;
    if (recognition) {
      if (recognition.abort) recognition.abort();
      else recognition.stop();
    }
  }, [clearRecordingTimer, releaseStream, stopMeter]);

  const cancel = useCallback(() => {
    dispose();
    setPartial("");
    setState("idle");
  }, [dispose]);

  const toggle = useCallback(() => {
    if (state === "recording") stop();
    else if (state === "idle") void start();
  }, [start, state, stop]);

  useEffect(() => dispose, [dispose]);

  return {
    state,
    partial,
    error,
    levelsRef,
    toggle,
    start,
    stop,
    cancel,
    browserSttAvailable,
    startBrowserFallback,
  };
}
