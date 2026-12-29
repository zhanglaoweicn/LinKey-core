"use client";
/**
 * 录音浮层（2026-11-22）。
 *
 * 点麦克风后，整条输入框换成图例里的蓝色录音条：左侧圆形 X 取消、
 * 中间随麦克风起伏的波形、右侧圆形 ↑ 结束并发送。
 * 波形来自 useVoiceRecorder 的 AnalyserNode 采样（44 段，0..1）。
 */

import { useEffect, useRef, useState, type MutableRefObject } from "react";
import { ArrowUp, X } from "lucide-react";

/** 与 useVoiceRecorder 的采样段数一致（44 段，0..1）。 */
const WAVEFORM_SEGMENTS = 44;

export default function VoiceRecordOverlay({
  levelsRef,
  onCancel,
  onSend,
}: {
  levelsRef: MutableRefObject<number[]>;
  onCancel: () => void;
  onSend: () => void;
}) {
  // 只在浮层内部按帧读取波形，避免父组件因音量变化重渲染。
  // 初值不读 ref（渲染期读 ref 在并发渲染下不可靠）：先给一条等长的静默
  // 波形，第一帧 rAF 就会用真实采样覆盖，视觉上不会跳。
  const [levels, setLevels] = useState<number[]>(() => new Array(WAVEFORM_SEGMENTS).fill(0.06));
  const rafRef = useRef<number | null>(null);
  useEffect(() => {
    const tick = () => {
      setLevels(levelsRef.current.slice());
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    };
  }, [levelsRef]);

  return (
    <div className="absolute inset-0 z-30 overflow-hidden rounded-[26px]">
      {/* 底：深海蓝到亮蓝的径向渐变，边缘压暗，中间偏右最亮 */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(120% 180% at 62% -20%, #3d7bff 0%, #2b5fe0 28%, #1b3a9e 58%, #0c1c4a 100%)",
        }}
      />
      {/* 顶部一层柔光，模拟图例里右上角的高光 */}
      <div
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(60% 90% at 55% 0%, rgba(255,255,255,0.22) 0%, rgba(255,255,255,0) 70%)",
        }}
      />

      <div className="relative flex h-full min-h-[76px] items-center gap-4 px-5 py-3">
        <button
          type="button"
          onClick={onCancel}
          aria-label="取消录音"
          className="grid h-11 w-11 flex-none place-items-center rounded-full bg-white/25 text-white shadow-[0_2px_10px_rgba(4,12,40,0.28)] backdrop-blur-[2px] transition hover:bg-white/35 active:scale-95"
        >
          <X size={20} strokeWidth={2.2} />
        </button>

        <div className="flex min-w-0 flex-1 items-center justify-center gap-[3px] overflow-hidden">
          {levels.map((level, index) => {
            // 两侧自然衰减，中间更活跃；最低保留 3px，视觉上始终是一条连续波形。
            const falloff = 1 - Math.abs(index - (levels.length - 1) / 2) / (levels.length * 0.72);
            const height = 3 + Math.round(Math.max(0.08, level) * 26 * Math.max(0.35, falloff));
            return (
              <span
                key={index}
                className="w-[2px] flex-none rounded-full bg-white"
                style={{
                  height,
                  opacity: 0.35 + Math.min(0.65, level * 1.5),
                }}
              />
            );
          })}
        </div>

        <button
          type="button"
          onClick={onSend}
          aria-label="结束录音并发送"
          className="grid h-11 w-11 flex-none place-items-center rounded-full bg-white/30 text-white shadow-[0_2px_10px_rgba(4,12,40,0.28)] backdrop-blur-[2px] transition hover:bg-white/40 active:scale-95"
        >
          <ArrowUp size={20} strokeWidth={2.4} />
        </button>
      </div>
    </div>
  );
}
