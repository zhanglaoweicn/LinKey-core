'use client'
/**
 * NumberLineDiagram（动画线，2026-11-24）。
 *
 * 数轴：模型只给区间端点/刻度/点，像素位置由渲染器按 min/max 等比算。
 * 空心点表示不含端点，实心点表示含端点；区间条画在轴上方或下方。
 */

import type { NumberLineSpec } from './types'

const W = 720
const H = 220
const AXIS_Y = 120
const PAD = 60

export function NumberLineDiagram({ spec }: { spec: NumberLineSpec }) {
  const min = Math.min(spec.min, spec.max)
  const max = Math.max(spec.min, spec.max)
  const span = Math.max(max - min, 1e-6)
  const x = (value: number) => PAD + ((value - min) / span) * (W - PAD * 2)
  const step = spec.step && spec.step > 0 ? spec.step : Math.max(1, Math.round(span / 10))
  const ticks: number[] = []
  const start = Math.ceil(min / step) * step
  for (let value = start; value <= max + 1e-9; value += step) ticks.push(Math.round(value * 1e6) / 1e6)
  if (!ticks.length) ticks.push(min, max)

  return (
    <figure
      className="k12-diagram"
      data-diagram="number-line"
      role="img"
      aria-label={spec.title || '数轴'}
      style={{ color: 'var(--foreground, #1f2937)' }}
    >
      {spec.title ? (
        <figcaption
          className="k12-diagram__title"
          style={{ margin: '0 0 6px', fontSize: 15, fontWeight: 600, color: 'var(--foreground, #1f2937)' }}
        >
          {spec.title}
        </figcaption>
      ) : null}
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="k12-diagram__svg"
        aria-hidden="true"
        style={{ width: '100%', height: 'auto', display: 'block' }}
      >
        <line x1={PAD - 14} y1={AXIS_Y} x2={W - PAD + 14} y2={AXIS_Y} stroke="currentColor" strokeWidth={2.2} />
        <polygon points={`${W - PAD + 14},${AXIS_Y} ${W - PAD + 2},${AXIS_Y - 6} ${W - PAD + 2},${AXIS_Y + 6}`}
          fill="currentColor" />
        {ticks.map((value) => (
          <g key={value}>
            <line x1={x(value)} y1={AXIS_Y - 6} x2={x(value)} y2={AXIS_Y + 6} stroke="currentColor" strokeWidth={1.4} />
            <text x={x(value)} y={AXIS_Y + 26} textAnchor="middle" fontSize={13}
              fill="var(--muted-foreground, #6b7280)">{value}</text>
          </g>
        ))}
        {(spec.intervals ?? []).map((interval, index) => {
          const left = x(Math.min(interval.from, interval.to))
          const right = x(Math.max(interval.from, interval.to))
          const y = interval.side === 'below' ? AXIS_Y + 52 : AXIS_Y - 54
          return (
            <g key={`interval-${index}`}>
              <line x1={left} y1={y} x2={right} y2={y}
                stroke={interval.side === 'below' ? 'var(--primary, #b0501e)' : 'var(--muted-foreground, #6b7280)'}
                strokeWidth={4} strokeLinecap="round" />
              {interval.label ? (
                <text x={(left + right) / 2} y={y - 8} textAnchor="middle" fontSize={13}
                  fill="var(--muted-foreground, #6b7280)">{interval.label}</text>
              ) : null}
            </g>
          )
        })}
        {(spec.points ?? []).map((point, index) => (
          <g key={`point-${index}`}>
            <circle cx={x(point.value)} cy={AXIS_Y} r={6}
              fill={point.open ? 'var(--background, #ffffff)' : (point.color || 'var(--primary, #b0501e)')}
              stroke={point.color || 'var(--primary, #b0501e)'} strokeWidth={2.4} />
            {point.label ? (
              <text x={x(point.value)} y={AXIS_Y - 16} textAnchor="middle" fontSize={14} fontWeight={600}
                fill={point.color || 'var(--primary, #b0501e)'}>{point.label}</text>
            ) : null}
          </g>
        ))}
      </svg>
      {spec.caption ? (
        <figcaption
          className="k12-diagram__caption"
          style={{ margin: '4px 0 0', fontSize: 13, lineHeight: 1.5, color: 'var(--muted-foreground, #6b7280)' }}
        >
          {spec.caption}
        </figcaption>
      ) : null}
    </figure>
  )
}
