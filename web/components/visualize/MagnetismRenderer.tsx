"use client";

import { useEffect, useRef, useState } from "react";

export interface MagnetismSpec {
  kind: "magnetism";
  scene: "straight_wire" | "bar_magnet" | "solenoid" | "moving_rod" | "coil";
  title?: string;
  caption?: string;
  current?: number;
  wire_direction?: "up" | "down";
  coil_direction?: "cw" | "ccw";
  invert?: boolean;
  B?: number;
  length?: number;
  speed?: number;
  resistance?: number;
  area?: number;
  rate?: number;
  turns?: number;
  field_direction?: "into" | "out";
  velocity?: "left" | "right";
  trend?: "increase" | "decrease";
  probes?: { at: [number, number]; label?: string }[];
  computed?: { emf?: number; current?: number; force?: number };
}

const W = 680;
const H = 450;
const C = { ink: "#22303f", muted: "#6b7788", wire: "#8a5a2b", field: "#2f6fb3", accent: "#c2532f", green: "#2f8f6b", line: "#d6dde7" };

function Arrow({
  x1, y1, x2, y2, color = C.field, width = 2, dashed = false,
}: { x1: number; y1: number; x2: number; y2: number; color?: string; width?: number; dashed?: boolean }) {
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const head = 8;
  const hx = x2 - Math.cos(angle) * head;
  const hy = y2 - Math.sin(angle) * head;
  const p1 = [hx + Math.cos(angle + Math.PI / 2) * head * 0.45, hy + Math.sin(angle + Math.PI / 2) * head * 0.45];
  const p2 = [hx - Math.cos(angle + Math.PI / 2) * head * 0.45, hy - Math.sin(angle + Math.PI / 2) * head * 0.45];
  return (
    <g>
      <line x1={x1} y1={y1} x2={hx} y2={hy} stroke={color} strokeWidth={width} strokeDasharray={dashed ? "5 4" : undefined} strokeLinecap="round" />
      <polygon points={`${x2},${y2} ${p1[0]},${p1[1]} ${p2[0]},${p2[1]}`} fill={color} />
    </g>
  );
}

function Slider({
  label, value, min, max, step, unit, onChange,
}: { label: string; value: number; min: number; max: number; step: number; unit: string; onChange: (v: number) => void }) {
  const id = label.replace(/\s+/g, "-");
  return (
    <label htmlFor={id} className="flex items-center gap-2 text-[12px] text-[var(--muted-foreground)]">
      <span className="min-w-[72px]">{label}</span>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="flex-1 accent-[var(--primary)]"
      />
      <span className="min-w-[72px] text-right font-semibold tabular-nums text-[var(--foreground)]">
        {value.toFixed(step < 0.1 ? 2 : 1)} {unit}
      </span>
    </label>
  );
}

function Readout({ items }: { items: [string, string][] }) {
  return (
    <div className="grid gap-1.5 sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k} className="flex items-baseline justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[12px]">
          <span className="text-[var(--muted-foreground)]">{k}</span>
          <span className="font-semibold tabular-nums text-[var(--foreground)]">{v}</span>
        </div>
      ))}
    </div>
  );
}

function probeFieldAt(x: number, y: number, source: "ccw" | "cw", wire = true): [number, number] {
  const r2 = x * x + y * y;
  if (r2 < 1e-6) return [0, 0];
  // Tangential field direction around the wire/magnet axis.
  const sign = source === "ccw" ? 1 : -1;
  const tangent: [number, number] = sign ? [-y * sign, x * sign] : [0, 0];
  const mag = wire ? 1 / Math.sqrt(Math.max(r2, 0.04)) : 1 / Math.max(r2, 0.1);
  return [tangent[0] * mag, tangent[1] * mag];
}

