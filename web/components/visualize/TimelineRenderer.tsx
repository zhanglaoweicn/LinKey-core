"use client";

import { useMemo, useState } from "react";

export interface TimelineEvent {
  id: string;
  label: string;
  start_year: number;
  end_year: number;
  description?: string;
  category?: string;
  importance?: number;
}

export interface TimelineEra {
  label: string;
  start_year: number;
  end_year: number;
  color?: string;
}

export interface TimelineSpec {
  kind: "timeline";
  title?: string;
  caption?: string;
  orientation?: "horizontal" | "vertical";
  events: TimelineEvent[];
  eras?: TimelineEra[];
  computed?: { min_year?: number; max_year?: number; event_count?: number };
}

const W = 920;
const H = 430;
const PAD_X = 64;
const AXIS_Y = 220;

function formatYear(year: number): string {
  if (year < 0) return `前${Math.abs(year)}年`;
  if (year === 0) return "年份待核实";
  return `${year}年`;
}

function niceStep(span: number, targetTicks = 7): number {
  const rough = Math.max(1, span / Math.max(1, targetTicks));
  const power = Math.pow(10, Math.floor(Math.log10(rough)));
  const scaled = rough / power;
  const factor = scaled <= 1 ? 1 : scaled <= 2 ? 2 : scaled <= 5 ? 5 : 10;
  return factor * power;
}

function tickLabel(year: number, step: number): string {
  if (year < 0) return `前${Math.abs(year)}`;
  if (year === 0) return "";
  if (step < 1) return String(year);
  return String(year);
}

