"use client";

import { useId, useMemo, useState } from "react";
import { ChoiceCheck } from '../homework/DiagramRenderer/Practice55'
import { evaluateFunctionExpression, sampleFunctionCurve } from "@/lib/function-expr";

export interface FunctionLabParameter {
  name: string;
  symbol?: string;
  value: number;
  min: number;
  max: number;
  step: number;
  description?: string;
}

export interface FunctionLabSpec {
  kind: "function-lab";
  title?: string;
  caption?: string;
  expression: string;
  xRange: [number, number];
  yRange?: [number, number] | null;
  xLabel?: string;
  yLabel?: string;
  parameters?: FunctionLabParameter[];
}

const W = 680;
const H = 440;
const PAD = { l: 56, r: 24, t: 24, b: 46 };

function trimNumber(value: number, digits = 2): string {
  if (!Number.isFinite(value)) return "—";
  const fixed = value.toFixed(digits);
  return fixed.replace(/\.?0+$/, "") || "0";
}

function niceStep(span: number, count: number): number {
  const rough = Math.max(1e-9, span / Math.max(1, count));
  const power = Math.pow(10, Math.floor(Math.log10(rough)));
  const scaled = rough / power;
  const factor = scaled <= 1 ? 1 : scaled <= 2 ? 2 : scaled <= 5 ? 5 : 10;
  return factor * power;
}

export default function FunctionLabRenderer({ spec }: { spec: unknown }) {
  return <FunctionExperiment key={JSON.stringify(spec)} spec={spec} />;
}