/* ── Straight wire (top view: dot/cross + concentric field lines) ─────── */
function StraightWire({ spec }: { spec: MagnetismSpec }) {
  const [current, setCurrent] = useState(spec.current ?? 2);
  const [dir, setDir] = useState<"up" | "down">(spec.wire_direction ?? "up");
  const ccw = dir === "up"; // current up = out of page here = CCW field
  const probes = spec.probes?.length ? spec.probes : [{ at: [0.8, 0] as [number, number], label: "P" }, { at: [0, 0.75] as [number, number], label: "Q" }];
  const cx = W / 2, cy = H / 2;

  return (
    <div className="space-y-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full rounded-xl border border-[var(--border)] bg-[#f7fafe]" role="img" aria-label="通电直导线周围磁场">
        {[70, 118, 166, 214].map((r, i) => (
          <g key={r}>
            <circle cx={cx} cy={cy} r={r} fill="none" stroke={C.field} strokeWidth={i < 2 ? 1.8 : 1.2} opacity={0.8 - i * 0.10} />
            {/* direction tick on each circle */}
            {(() => {
              const a = ccw ? -Math.PI / 3 : Math.PI / 3;
              const x = cx + Math.cos(a) * r, y = cy + Math.sin(a) * r;
              const tx = -Math.sin(a) * (ccw ? 1 : -1), ty = Math.cos(a) * (ccw ? 1 : -1);
              return <Arrow x1={x - tx * 12} y1={y - ty * 12} x2={x + tx * 12} y2={y + ty * 12} color={C.field} width={1.6} />;
            })()}
          </g>
        ))}
        <circle cx={cx} cy={cy} r={16} fill="#fff" stroke={C.wire} strokeWidth={2.4} />
        {dir === "up" ? (
          <circle cx={cx} cy={cy} r={4.5} fill={C.accent} />
        ) : (
          <g stroke={C.accent} strokeWidth={2.4}>
            <line x1={cx - 7} y1={cy - 7} x2={cx + 7} y2={cy + 7} />
            <line x1={cx + 7} y1={cy - 7} x2={cx - 7} y2={cy + 7} />
          </g>
        )}
        {probes.map((p, i) => {
          const sx = cx + p.at[0] * 230, sy = cy - p.at[1] * 230;
          const [vx, vy] = probeFieldAt(p.at[0], p.at[1], ccw ? "ccw" : "cw");
          const len = Math.hypot(vx, vy) || 1;
          const scale = Math.min(44, 16 + current * 4);
          return (
            <g key={i}>
              <circle cx={sx} cy={sy} r={4} fill={C.accent} />
              <Arrow x1={sx} y1={sy} x2={sx + (vx / len) * scale} y2={sy - (vy / len) * scale} color={C.accent} width={2.2} />
              <text x={sx + 7} y={sy - 7} fontSize={12} fontWeight={600} fill={C.ink}>
                {p.label || `P${i + 1}`}
              </text>
            </g>
          );
        })}
        <text x={24} y={26} fontSize={12.5} fill={C.muted}>
          俯视：导线垂直纸面，电流{dir === "up" ? "向外（⊙）" : "向里（⊗）"}，磁感线{ccw ? "逆时针" : "顺时针"}
        </text>
      </svg>
      <div className="space-y-1.5">
        <Slider label="电流 I" value={current} min={0.5} max={10} step={0.5} unit="A" onChange={setCurrent} />
        <button
          type="button"
          onClick={() => setDir((d) => (d === "up" ? "down" : "up"))}
          className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[11.5px] hover:text-[var(--foreground)]"
        >
          反转电流方向
        </button>
      </div>
      <Readout
        items={probes.map((p, i) => [
          `${p.label || `P${i + 1}`} 处磁场`,
          `${(20 * current / Math.max(0.2, Math.hypot(p.at[0], p.at[1]) * 10)).toFixed(2)} μT · ${ccw ? "逆时针" : "顺时针"}`,
        ])}
      />
    </div>
  );
}