export default function TimelineRenderer({ spec }: { spec: unknown }) {
  const timeline = spec as TimelineSpec | undefined;
  const events = useMemo(
    () => (Array.isArray(timeline?.events) ? [...timeline.events].sort((a, b) => a.start_year - b.start_year) : []),
    [timeline],
  );
  const eras = Array.isArray(timeline?.eras) ? timeline.eras : [];
  const [selectedId, setSelectedId] = useState<string | null>(events[0]?.id ?? null);
  const [guided, setGuided] = useState(false);
  const index = Math.max(0, events.findIndex(event => event.id === selectedId));
  const selected = events[index];
  const choose = (i: number) => {
    setGuided(true);
    setSelectedId(events[i].id);
  };

  if (!timeline || timeline.kind !== "timeline") return null;
  if (events.length === 0) {
    return (
      <figure className="k12-diagram" data-diagram="timeline">
        <div className="rounded-xl border border-[var(--border)] p-4 text-sm text-[var(--muted-foreground)]">
          时间轴暂无事件数据。
        </div>
      </figure>
    );
  }

  const minYear = Math.min(
    ...events.map((event) => event.start_year),
    ...eras.map((era) => era.start_year),
  );
  const maxYear = Math.max(
    ...events.map((event) => event.end_year),
    ...eras.map((era) => era.end_year),
  );
  // Historical dates jump from 1 BCE to 1 CE.
  const serial = (year: number) => year < 0 ? year + 1 : year;
  const rawSpan = Math.max(1, serial(maxYear) - serial(minYear));
  const padYears = Math.max(1, rawSpan * 0.07);
  const lo = serial(minYear) - padYears;
  const hi = serial(maxYear) + padYears;
  const span = Math.max(1, hi - lo);
  const plotW = W - PAD_X * 2;
  const xOf = (year: number) => PAD_X + ((serial(year) - lo) / span) * plotW;

  const step = niceStep(span);
  const tickStart = Math.ceil(lo / step) * step;
  const ticks: number[] = [];
  for (let year = tickStart; year <= hi + 1e-9; year += step) {
    ticks.push(year <= 0 ? year - 1 : year);
    if (ticks.length > 16) break;
  }

  return (
    <figure className="k12-diagram space-y-2" data-diagram="timeline" data-verify="pass">
      {timeline.title ? <figcaption className="k12-diagram__title">{timeline.title}</figcaption> : null}
      {events.length > 1 && (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <button type="button" className="rounded-lg border px-3 py-1.5" onClick={() => choose(0)}>
            {guided ? "从头看" : "逐步讲解"}
          </button>
          <button type="button" disabled={!guided || index === 0} className="disabled:opacity-40" onClick={() => choose(index - 1)}>上一步</button>
          <span aria-live="polite">{guided ? (index + 1) + " / " + events.length : "全览"}</span>
          <button type="button" disabled={!guided || index === events.length - 1} className="disabled:opacity-40" onClick={() => choose(index + 1)}>下一步</button>
          {guided && <button type="button" onClick={() => setGuided(false)}>显示全部</button>}
        </div>
      )}
      <div className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[#fbfaf5]">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="min-w-[680px] w-full select-none"
          role="img"
          aria-label={timeline.title || "历史时间轴"}
        >
          {eras.map((era, index) => {
            const x1 = xOf(era.start_year);
            const x2 = xOf(era.end_year);
            const width = Math.max(2, x2 - x1);
            return (
              <g key={`era-${index}`}>
                <rect x={x1} y={34} width={width} height={H - 68} fill="rgba(170, 125, 72, 0.09)" stroke="rgba(150, 110, 65, 0.25)" rx={6} />
                <text x={x1 + 8} y={54} fontSize={13} fill="#8a5a2f" fontWeight={600}>
                  {era.label}
                </text>
              </g>
            );
          })}

          {ticks.map((year) => {
            const x = xOf(year);
            return (
              <g key={`tick-${year}`}>
                <line x1={x} x2={x} y1={AXIS_Y - 7} y2={AXIS_Y + 7} stroke="#9a8f7f" strokeWidth={1} />
                <line x1={x} x2={x} y1={AXIS_Y} y2={H - 42} stroke="#e0d9ca" strokeWidth={0.8} strokeDasharray="3 4" />
                <text x={x} y={H - 20} textAnchor="middle" fontSize={11.5} fill="#6c655c">
                  {tickLabel(year, step)}
                </text>
              </g>
            );
          })}

          <line x1={PAD_X} x2={W - PAD_X} y1={AXIS_Y} y2={AXIS_Y} stroke="#9a8f7f" strokeWidth={2.2} />
          <polygon points={`${W - PAD_X + 10},${AXIS_Y} ${W - PAD_X - 2},${AXIS_Y - 5} ${W - PAD_X - 2},${AXIS_Y + 5}`} fill="#9a8f7f" />

          {events.slice(0, guided ? index + 1 : events.length).map((event, index) => {
            const x = xOf(event.start_year);
            const rangeWidth = event.end_year > event.start_year ? Math.max(3, xOf(event.end_year) - x) : 0;
            const above = index % 2 === 0;
            const labelY = above ? AXIS_Y - 40 : AXIS_Y + 46;
            const stemEnd = above ? AXIS_Y - 18 : AXIS_Y + 18;
            const isSelected = event.id === selected?.id;
            const color = event.category ? "#b05a32" : "#8f4d2a";
            const radius = event.importance === 3 ? 8 : event.importance === 1 ? 5.5 : 6.5;
            return (
              <g
                key={event.id}
                role="button"
                tabIndex={0}
                aria-label={`${event.label} ${formatYear(event.start_year)}`}
                onClick={() => setSelectedId(event.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setSelectedId(event.id);
                  }
                }}
                style={{ cursor: "pointer", outline: "none" }}
              >
                {rangeWidth > 0 ? (
                  <rect
                    x={x}
                    y={AXIS_Y - 4}
                    width={rangeWidth}
                    height={8}
                    rx={4}
                    fill={isSelected ? "#c14e2d" : "#d28a58"}
                    opacity={isSelected ? 0.85 : 0.45}
                  />
                ) : null}
                <line x1={x} x2={x} y1={AXIS_Y} y2={stemEnd} stroke={isSelected ? "#c14e2d" : "#b9ad9c"} strokeWidth={isSelected ? 2 : 1.2} />
                <circle
                  cx={x}
                  cy={AXIS_Y}
                  r={radius}
                  fill={isSelected ? "#c14e2d" : color}
                  stroke="#fff"
                  strokeWidth={2}
                />
                <rect
                  x={x - 8}
                  y={labelY - 18}
                  width={Math.max(58, Math.min(210, event.label.length * 17 + 26))}
                  height={34}
                  rx={9}
                  fill={isSelected ? "rgba(193,78,45,0.12)" : "rgba(255,255,255,0.88)"}
                  stroke={isSelected ? "#c14e2d" : "rgba(120,105,85,0.28)"}
                />
                <text
                  x={x + 5}
                  y={labelY + 3}
                  fontSize={13}
                  fontWeight={isSelected ? 700 : 600}
                  fill={isSelected ? "#9f3318" : "#3f3529"}
                >
                  {event.label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <div
        className="rounded-lg border border-[var(--border)] bg-[var(--muted)]/60 px-3 py-2 text-sm"
        aria-live="polite"
        data-timeline-detail={selected?.id ?? ""}
      >
        {selected ? (
          <>
            <div className="flex flex-wrap items-baseline gap-2">
              <strong className="text-[var(--foreground)]">{selected.label}</strong>
              <span className="text-xs text-[var(--muted-foreground)]">
                {selected.start_year === selected.end_year
                  ? formatYear(selected.start_year)
                  : `${formatYear(selected.start_year)} – ${formatYear(selected.end_year)}`}
              </span>
              {selected.category ? (
                <span className="rounded-full bg-[#efe4d6] px-2 py-0.5 text-[11px] text-[#7a4a25]">
                  {selected.category}
                </span>
              ) : null}
            </div>
            {selected.description ? (
              <p className="mt-1 text-[13px] leading-relaxed text-[var(--foreground)]">{selected.description}</p>
            ) : (
              <p className="mt-1 text-[12px] text-[var(--muted-foreground)]">点击其他事件查看年代与说明。</p>
            )}
          </>
        ) : (
          <span className="text-xs text-[var(--muted-foreground)]">点击时间轴上的事件查看详情。</span>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--muted-foreground)]">
        <span>
          {formatYear(minYear)} – {formatYear(maxYear)} · {events.length} 个事件{eras.length ? ` · ${eras.length} 个时期` : ""}
        </span>
        <span>点击事件查看说明</span>
      </div>
      {timeline.caption ? <figcaption className="k12-diagram__caption">{timeline.caption}</figcaption> : null}
    </figure>
  );
}
