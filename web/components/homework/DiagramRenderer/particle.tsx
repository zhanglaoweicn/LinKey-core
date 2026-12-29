'use client'
/**
 * ParticleDiagram（动画线，2026-11-24）。
 *
 * 微观粒子示意：原子/离子按元素画成带元素符号的圆，键按单/双/三键画平行线。
 * 模型只报"有哪些粒子、在哪、怎么连"，颜色与键的偏移由渲染器决定；这样
 * 水分子、氯化钠、离子化合物、原子结构示意能用同一套确定性图元。
 */

import type { ParticleAtom, ParticleSpec } from './types'

const R = 22
const PAD = 44

const ELEMENT_STYLE: Record<string, { fill: string; text: string }> = {
  H: { fill: '#e5e7eb', text: '#111827' },
  C: { fill: '#374151', text: '#ffffff' },
  N: { fill: '#2563eb', text: '#ffffff' },
  O: { fill: '#dc2626', text: '#ffffff' },
  F: { fill: '#0d9488', text: '#ffffff' },
  Na: { fill: '#7c3aed', text: '#ffffff' },
  Mg: { fill: '#9333ea', text: '#ffffff' },
  Al: { fill: '#6d28d9', text: '#ffffff' },
  Si: { fill: '#475569', text: '#ffffff' },
  P: { fill: '#ea580c', text: '#ffffff' },
  S: { fill: '#ca8a04', text: '#111827' },
  Cl: { fill: '#16a34a', text: '#ffffff' },
  K: { fill: '#8b5cf6', text: '#ffffff' },
  Ca: { fill: '#a855f7', text: '#ffffff' },
  Fe: { fill: '#b45309', text: '#ffffff' },
  Cu: { fill: '#c2410c', text: '#ffffff' },
  e: { fill: '#64748b', text: '#ffffff' },
}

function atomStyle(atom: ParticleAtom) {
  return ELEMENT_STYLE[atom.element] ?? { fill: '#64748b', text: '#ffffff' }
}

export function ParticleDiagram({ spec }: { spec: ParticleSpec }) {
  if (!spec.atoms.length) return null
  const xs = spec.atoms.map((a) => a.x)
  const ys = spec.atoms.map((a) => a.y)
  const minX = Math.min(...xs) - R - PAD
  const maxX = Math.max(...xs) + R + PAD
  const minY = Math.min(...ys) - R - PAD
  const maxY = Math.max(...ys) + R + PAD
  const w = Math.max(maxX - minX, 120)
  const h = Math.max(maxY - minY, 100)

  return (
    <figure
      className="k12-diagram"
      data-diagram="particle"
      role="img"
      aria-label={spec.title || '微观粒子示意图'}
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
        viewBox={`${minX} ${minY} ${w} ${h}`}
        className="k12-diagram__svg"
        aria-hidden="true"
        style={{ width: '100%', height: 'auto', display: 'block' }}
      >
        {(spec.bonds ?? []).map((bond, index) => {
          const a = spec.atoms[bond.from]
          const b = spec.atoms[bond.to]
          if (!a || !b) return null
          const order = Math.min(Math.max(bond.order ?? 1, 1), 3)
          const dx = b.x - a.x
          const dy = b.y - a.y
          const len = Math.hypot(dx, dy) || 1
          const nx = -dy / len
          const ny = dx / len
          const offsets = order === 1 ? [0] : order === 2 ? [-5, 5] : [-8, 0, 8]
          return offsets.map((offset, i) => (
            <line
              key={`bond-${index}-${i}`}
              x1={a.x + nx * offset}
              y1={a.y + ny * offset}
              x2={b.x + nx * offset}
              y2={b.y + ny * offset}
              stroke="currentColor"
              strokeWidth={3.2}
              strokeLinecap="round"
              strokeDasharray={bond.dashed ? '7 6' : undefined}
              opacity={0.8}
            />
          ))
        })}

        {spec.atoms.map((atom, index) => {
          const style = atomStyle(atom)
          const text = atom.label || atom.element
          return (
            <g key={`atom-${index}`} data-element={atom.element}>
              <circle cx={atom.x} cy={atom.y} r={R} fill={style.fill} stroke="currentColor" strokeWidth={1.6} />
              <text
                x={atom.x}
                y={atom.y + 6}
                textAnchor="middle"
                fontSize={text.length > 2 ? 15 : text.length > 1 ? 17 : 19}
                fontWeight={700}
                fill={style.text}
              >
                {text}
              </text>
              {atom.charge ? (
                <text
                  x={atom.x + R * 0.72}
                  y={atom.y - R * 0.62}
                  textAnchor="middle"
                  fontSize={13}
                  fontWeight={700}
                  fill="currentColor"
                >
                  {atom.charge}
                </text>
              ) : null}
            </g>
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