/* ── Bar magnet / solenoid field lines ─────────────────────────────────── */
function dipoleField(x: number, y: number, leftN: boolean): [number, number] {
  const n: [number, number] = leftN ? [-0.55, 0] : [0.55, 0];
  const s: [number, number] = leftN ? [0.55, 0] : [-0.55, 0];
  const fieldAt = (pole: [number, number], sign: number): [number, number] => {
    const dx = x - pole[0], dy = y - pole[1];
    const d = Math.max(0.08, Math.hypot(dx, dy));
    return [sign * dx / (d ** 3), sign * dy / (d ** 3)];
  };
  const a = fieldAt(n, 1), b = fieldAt(s, -1);
  return [a[0] + b[0], a[1] + b[1]];
}

function FieldScene({ spec, kind }: { spec: MagnetismSpec; kind: "bar_magnet" | "solenoid" }) {
  const [invert, setInvert] = useState(Boolean(spec.invert) || spec.coil_direction === "cw");
  const [current, setCurrent] = useState(spec.current ?? 2);
  const [turns, setTurns] = useState(spec.turns ?? 12);
  const leftN = !invert;
  const cx = W / 2, cy = H / 2;
  const probes = spec.probes?.length ? spec.probes : [{ at: [0, 0.72] as [number, number], label: "P" }];

  const loops = [
    "M 300 225 C 300 80 500 70 540 150 C 590 245 500 330 380 300",
    "M 300 225 C 280 120 360 85 425 110 C 515 150 530 270 450 320 C 380 360 320 320 300 225",
    "M 300 225 C 250 170 250 280 300 225",
  ];

  return (
    <div className="space-y-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full rounded-xl border border-[var(--border)] bg-[#f8fbff]" role="img" aria-label="磁场与磁感线">
        {loops.map((d, i) => (
          <g key={i}>
            <path d={d} fill="none" stroke={C.field} strokeWidth={1.7} opacity={0.8} />
            <circle cx={i === 0 ? 520 : i === 1 ? 470 : 275} cy={i === 0 ? 190 : i === 1 ? 300 : 185} r={3} fill={C.field} />
          </g>
        ))}
        {kind === "bar_magnet" ? (
          <>
            <rect x={245} y={195} width={190} height={60} rx={8} fill="#fff" stroke="#7a8595" strokeWidth={2} />
            <rect x={leftN ? 245 : 340} y={196} width={leftN ? 95 : 95} height={58} rx={7} fill="#e35b48" opacity={0.85} />
            <text x={leftN ? 282 : 378} y={228} fontSize={19} fontWeight={700} fill="#fff" textAnchor="middle">{leftN ? "N" : "S"}</text>
            <text x={leftN ? 378 : 282} y={228} fontSize={19} fontWeight={700} fill={C.ink} textAnchor="middle">{leftN ? "S" : "N"}</text>
          </>
        ) : (
          <>
            {Array.from({ length: Math.min(12, Math.max(4, Math.round(turns))) }, (_, i) => {
              const x = 255 + (i * 160) / Math.max(1, Math.min(12, Math.max(4, Math.round(turns))) - 1);
              return <ellipse key={i} cx={x} cy={225} rx={20} ry={46} fill="none" stroke={C.wire} strokeWidth={2.2} />;
            })}
            <text x={cx - 70} y={160} fontSize={12.5} fill={C.muted}>线圈电流方向：{invert ? "顺时针" : "逆时针"}</text>
          </>
        )}
        {probes.map((p, i) => {
          const sx = cx + p.at[0] * 230, sy = cy - p.at[1] * 190;
          const [vx, vy] = dipoleField(p.at[0], p.at[1], leftN);
          const len = Math.hypot(vx, vy) || 1;
          return (
            <g key={i}>
              <circle cx={sx} cy={sy} r={4} fill={C.accent} />
              <Arrow x1={sx} y1={sy} x2={sx + (vx / len) * 42} y2={sy - (vy / len) * 42} color={C.accent} width={2.2} />
              <text x={sx + 7} y={sy - 7} fontSize={12} fontWeight={600} fill={C.ink}>{p.label || `P${i + 1}`}</text>
            </g>
          );
        })}
        <text x={24} y={26} fontSize={12.5} fill={C.muted}>
          磁感线在磁体外部从 N 极出发回到 S 极；内部从 S 到 N
        </text>
      </svg>
      {kind === "solenoid" ? (
        <div className="space-y-1.5">
          <Slider label="电流 I" value={current} min={0.5} max={10} step={0.5} unit="A" onChange={setCurrent} />
          <Slider label="匝数 N" value={turns} min={4} max={20} step={1} unit="匝" onChange={setTurns} />
        </div>
      ) : null}
      <button type="button" onClick={() => setInvert((v) => !v)} className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[11.5px] hover:text-[var(--foreground)]">
        反转磁极 / 电流方向
      </button>
      <Readout items={[["磁极", leftN ? "左 N · 右 S" : "左 S · 右 N"], ["探针方向", leftN ? "N→S（外部）" : "S→N（反向）"]]} />
    </div>
  );
}

