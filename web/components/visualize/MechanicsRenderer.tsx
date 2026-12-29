"use client";

import { useEffect, useMemo, useRef, useState } from "react";

export interface MechanicsSpec {
  kind: "mechanics";
  scene: "projectile";
  title?: string;
  caption?: string;
  v0: number;
  angle: number;
  height: number;
  gravity: number;
  computed?: {
    vx?: number;
    vy?: number;
    flight_time?: number;
    range?: number;
    max_height?: number;
    impact_speed?: number;
  };
}

const W = 700;
const H = 430;
const PAD = { left: 58, right: 28, top: 30, bottom: 52 };

export default function MechanicsRenderer({ spec }: { spec: unknown }) {
  const mechanics = spec as MechanicsSpec | undefined;
  const [v0, setV0] = useState(mechanics?.v0 ?? 20);
  const [angle, setAngle] = useState(mechanics?.angle ?? 45);
  const [height, setHeight] = useState(mechanics?.height ?? 0);
  const [gravity, setGravity] = useState(mechanics?.gravity ?? 9.8);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const rafRef = useRef<number | null>(null);
  const lastTsRef = useRef<number | null>(null);

  const physics = useMemo(() => {
    const theta = (angle * Math.PI) / 180;
    const vx = v0 * Math.cos(theta);
    const vy = v0 * Math.sin(theta);
    const flightTime = (vy + Math.sqrt(Math.max(0, vy * vy + 2 * gravity * height))) / Math.max(0.01, gravity);
    const range = vx * flightTime;
    const maxHeight = height + (vy * vy) / (2 * Math.max(0.01, gravity));
    const impactSpeed = Math.sqrt(vx * vx + Math.max(0, vy - gravity * flightTime) ** 2);
    return { vx, vy, flightTime, range, maxHeight, impactSpeed };
  }, [v0, angle, height, gravity]);

  const safeTime = Math.min(time, Math.max(0, physics.flightTime));
  const currentY = height + physics.vy * safeTime - 0.5 * gravity * safeTime * safeTime;
  const currentX = physics.vx * safeTime;
  const currentVy = physics.vy - gravity * safeTime;

  useEffect(() => {
    if (!playing) {
      lastTsRef.current = null;
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
      return;
    }
    const tick = (ts: number) => {
      if (lastTsRef.current === null) lastTsRef.current = ts;
      const dt = Math.min(0.05, Math.max(0, (ts - lastTsRef.current) / 1000));
      lastTsRef.current = ts;
      setTime((prev) => {
        const next = prev + dt * 0.75;
        if (next >= physics.flightTime) {
          setPlaying(false);
          return physics.flightTime;
        }
        return next;
      });
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
      lastTsRef.current = null;
    };
  }, [playing, physics.flightTime]);

  const resetMotion = (next?: Partial<{ v0: number; angle: number; height: number; gravity: number }>) => {
    if (next?.v0 !== undefined) setV0(next.v0);
    if (next?.angle !== undefined) setAngle(next.angle);
    if (next?.height !== undefined) setHeight(next.height);
    if (next?.gravity !== undefined) setGravity(next.gravity);
    setTime(0);
    setPlaying(false);
  };

  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const axisMaxX = Math.max(10, physics.range * 1.08);
  const axisMaxY = Math.max(5, physics.maxHeight * 1.18);
  const xOf = (x: number) => PAD.left + (Math.max(0, x) / axisMaxX) * plotW;
  const yOf = (y: number) => PAD.top + plotH - (Math.max(0, y) / axisMaxY) * plotH;

  const trajectory = useMemo(() => {
    const samples = 120;
    const points: Array<[number, number]> = [];
    const duration = Math.max(0.001, physics.flightTime);
    for (let i = 0; i <= samples; i++) {
      const t = (i / samples) * duration;
      const x = physics.vx * t;
      const y = Math.max(0, height + physics.vy * t - 0.5 * gravity * t * t);
      points.push([xOf(x), yOf(y)]);
    }
    return points;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [physics.flightTime, physics.vx, physics.vy, gravity, height, axisMaxX, axisMaxY]);

  const pathD = trajectory.map(([x, y], index) => `${index === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const apexTime = physics.vy / Math.max(0.01, gravity);
  const apexX = physics.vx * apexTime;
  const apexY = height + (physics.vy * physics.vy) / (2 * Math.max(0.01, gravity));

  const arrow = (x: number, y: number, dx: number, dy: number, color: string, label: string) => {
    const length = Math.hypot(dx, dy);
    if (length < 4) return null;
    const ex = x + dx;
    const ey = y + dy;
    const ux = dx / length;
    const uy = dy / length;
    const nx = -uy;
    const ny = ux;
    const head = 7;
    const points = [
      `${ex},${ey}`,
      `${ex - ux * head + nx * head * 0.5},${ey - uy * head + ny * head * 0.5}`,
      `${ex - ux * head - nx * head * 0.5},${ey - uy * head - ny * head * 0.5}`,
    ].join(" ");
    return (
      <g>
        <line x1={x} y1={y} x2={ex} y2={ey} stroke={color} strokeWidth={2} />
        <polygon points={points} fill={color} />
        <text x={ex + 5} y={ey - 5} fontSize={11} fill={color} fontWeight={600}>
          {label}
        </text>
      </g>
    );
  };

  if (!mechanics || mechanics.kind !== "mechanics") return null;

  const px = xOf(currentX);
  const py = yOf(Math.max(0, currentY));
  const speedScale = 2.2;
  const vxArrowLen = physics.vx * speedScale;
  const vyArrowLen = -currentVy * speedScale;

  return (
    <figure className="k12-diagram space-y-2" data-diagram="mechanics" data-mechanics-scene="projectile" data-verify="pass">
      {mechanics.title ? <figcaption className="k12-diagram__title">{mechanics.title}</figcaption> : null}
      <div className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[#fbfcfe]">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="min-w-[620px] w-full select-none"
          role="img"
          aria-label={mechanics.title || "抛体运动实验"}
        >
          <defs>
            <linearGradient id="mech-sky" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#f7fbff" />
              <stop offset="100%" stopColor="#eef4ef" />
            </linearGradient>
          </defs>
          <rect x={PAD.left} y={PAD.top} width={plotW} height={plotH} rx={8} fill="url(#mech-sky)" stroke="#d5dfe8" />

          {Array.from({ length: 6 }, (_, i) => {
            const k = i / 5;
            const x = PAD.left + k * plotW;
            const y = PAD.top + plotH;
            return (
              <g key={`gx-${i}`}>
                <line x1={x} x2={x} y1={PAD.top} y2={y} stroke="#e5ebf1" strokeWidth={0.8} />
                <text x={x} y={y + 18} textAnchor="middle" fontSize={10.5} fill="#728090">
                  {(k * axisMaxX).toFixed(1)}
                </text>
              </g>
            );
          })}
          {Array.from({ length: 5 }, (_, i) => {
            const k = i / 4;
            const y = PAD.top + plotH - k * plotH;
            return (
              <g key={`gy-${i}`}>
                <line x1={PAD.left} x2={PAD.left + plotW} y1={y} y2={y} stroke="#e5ebf1" strokeWidth={0.8} />
                <text x={PAD.left - 8} y={y + 4} textAnchor="end" fontSize={10.5} fill="#728090">
                  {(k * axisMaxY).toFixed(1)}
                </text>
              </g>
            );
          })}

          <line x1={PAD.left} x2={PAD.left + plotW} y1={PAD.top + plotH} y2={PAD.top + plotH} stroke="#8b98a6" strokeWidth={1.8} />
          <line x1={PAD.left} x2={PAD.left} y1={PAD.top} y2={PAD.top + plotH} stroke="#8b98a6" strokeWidth={1.8} />
          <text x={PAD.left + plotW / 2} y={H - 12} textAnchor="middle" fontSize={11.5} fill="#536170">
            水平距离 x / m
          </text>
          <text x={14} y={PAD.top + plotH / 2} textAnchor="middle" fontSize={11.5} fill="#536170" transform={`rotate(-90 14 ${PAD.top + plotH / 2})`}>
            高度 y / m
          </text>

          {height > 0 ? (
            <rect
              x={PAD.left - 2}
              y={yOf(height)}
              width={34}
              height={Math.max(2, PAD.top + plotH - yOf(height))}
              rx={3}
              fill="#c9b79c"
              stroke="#a58e70"
            />
          ) : null}

          <path d={pathD} fill="none" stroke="#d0562f" strokeWidth={2.4} strokeDasharray="7 4" />
          {physics.flightTime > 0 && Number.isFinite(apexY) ? (
            <g>
              <circle cx={xOf(apexX)} cy={yOf(apexY)} r={3.5} fill="#2e7d54" />
              <text x={xOf(apexX) + 7} y={yOf(apexY) - 6} fontSize={10.5} fill="#226146">
                最高点 {apexY.toFixed(1)} m
              </text>
            </g>
          ) : null}
          {physics.range > 0 ? (
            <g>
              <circle cx={xOf(physics.range)} cy={yOf(0)} r={4} fill="#d0562f" />
              <text x={xOf(physics.range) - 6} y={yOf(0) - 9} textAnchor="end" fontSize={10.5} fill="#a13f21">
                落点 {physics.range.toFixed(1)} m
              </text>
            </g>
          ) : null}

          <circle cx={px} cy={py} r={7} fill="#1d5bd8" stroke="#fff" strokeWidth={2.2} />
          {arrow(px, py, vxArrowLen, 0, "#1d5bd8", "vx")}
          {arrow(px, py, 0, vyArrowLen, "#2e7d54", "vy")}
        </svg>
      </div>

      <div className="grid grid-cols-2 gap-2 rounded-lg border border-[var(--border)] bg-[var(--muted)]/50 p-3 text-[11px] sm:grid-cols-4">
        <div>
          <div className="text-[var(--muted-foreground)]">飞行时间</div>
          <div className="font-semibold tabular-nums">{physics.flightTime.toFixed(2)} s</div>
        </div>
        <div>
          <div className="text-[var(--muted-foreground)]">水平射程</div>
          <div className="font-semibold tabular-nums">{physics.range.toFixed(2)} m</div>
        </div>
        <div>
          <div className="text-[var(--muted-foreground)]">最大高度</div>
          <div className="font-semibold tabular-nums">{physics.maxHeight.toFixed(2)} m</div>
        </div>
        <div>
          <div className="text-[var(--muted-foreground)]">落地速度</div>
          <div className="font-semibold tabular-nums">{physics.impactSpeed.toFixed(2)} m/s</div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-2 rounded-lg border border-[var(--border)] p-3 sm:grid-cols-2">
        {[
          { label: "初速度 v₀", unit: "m/s", min: 1, max: 60, step: 1, value: v0, set: (n: number) => resetMotion({ v0: n }) },
          { label: "抛射角 θ", unit: "°", min: 0, max: 90, step: 1, value: angle, set: (n: number) => resetMotion({ angle: n }) },
          { label: "初始高度 h", unit: "m", min: 0, max: 30, step: 0.5, value: height, set: (n: number) => resetMotion({ height: n }) },
          { label: "重力加速度 g", unit: "m/s²", min: 1, max: 20, step: 0.1, value: gravity, set: (n: number) => resetMotion({ gravity: n }) },
        ].map((control) => (
          <label key={control.label} className="flex items-center gap-2 text-[11px]">
            <span className="w-24 shrink-0 text-[var(--muted-foreground)]">{control.label}</span>
            <input
              type="range"
              min={control.min}
              max={control.max}
              step={control.step}
              value={control.value}
              aria-label={control.label}
              onChange={(e) => control.set(Number(e.target.value))}
              className="min-w-0 flex-1"
            />
            <span className="w-16 text-right font-medium tabular-nums">
              {control.value.toFixed(control.step < 1 ? 1 : 0)} {control.unit}
            </span>
          </label>
        ))}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--muted-foreground)]">
        <span>
          当前 t = {safeTime.toFixed(2)} s · x = {currentX.toFixed(2)} m · y = {Math.max(0, currentY).toFixed(2)} m
          · vx = {physics.vx.toFixed(2)} m/s · vy = {currentVy.toFixed(2)} m/s
        </span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              if (safeTime >= physics.flightTime - 1e-6) setTime(0);
              setPlaying((value) => !value);
            }}
            className="rounded-md border border-[var(--border)] px-2 py-1 hover:text-[var(--foreground)]"
          >
            {playing ? "暂停" : safeTime >= physics.flightTime - 1e-6 ? "重播" : "播放"}
          </button>
          <button
            type="button"
            onClick={() => resetMotion()}
            className="rounded-md border border-[var(--border)] px-2 py-1 hover:text-[var(--foreground)]"
          >
            重置
          </button>
        </div>
      </div>
      {mechanics.caption ? <figcaption className="k12-diagram__caption">{mechanics.caption}</figcaption> : null}
    </figure>
  );
}
