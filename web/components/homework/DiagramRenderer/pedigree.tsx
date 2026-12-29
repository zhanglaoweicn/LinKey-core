'use client'
/**
 * PedigreeDiagram（动画线，2026-11-24）。
 *
 * 遗传系谱图：模型只报"谁和谁婚配、孩子是谁、谁患病/携带"，版式与连线
 * 由渲染器算。方形=男、圆形=女、实心=患病、中心点=携带者、斜线=已故；
 * 婚配线在夫妻中心，子代从婚配线中点下引到同胞横线。
 */

import type { PedigreeIndividual, PedigreeSpec } from './types'

const SYMBOL = 34
const COL = 150
const ROW = 160
const PAD = 50

export function PedigreeDiagram({ spec }: { spec: PedigreeSpec }) {
  if (!spec.individuals.length) return null
  const byId = new Map(spec.individuals.map((person) => [person.id, person]))
  const maxOrder = Math.max(...spec.individuals.map((p) => p.order ?? 0), 0)
  const maxGen = Math.max(...spec.individuals.map((p) => p.generation ?? 1), 1)
  const width = PAD * 2 + (maxOrder + 1) * COL
  const height = PAD * 2 + (maxGen - 1) * ROW + 90

  const pos = (person: PedigreeIndividual) => ({
    x: PAD + (person.order ?? 0) * COL + COL / 2,
    y: PAD + ((person.generation ?? 1) - 1) * ROW + 30,
  })

  return (
    <figure
      className="k12-diagram"
      data-diagram="pedigree"
      role="img"
      aria-label={spec.title || '遗传系谱图'}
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
        viewBox={`0 0 ${width} ${height}`}
        className="k12-diagram__svg"
        aria-hidden="true"
        style={{ width: '100%', height: 'auto', display: 'block' }}
      >
        {/* 婚配线与子代引线 */}
        {(spec.unions ?? []).map((union, index) => {
          const father = byId.get(union.parents[0])
          const mother = byId.get(union.parents[1])
          if (!father || !mother) return null
          const a = pos(father)
          const b = pos(mother)
          const left = Math.min(a.x, b.x)
          const right = Math.max(a.x, b.x)
          const y = a.y
          const children = union.children
            .map((id) => byId.get(id))
            .filter((child): child is PedigreeIndividual => Boolean(child))
          const descentY = y + 62
          const childXs = children.map((child) => pos(child).x)
          return (
            <g key={`union-${index}`}>
              <line x1={left} y1={y} x2={right} y2={y} stroke="currentColor" strokeWidth={2.2} />
              {children.length ? (
                <>
                  <line
                    x1={(left + right) / 2}
                    y1={y}
                    x2={(left + right) / 2}
                    y2={descentY}
                    stroke="currentColor"
                    strokeWidth={2.2}
                  />
                  <line
                    x1={Math.min(...childXs)}
                    y1={descentY}
                    x2={Math.max(...childXs)}
                    y2={descentY}
                    stroke="currentColor"
                    strokeWidth={2.2}
                  />
                  {children.map((child) => {
                    const c = pos(child)
                    return (
                      <line
                        key={`child-${index}-${child.id}`}
                        x1={c.x}
                        y1={descentY}
                        x2={c.x}
                        y2={c.y - SYMBOL / 2}
                        stroke="currentColor"
                        strokeWidth={2.2}
                      />
                    )
                  })}
                </>
              ) : null}
            </g>
          )
        })}

        {/* 个体符号 */}
        {spec.individuals.map((person) => {
          const { x, y } = pos(person)
          const fill = person.affected ? 'var(--primary, #b0501e)' : 'var(--card, #ffffff)'
          const common = {
            fill,
            stroke: 'currentColor',
            strokeWidth: 2.2,
          } as const
          return (
            <g key={person.id} data-individual={person.id}>
              {person.sex === 'male' ? (
                <rect x={x - SYMBOL / 2} y={y - SYMBOL / 2} width={SYMBOL} height={SYMBOL} {...common} />
              ) : (
                <circle cx={x} cy={y} r={SYMBOL / 2} {...common} />
              )}
              {person.carrier ? <circle cx={x} cy={y} r={4.6} fill="currentColor" /> : null}
              {person.deceased ? (
                <line
                  x1={x - SYMBOL / 2 - 6}
                  y1={y + SYMBOL / 2 + 6}
                  x2={x + SYMBOL / 2 + 6}
                  y2={y - SYMBOL / 2 - 6}
                  stroke="currentColor"
                  strokeWidth={2.4}
                />
              ) : null}
              <text
                x={x}
                y={y + SYMBOL / 2 + 20}
                textAnchor="middle"
                fontSize={12.5}
                fill="var(--muted-foreground, #6b7280)"
              >
                {person.label || person.id}
              </text>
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