/* ── Moving rod: EMF = B L v ────────────────────────────────────────────── */
function MovingRod({ spec }: { spec: MagnetismSpec }) {
  const [B, setB] = useState(spec.B ?? 0.5);
  const [length, setLength] = useState(spec.length ?? 0.4);
  const [speed, setSpeed] = useState(spec.speed ?? 1.2);
  const [resistance, setResistance] = useState(spec.resistance ?? 2);
  const [fieldDir, setFieldDir] = useState<"into" | "out">(spec.field_direction ?? "into");
  const [velocity, setVelocity] = useState<"left" | "right">(spec.velocity ?? "right");
  const [pos, setPos] = useState(0.45);
  const [playing, setPlaying] = useState(false);
  const raf = useRef<number | null>(null);
  const last = useRef<number | null>(null);

  useEffect(() => {
    if (!playing) return;
    const step = (t: number) => {
      if (last.current == null) last.current = t;
      const dt = Math.min(0.05, (t - last.current) / 1000);
      last.current = t;
      setPos((p) => {
        const dir = velocity === "right" ? 1 : -1;
        let next = p + dir * Math.min(0.35, 0.12 + speed * 0.04) * dt;
        if (next > 0.85) next = 0.2;
        if (next < 0.15) next = 0.8;
        return next;
      });
      raf.current = requestAnimationFrame(step);
    };
    raf.current = requestAnimationFrame(step);
    return () => {
      if (raf.current) cancelAnimationFrame(raf.current);
      last.current = null;
    };
  }, [playing, speed, velocity]);

  const emf = B * length * speed;
  const current = emf / resistance;
  const force = B * current * length;
  const ccw = (fieldDir === "into") === (velocity === "right");
  const cx = 90 + pos * 500;

  return (
    <div className="space-y-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full rounded-xl border border-[var(--border)] bg-[#f8fbff]" role="img" aria-label="导体棒切割磁感线">
        {Array.from({ length: 7 }, (_, r) =>
          Array.from({ length: 10 }, (_, c) => {
            const x = 70 + c * 60, y = 80 + r * 45;
            return (
              <g key={`${r}-${c}`} stroke="#9db4d6" strokeWidth={1.2}>
                {fieldDir === "into" ? (
                  <g>
                    <line x1={x - 4} y1={y - 4} x2={x + 4} y2={y + 4} />
                    <line x1={x + 4} y1={y - 4} x2={x - 4} y2={y + 4} />
                  </g>
                ) : (
                  <g>
                    <circle cx={x} cy={y} r={2.2} fill="#9db4d6" />
                    <circle cx={x} cy={y} r={4.6} fill="none" />
                  </g>
                )}
              </g>
            );
          })
        )}
        {/* rails and resistor */}
        <line x1={90} y1={140} x2={610} y2={140} stroke={C.wire} strokeWidth={3} />
        <line x1={90} y1={320} x2={610} y2={320} stroke={C.wire} strokeWidth={3} />
        <line x1={90} y1={140} x2={90} y2={200} stroke={C.wire} strokeWidth={3} />
        <line x1={90} y1={260} x2={90} y2={320} stroke={C.wire} strokeWidth={3} />
        <rect x={74} y={200} width={32} height={60} fill="#fff" stroke={C.wire} strokeWidth={2.5} />
        <text x={83} y={236} fontSize={11} fill={C.ink}>R</text>
        {/* moving rod */}
        <line x1={cx} y1={140} x2={cx} y2={320} stroke={C.accent} strokeWidth={5} strokeLinecap="round" />
        <text x={cx - 16} y={128} fontSize={11.5} fill={C.accent} fontWeight={600}>导体棒</text>
        {/* velocity arrow */}
        <Arrow
          x1={cx + (velocity === "right" ? -10 : 10)}
          y1={112}
          x2={cx + (velocity === "right" ? 38 : -38)}
          y2={112}
          color={C.green}
          width={2.2}
        />
        {/* current direction arrows around loop */}
        {ccw ? (
          <>
            <Arrow x1={cx + 5} y1={290} x2={cx + 5} y2={230} color={C.accent} width={1.8} />
            <Arrow x1={cx - 30} y1={140} x2={cx - 70} y2={140} color={C.accent} width={1.8} />
            <Arrow x1={94} y1={270} x2={94} y2={225} color={C.accent} width={1.8} />
          </>
        ) : (
          <>
            <Arrow x1={cx - 5} y1={230} x2={cx - 5} y2={290} color={C.accent} width={1.8} />
            <Arrow x1={cx - 70} y1={140} x2={cx - 30} y2={140} color={C.accent} width={1.8} />
            <Arrow x1={86} y1={225} x2={86} y2={270} color={C.accent} width={1.8} />
          </>
        )}
        <text x={24} y={26} fontSize={12.5} fill={C.muted}>
          磁场{fieldDir === "into" ? "垂直纸面向里（×）" : "垂直纸面向外（•）"}，导体棒向{velocity === "right" ? "右" : "左"}运动
        </text>
      </svg>
      <div className="grid gap-1.5 sm:grid-cols-2">
        <Slider label="磁感应强度 B" value={B} min={0.1} max={3} step={0.1} unit="T" onChange={setB} />
        <Slider label="有效长度 L" value={length} min={0.1} max={2} step={0.1} unit="m" onChange={setLength} />
        <Slider label="速度 v" value={speed} min={0.2} max={10} step={0.2} unit="m/s" onChange={setSpeed} />
        <Slider label="电阻 R" value={resistance} min={0.5} max={10} step={0.5} unit="Ω" onChange={setResistance} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => setPlaying((p) => !p)} className="rounded-md bg-[var(--primary)] px-3 py-1 text-[11.5px] font-medium text-white">
          {playing ? "暂停运动" : "播放运动"}
        </button>
        <button type="button" onClick={() => setFieldDir((d) => (d === "into" ? "out" : "into"))} className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[11.5px]">
          反转磁场方向
        </button>
        <button type="button" onClick={() => setVelocity((v) => (v === "right" ? "left" : "right"))} className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[11.5px]">
          反转运动方向
        </button>
        <button type="button" onClick={() => { setPlaying(false); setPos(0.45); }} className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[11.5px]">
          重置
        </button>
      </div>
      <Readout
        items={[
          ["感应电动势 E = BLv", `${emf.toFixed(2)} V`],
          ["感应电流 I = E/R", `${current.toFixed(2)} A`],
          ["安培力 F = BIL", `${force.toFixed(2)} N`],
          ["回路电流方向", ccw ? "逆时针" : "顺时针"],
        ]}
      />
    </div>
  );
}