function FunctionExperiment({ spec }: { spec: unknown }) {
  const lab = spec as FunctionLabSpec | undefined;
  const defaults = useMemo(() => {
    const out: Record<string, number> = {};
    for (const item of lab?.parameters ?? []) out[item.name] = item.value;
    return out;
  }, [lab?.parameters]);
  const [values, setValues] = useState<Record<string, number>>(defaults);
  const [probe, setProbe] = useState<number | null>(null);
  const [baseline, setBaseline] = useState<typeof values | null>(null);
  const clip = useId().replace(/:/g, "");
  const xRange = lab?.xRange ?? [-6, 6];
  const curve = useMemo(() => {
    if (!lab?.expression) return [];
    return sampleFunctionCurve(lab.expression, xRange[0], xRange[1], values, 181);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lab?.expression, xRange[0], xRange[1], JSON.stringify(values)]);

  const reference = useMemo(() => baseline && lab?.expression
    ? sampleFunctionCurve(lab.expression, xRange[0], xRange[1], baseline, 181) : [],
    [baseline, lab?.expression, xRange[0], xRange[1]]);
  const bounds = useMemo(() => {
    if (lab?.yRange) return lab.yRange;
    const ys = [...curve, ...reference].flatMap((segment) => segment.map((point) => point[1]));
    if (!ys.length) return [-5, 5] as [number, number];
    let min = Math.min(...ys, 0);
    let max = Math.max(...ys, 0);
    const span = Math.max(1e-6, max - min);
    min -= span * 0.12;
    max += span * 0.12;
    return [min, max] as [number, number];
  }, [curve, reference, lab?.yRange]);

  const [xMin, xMax] = xRange;
  const [yMin, yMax] = bounds;
  const spanX = Math.max(1e-9, xMax - xMin);
  const spanY = Math.max(1e-9, yMax - yMin);
  const plotW = W - PAD.l - PAD.r;
  const plotH = H - PAD.t - PAD.b;
  const px = (x: number) => PAD.l + ((x - xMin) / spanX) * plotW;
  const py = (y: number) => PAD.t + plotH - ((y - yMin) / spanY) * plotH;

  const xTicks = 6;
  const yTicks = 5;
  const xStep = niceStep(spanX, xTicks);
  const yStep = niceStep(spanY, yTicks);
  const xTickStart = Math.ceil(xMin / xStep) * xStep;
  const yTickStart = Math.ceil(yMin / yStep) * yStep;

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!lab?.expression) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const sx = ((e.clientX - rect.left) / rect.width) * W;
    const x = xMin + ((sx - PAD.l) / plotW) * spanX;
    if (x >= xMin && x <= xMax) setProbe(x);
  };
  const at = probe ?? Math.max(xMin, Math.min(0, xMax));
  const read = (params: typeof values | null) => {
    if (!params || !lab?.expression) return null;
    try {
      const y = evaluateFunctionExpression(lab.expression, at, params);
      return Number.isFinite(y) ? y : null;
    } catch { return null; }
  };
  const currentY = read(values);
  const originalY = read(baseline);
  const hover = currentY !== null && currentY >= yMin && currentY <= yMax ? {x:at,y:currentY} : null;
  const show = (y: number | null) => y === null ? "无定义" : trimNumber(y, 3) + (y < yMin || y > yMax ? "（图外）" : "");

  if (!lab || lab.kind !== "function-lab") return null;

  return (
    <figure className="k12-diagram space-y-2" data-diagram="function-lab" data-verify="pass">
      {lab.title ? <figcaption className="k12-diagram__title">{lab.title}</figcaption> : null}
      <div className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[#fbfcff]">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="min-w-[620px] w-full cursor-crosshair select-none"
          role="img"
          aria-label={lab.title || "函数图像参数实验室"}
          onMouseMove={onMove}

        >
          <rect x={PAD.l} y={PAD.t} width={plotW} height={plotH} fill="#f9fbff" stroke="#d8e0ea" rx={6} />

          {Array.from({ length: 16 }, (_, i) => {
            const x = xTickStart + i * xStep;
            if (x > xMax + 1e-9) return null;
            return (
              <g key={`gx-${i}`}>
                <line x1={px(x)} x2={px(x)} y1={PAD.t} y2={PAD.t + plotH} stroke="#e6ecf4" strokeWidth={0.8} />
                <text x={px(x)} y={H - PAD.b + 17} textAnchor="middle" fontSize={10.5} fill="#6e7b8a">
                  {trimNumber(x, 2)}
                </text>
              </g>
            );
          })}
          {Array.from({ length: 16 }, (_, i) => {
            const y = yTickStart + i * yStep;
            if (y > yMax + 1e-9) return null;
            return (
              <g key={`gy-${i}`}>
                <line x1={PAD.l} x2={PAD.l + plotW} y1={py(y)} y2={py(y)} stroke="#e6ecf4" strokeWidth={0.8} />
                <text x={PAD.l - 8} y={py(y) + 4} textAnchor="end" fontSize={10.5} fill="#6e7b8a">
                  {trimNumber(y, 2)}
                </text>
              </g>
            );
          })}

          {yMin <= 0 && yMax >= 0 ? (
            <line x1={PAD.l} x2={PAD.l + plotW} y1={py(0)} y2={py(0)} stroke="#7c8998" strokeWidth={1.8} />
          ) : null}
          {xMin <= 0 && xMax >= 0 ? (
            <line x1={px(0)} x2={px(0)} y1={PAD.t} y2={PAD.t + plotH} stroke="#7c8998" strokeWidth={1.8} />
          ) : null}
          <text x={PAD.l + plotW / 2} y={H - 10} textAnchor="middle" fontSize={11.5} fill="#536170">
            {lab.xLabel || "x"}
          </text>
          <text x={14} y={PAD.t + plotH / 2} textAnchor="middle" fontSize={11.5} fill="#536170" transform={`rotate(-90 14 ${PAD.t + plotH / 2})`}>
            {lab.yLabel || "y"}
          </text>

          <defs><clipPath id={clip}><rect x={PAD.l} y={PAD.t} width={plotW} height={plotH}/></clipPath></defs>
          <g clipPath={`url(#${clip})`}>
          {reference.map((segment, i) => <polyline key={i} stroke="#b45309" strokeDasharray="6 4" strokeWidth={2} fill="none"
            points={segment.map(([x,y]) => px(x)+","+py(y)).join(" ")}/>)}
          {curve.map((segment, index) => {
            const d = segment
              .map(([x, y], pointIndex) => `${pointIndex === 0 ? "M" : "L"}${px(x).toFixed(1)} ${py(y).toFixed(1)}`)
              .join(" ");
            return (
              <path
                key={`curve-${index}`}
                d={d}
                fill="none"
                stroke="#1d5bd8"
                strokeWidth={2.6}
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            );
          })}

          {originalY !== null && <circle cx={px(at)} cy={py(originalY)} r={5} fill="#b45309"/>}
          </g>
          {curve.length === 0 ? (
            <text x={PAD.l + plotW / 2} y={PAD.t + plotH / 2} textAnchor="middle" fontSize={13} fill="#8a95a3">
              当前参数下 xRange 内没有实数图像
            </text>
          ) : null}

          {hover ? (
            <g>
              <line x1={px(hover.x)} x2={px(hover.x)} y1={PAD.t} y2={PAD.t + plotH} stroke="#d0562f" strokeWidth={1} strokeDasharray="4 4" />
              <line x1={PAD.l} x2={PAD.l + plotW} y1={py(hover.y)} y2={py(hover.y)} stroke="#d0562f" strokeWidth={1} strokeDasharray="4 4" />
              <circle cx={px(hover.x)} cy={py(hover.y)} r={4.2} fill="#d0562f" stroke="#fff" strokeWidth={1.5} />
              <rect
                x={Math.min(W - PAD.r - 156, Math.max(PAD.l + 4, px(hover.x) + 8))}
                y={Math.max(PAD.t + 4, py(hover.y) - 30)}
                width={148}
                height={24}
                rx={6}
                fill="rgba(255,255,255,0.94)"
                stroke="#d8d2c5"
              />
              <text
                x={Math.min(W - PAD.r - 150, Math.max(PAD.l + 10, px(hover.x) + 14))}
                y={Math.max(PAD.t + 20, py(hover.y) - 14)}
                fontSize={11.5}
                fill="#22303f"
              >
                x={trimNumber(hover.x, 2)}, y={trimNumber(hover.y, 2)}
              </text>
            </g>
          ) : null}
        </svg>
      </div>

      <div className="flex flex-wrap items-center gap-3 text-xs">
        <button type="button" className="rounded-md border px-3 py-2" onClick={() => setBaseline(baseline ? null : {...values})}>
          {baseline ? "取消对照" : "保留当前曲线"}
        </button>
        <label className="flex items-center gap-2">取点 x
          <input type="range" min={xMin} max={xMax} step={spanX / 200} value={at} onChange={e => setProbe(Number(e.target.value))}/>
          {trimNumber(at,3)}
        </label>
        <output className="tabular-nums">当前值 {show(currentY)}{baseline && " · 虚线原值 " + show(originalY)}
          {currentY !== null && originalY !== null && " · Δy ≈ " + trimNumber(currentY-originalY,3)}
        </output>
      </div>
      {baseline && currentY!==null && originalY!==null && <ChoiceCheck
        key={JSON.stringify([at,currentY,originalY])} prompt={"在 x = "+trimNumber(at,3)+" 处，实线的函数值与虚线相比如何？"}
        choices={["更大","更小","相同"]} answer={currentY===originalY?"相同":currentY>originalY?"更大":"更小"}
        hint="沿同一条竖线找两条曲线，位置越高，函数值越大。"
        reason={"实线值 "+currentY+"，虚线值 "+originalY+"。换个横坐标再比较。"}/>}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--muted)]/50 px-3 py-2 text-[12px]">
        <span className="font-medium">
          y = <span className="font-mono text-[#1d4f9e]">{lab.expression}</span>
        </span>
        <span className="flex flex-wrap gap-2 text-[11px] text-[var(--muted-foreground)]">
          {(lab.parameters ?? []).map((parameter) => (
            <span key={parameter.name} className="font-mono">
              {parameter.symbol || parameter.name} = {trimNumber(values[parameter.name] ?? parameter.value, 2)}
            </span>
          ))}
          {hover ? <span>x = {trimNumber(hover.x, 2)}，y = {trimNumber(hover.y, 2)}</span> : null}
        </span>
      </div>

      {(lab.parameters ?? []).length ? (
        <div className="grid grid-cols-1 gap-2 rounded-lg border border-[var(--border)] p-3 sm:grid-cols-2">
          {(lab.parameters ?? []).map((parameter) => {
            const current = values[parameter.name] ?? parameter.value;
            return (
              <label key={parameter.name} className="flex items-center gap-2 text-[11px]">
                <span className="w-24 shrink-0 text-[var(--muted-foreground)]">
                  {parameter.description || `参数 ${parameter.symbol || parameter.name}`}
                </span>
                <input
                  type="range"
                  min={parameter.min}
                  max={parameter.max}
                  step={parameter.step}
                  value={current}
                  aria-label={`参数 ${parameter.symbol || parameter.name}`}
                  onChange={(e) => {
                    const next = Number(e.target.value);
                    setValues((prev) => ({ ...prev, [parameter.name]: next }));
                  }}
                  className="min-w-0 flex-1"
                />
                <span className="w-14 text-right font-medium tabular-nums">
                  {trimNumber(current, 2)}
                </span>
              </label>
            );
          })}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--muted-foreground)]">
        <span>
          x ∈ [{trimNumber(xMin, 2)}, {trimNumber(xMax, 2)}] · 拖动参数观察图像变化 · 鼠标悬停读数
        </span>
        <button
          type="button"
          onClick={() => { setValues({ ...defaults }); setProbe(null); setBaseline(null); }}
          className="rounded-md border border-[var(--border)] px-2 py-1 hover:text-[var(--foreground)]"
        >
          重置参数
        </button>
      </div>
      {lab.caption ? <figcaption className="k12-diagram__caption">{lab.caption}</figcaption> : null}
    </figure>
  );
}
