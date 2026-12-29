'use client'
/**
 * CircuitDiagram（动画讲解线，2026-11-24）。
 *
 * 与视频课件 kit 的 <Circuit> **同一套符号语义**：battery / resistor / lamp /
 * switch / meter / wire，rot ∈ {0,90,180,270}，0° 表示元件躺在水平导线上。
 * 但这里不是 Remotion 的帧动画，而是静态 SVG——所以坐标由 spec 给（图元中心
 * 与导线折点），渲染器只负责按符号画、自动适配画布，不做任何"自由作画"。
 *
 * 纪律同其余 DiagramSpec：模型只报"有哪些元件、接在哪"，不报路径写法；
 * 元件标签 ≤10 字，不写答案数值（由上游 prompt / 泄漏守卫约束）。
 *
 * 尺寸约定：画布单位任意（建议 0..720 × 0..400），y 轴向下；渲染器按
 * 所有元件/折点的包围盒等比缩放，不要求模型对齐到固定网格。
 */

import type { CircuitPart, CircuitSpec } from './types'

const HALF = 26
const PAD = 34

interface Bounds {
  minX: number
  minY: number
  maxX: number
  maxY: number
}

function partBounds(part: CircuitPart): Bounds | null {
  if (part.kind === 'wire') {
    if (!part.points.length) return null
    const xs = part.points.map((p) => p[0])
    const ys = part.points.map((p) => p[1])
    return { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) }
  }
  return {
    minX: part.x - HALF,
    maxX: part.x + HALF,
    minY: part.y - HALF,
    maxY: part.y + HALF,
  }
}

function specBounds(spec: CircuitSpec): Bounds {
  const boxes = spec.parts.map(partBounds).filter((b): b is Bounds => b !== null)
  if (!boxes.length) return { minX: 0, minY: 0, maxX: 1, maxY: 1 }
  return {
    minX: Math.min(...boxes.map((b) => b.minX)),
    minY: Math.min(...boxes.map((b) => b.minY)),
    maxX: Math.max(...boxes.map((b) => b.maxX)),
    maxY: Math.max(...boxes.map((b) => b.maxY)),
  }
}

/** 标签放在元件"背向导线"的一侧，且不随元件旋转（文字永远正着读）。 */
function labelPos(part: Exclude<CircuitPart, { kind: 'wire' }>) {
  const rot = ((Math.round((part.rot ?? 0) / 90) * 90) % 360 + 360) % 360
  if (rot === 90) return { x: part.x - HALF - 9, y: part.y + 5, anchor: 'end' as const }
  if (rot === 180) return { x: part.x, y: part.y + HALF + 17, anchor: 'middle' as const }
  if (rot === 270) return { x: part.x + HALF + 9, y: part.y + 5, anchor: 'start' as const }
  return { x: part.x, y: part.y - HALF - 10, anchor: 'middle' as const }
}