/* ── Changing-flux coil: EMF = N A dB/dt ───────────────────────────────── */
function CoilScene({ spec }: { spec: MagnetismSpec }) {
  const [B, setB] = useState(spec.B ?? 1);
  const [area, setArea] = useState(spec.area ?? 0.02);
  const [turns, setTurns] = useState(spec.turns ?? 20);
  const [rate, setRate] = useState(spec.rate ?? 0.5);
  const [resistance, setResistance] = useState(spec.resistance ?? 2);
  const [trend, setTrend] = useState<"increase" | "decrease">(spec.trend ?? "increase");
  const emf = turns * area * rate;
  const current = emf / resistance;
  const ccw = trend === "decrease";
  const cx = W / 2, cy = H / 2;

  return (
    <div className="space-y-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full rounded-xl border border-[var(--border)] bg-[#f8fbff]" role="img" aria-label="线圈磁通变化与感应电流">
        {Array.from({ length: 4 }, (_, i) => (
          <Arrow key={i} x1={170} y1={120 + i * 70} x2={510} y2={120 + i * 70} color={C.field} width={1.8} />
        ))}
        {[0, 1, 2, 3].map((i) => (
          <ellipse key={i} cx={cx} cy={cy} rx={92} ry={122 - i * 9} fill="none" stroke={C.wire} strokeWidth={2.2} opacity={0.85} />
        ))}
        <text x={cx - 58} y={cy + 5} fontSize={13} fontWeight={600} fill={C.ink}>N = {turns} 匝</text>
        <text x={24} y={26} fontSize={12.5} fill={C.muted}>
          穿过线圈的磁场 {trend === "increase" ? "增强" : "减弱"} → 感应电流方向：{trend === "increase" ? "阻碍增强" : "阻碍减弱"}
        </text>
        <Arrow x1={cx + 100} y1={cy - 20} x2={cx + 100} y2={cy + 24} color={C.accent} width={2} />
        <text x={cx + 108} y={cy + 8} fontSize={11} fill={C.accent}>{ccw ? "逆时针" : "顺时针"}</text>
      </svg>
      <div className="grid gap-1.5 sm:grid-cols-2">
        <Slider label="磁感应强度 B" value={B} min={0.1} max={5} step={0.1} unit="T" onChange={setB} />
        <Slider label="面积 A" value={area} min={0.005} max={0.2} step={0.005} unit="m²" onChange={setArea} />
        <Slider label="匝数 N" value={turns} min={1} max={100} step={1} unit="匝" onChange={setTurns} />
        <Slider label="变化率 dB/dt" value={rate} min={0.1} max={5} step={0.1} unit="T/s" onChange={setRate} />
        <Slider label="电阻 R" value={resistance} min={0.5} max={10} step={0.5} unit="Ω" onChange={setResistance} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => setTrend((v) => (v === "increase" ? "decrease" : "increase"))} className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[11.5px]">
          切换磁场增强/减弱
        </button>
      </div>
      <Readout
        items={[
          ["感应电动势 E = N·A·ΔB/Δt", `${emf.toFixed(3)} V`],
          ["感应电流 I = E/R", `${current.toFixed(3)} A`],
          ["原磁场", `B = ${B.toFixed(1)} T，${trend === "increase" ? "增强" : "减弱"}`],
        ]}
      />
    </div>
  );
}

export default function MagnetismRenderer({ spec }: { spec: unknown }) {
  const mag = spec as MagnetismSpec | undefined;
  if (!mag || mag.kind !== "magnetism") return null;
  const scene =
    mag.scene === "straight_wire" ? (
      <StraightWire spec={mag} />
    ) : mag.scene === "bar_magnet" || mag.scene === "solenoid" ? (
      <FieldScene spec={mag} kind={mag.scene} />
    ) : mag.scene === "moving_rod" ? (
      <MovingRod spec={mag} />
    ) : (
      <CoilScene spec={mag} />
    );
  return (
    <figure className="k12-diagram space-y-3" data-diagram="magnetism" data-magnetism-scene={mag.scene} data-verify="pass">
      {mag.title ? <figcaption className="k12-diagram__title">{mag.title}</figcaption> : null}
      {scene}
      {mag.caption ? <figcaption className="k12-diagram__caption">{mag.caption}</figcaption> : null}
    </figure>
  );
}
