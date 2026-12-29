'use client'
/**
 * VennDiagram / TableDiagram（T5.4 前两件）。
 *
 * 与 bar 同一条纪律：spec 只带结构与短文本，几何全部确定——
 * 韦恩圈位固定、表格就是语义化 <table>（对齐 tblscan 守卫的表格结构纪律）。
 */

import type { TableSpec, VennSpec } from './types'

const VENN_W = 640
const VENN_H = 240
const R = 88

/** 圆心布局：2 圈左右交叠，3 圈品字。区域文本落点是几何常数——spec 改不了布局。 */
function circleCenters(n: number): Array<{ x: number; y: number }> {
  if (n <= 2) {
    return [
      { x: VENN_W / 2 - R / 1.6, y: VENN_H / 2 },
      { x: VENN_W / 2 + R / 1.6, y: VENN_H / 2 },
    ]
  }
  return [
    { x: VENN_W / 2, y: VENN_H / 2 - R / 1.4 },
    { x: VENN_W / 2 - R / 1.5, y: VENN_H / 2 + R / 2.6 },
    { x: VENN_W / 2 + R / 1.5, y: VENN_H / 2 + R / 2.6 },
  ]
}

export function VennDiagram({ spec }: { spec: VennSpec }) {
  const n = Math.min(spec.circles.length, 3)
  const centers = circleCenters(n)
  const labelPos = centers.map((c, i) => {
    // 圈名放在各自远离交叠区的外侧
    if (n === 2) return { x: c.x + (i === 0 ? -R - 8 : R + 8), y: c.y, anchor: (i === 0 ? 'end' : 'start') as 'end' | 'start' }
    return { x: c.x + (i === 0 ? 0 : i === 1 ? -R - 8 : R + 8), y: i === 0 ? c.y - R - 10 : c.y + R + 22, anchor: (i === 0 ? 'middle' : i === 1 ? 'end' : 'start') as 'middle' | 'end' | 'start' }
  })

  return (
    <figure className="k12-diagram" data-diagram="venn" data-circle-count={n} role="img" aria-label={spec.title || '韦恩图'}>
      {spec.title ? <figcaption className="k12-diagram__title">{spec.title}</figcaption> : null}
      <svg viewBox={`0 0 ${VENN_W} ${VENN_H}`} className="k12-diagram__svg" aria-hidden="true">
        {centers.slice(0, n).map((c, i) => (
          <circle
            key={`c-${i}`}
            className={`k12-diagram__vcircle k12-diagram__vcircle--${i + 1}`}
            cx={c.x}
            cy={c.y}
            r={R}
          />
        ))}
        {spec.circles.slice(0, n).map((label, i) => (
          <text
            key={`l-${i}`}
            className="k12-diagram__rowlabel"
            x={labelPos[i].x}
            y={labelPos[i].y}
            textAnchor={labelPos[i].anchor}
          >
            {label}
          </text>
        ))}
        {Object.entries(spec.regions).map(([key, text]) => {
          if (!text) return null
          const pos = regionPos(n, key)
          if (!pos) return null
          return (
            <text
              key={key}
              data-region={key}
              className="k12-diagram__region"
              x={pos.x}
              y={pos.y}
              textAnchor="middle"
            >
              {text}
            </text>
          )
        })}
      </svg>
      {spec.caption ? <figcaption className="k12-diagram__caption">{spec.caption}</figcaption> : null}
    </figure>
  )
}

function regionPos(n: number, key: string): { x: number; y: number } | null {
  if (n === 2) {
    const cx = VENN_W / 2
    const cy = VENN_H / 2
    const off = R / 2.2
    if (key === 'a') return { x: cx - off - R / 2.2, y: cy + 5 }
    if (key === 'b') return { x: cx + off + R / 2.2, y: cy + 5 }
    if (key === 'ab') return { x: cx, y: cy + 5 }
    return null
  }
  const [top, left, right] = circleCenters(3)
  if (key === 'a') return { x: top.x, y: top.y + R / 2.6 }
  if (key === 'b') return { x: left.x - R / 2.4, y: left.y + R / 2.2 }
  if (key === 'c') return { x: right.x + R / 2.4, y: right.y + R / 2.2 }
  if (key === 'ab') return { x: (top.x + left.x) / 2 + 6, y: (top.y + left.y) / 2 + 20 }
  if (key === 'ac') return { x: (top.x + right.x) / 2 - 6, y: (top.y + right.y) / 2 + 20 }
  if (key === 'bc') return { x: (left.x + right.x) / 2, y: left.y + R / 2.8 }
  if (key === 'abc') return { x: VENN_W / 2, y: VENN_H / 2 + 4 }
  return null
}

export function TableDiagram({ spec }: { spec: TableSpec }) {
  return (
    <figure className="k12-diagram" data-diagram="table" role="img" aria-label={spec.title || '条件表'}>
      {spec.title ? <figcaption className="k12-diagram__title">{spec.title}</figcaption> : null}
      <table className="k12-dtable">
        <thead>
          <tr>
            {spec.headers.map((h, i) => (
              <th key={i} scope="col" data-col-i={i} data-highlight={spec.highlightCol === i ? 'true' : undefined}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {spec.rows.map((row, ri) => (
            <tr key={ri}>
              {row.map((cell, ci) => (
                <td key={ci} data-highlight={spec.highlightCol === ci ? 'true' : undefined}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {spec.caption ? <figcaption className="k12-diagram__caption">{spec.caption}</figcaption> : null}
    </figure>
  )
}