function Symbol({ part }: { part: Exclude<CircuitPart, { kind: 'wire' }> }) {
  const half = HALF
  const rot = ((Math.round((part.rot ?? 0) / 90) * 90) % 360 + 360) % 360
  const transform = `translate(${part.x} ${part.y}) rotate(${rot})`

  if (part.kind === 'battery') {
    return (
      <g transform={transform}>
        <line x1={-6} y1={-half + 6} x2={-6} y2={half - 6} strokeWidth={4.5} />
        <line x1={6} y1={-half / 2} x2={6} y2={half / 2} strokeWidth={4.5} />
        <line x1={-half} y1={0} x2={-6} y2={0} strokeWidth={3} />
        <line x1={6} y1={0} x2={half} y2={0} strokeWidth={3} />
      </g>
    )
  }
  if (part.kind === 'resistor') {
    return (
      <g transform={transform}>
        <rect x={-half + 5} y={-12} width={half * 2 - 10} height={24} fill="none" strokeWidth={3} />
        <line x1={-half} y1={0} x2={-half + 5} y2={0} strokeWidth={3} />
        <line x1={half - 5} y1={0} x2={half} y2={0} strokeWidth={3} />
      </g>
    )
  }
  if (part.kind === 'lamp') {
    return (
      <g transform={transform}>
        <circle cx={0} cy={0} r={half - 5} fill="none" strokeWidth={3} />
        <line x1={-(half - 10)} y1={-(half - 10)} x2={half - 10} y2={half - 10} strokeWidth={2.6} />
        <line x1={-(half - 10)} y1={half - 10} x2={half - 10} y2={-(half - 10)} strokeWidth={2.6} />
        <line x1={-half} y1={0} x2={-(half - 5)} y2={0} strokeWidth={3} />
        <line x1={half - 5} y1={0} x2={half} y2={0} strokeWidth={3} />
      </g>
    )
  }
  if (part.kind === 'switch') {
    const closed = part.closed !== false
    return (
      <g transform={transform}>
        <circle cx={-half + 8} cy={0} r={4} fill="currentColor" stroke="none" />
        <circle cx={half - 8} cy={0} r={4} fill="currentColor" stroke="none" />
        <line x1={-half} y1={0} x2={-half + 8} y2={0} strokeWidth={3} />
        <line x1={half - 8} y1={0} x2={half} y2={0} strokeWidth={3} />
        <line
          x1={-half + 8}
          y1={0}
          x2={closed ? half - 8 : half - 16}
          y2={closed ? 0 : -26}
          strokeWidth={3}
        />
      </g>
    )
  }
  // meter
  return (
    <g transform={transform}>
      <circle cx={0} cy={0} r={half - 4} fill="none" strokeWidth={3} />
      <text x={0} y={7} textAnchor="middle" fontSize={22} fontWeight={600} fill="currentColor" stroke="none">
        {part.meter}
      </text>
      <line x1={-half} y1={0} x2={-(half - 4)} y2={0} strokeWidth={3} />
      <line x1={half - 4} y1={0} x2={half} y2={0} strokeWidth={3} />
    </g>
  )
}

import { ParameterLab } from './ParameterLab'
export function CircuitDiagram({ spec }: { spec: CircuitSpec }) {
  return <><CircuitDrawing spec={spec}/><ParameterLab key={JSON.stringify(spec)} circuit={true}/></>
}
function CircuitDrawing({ spec }: { spec: CircuitSpec }) {
  const bounds = specBounds(spec)
  const x0 = bounds.minX - PAD
  const y0 = bounds.minY - PAD
  const w = Math.max(bounds.maxX - bounds.minX + PAD * 2, 120)
  const h = Math.max(bounds.maxY - bounds.minY + PAD * 2, 90)

  return (
    <figure
      className="k12-diagram"
      data-diagram="circuit"
      role="img"
      aria-label={spec.title || '电路图'}
      style={{ color: 'var(--foreground, #1f2937)' }}
    >
      {spec.title ? (
        <figcaption
          className="k12-diagram__title"
          style={{ margin: '0 0 8px', fontSize: 15, fontWeight: 600, color: 'var(--foreground, #1f2937)' }}
        >
          {spec.title}
        </figcaption>
      ) : null}
      <svg
        viewBox={`${x0} ${y0} ${w} ${h}`}
        className="k12-diagram__svg"
        aria-hidden="true"
        style={{ width: '100%', height: 'auto', display: 'block' }}
        fill="none"
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {spec.parts.map((part, i) =>
          part.kind === 'wire' ? (
            <polyline
              key={`w-${i}`}
              points={part.points.map(([x, y]) => `${x},${y}`).join(' ')}
              strokeWidth={3}
            />
          ) : null,
        )}
        {spec.parts.map((part, i) =>
          part.kind !== 'wire' ? <Symbol key={`s-${i}`} part={part} /> : null,
        )}
        {spec.parts.map((part, i) => {
          if (part.kind === 'wire' || !part.label) return null
          const pos = labelPos(part)
          return (
            <text
              key={`l-${i}`}
              x={pos.x}
              y={pos.y}
              textAnchor={pos.anchor}
              fontSize={15}
              fontWeight={500}
              fill="currentColor"
              stroke="none"
              opacity={0.78}
            >
              {part.label}
            </text>
          )
        })}
      </svg>
      {spec.caption ? (
        <figcaption
          className="k12-diagram__caption"
          style={{ margin: '6px 0 0', fontSize: 13, lineHeight: 1.5, color: 'var(--muted-foreground, #6b7280)' }}
        >
          {spec.caption}
        </figcaption>
      ) : null}
    </figure>
  )
}
