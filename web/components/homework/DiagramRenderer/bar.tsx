'use client'
/**
 * BarDiagram —— 线段图渲染器（T5.3，M1.5 出口件）。
 *
 * 一套 spec 覆盖三类典型题型（PLAN T5.3 验收）：
 *  - 倍数：基准行 1 段 + 倍数行 count:n + brace("3 倍")
 *  - 和差：两行 + brace("多 2 个")
 *  - 行程：单行按 weight（距离）分段 + ticks 站点名
 *
 * 布局全部由这里决定，spec 只带结构与数字——所以：
 *  ① 快照可测（tests/diagram-renderer.spec.tsx）；
 *  ② 机器守卫可扫（data-diagram / data-row-i / data-unknown 等 data 属性）；
 *  ③ 「框 = 成片」式的同源原则：未知段画多大，纯由 weights 比例算出，
 *     不存在第二处裁剪换算。
 *
 * 逐段生长动画：SVG rect 用 scaleX 关键帧按段序错峰展开；reduced-motion
 * 下一帧到位（视觉规范 01 §5 全局降级纪律）。
 */

import type { BarBrace, BarSpec } from './types'

const SVG_W = 640
const LABEL_W = 96
const ROW_H = 46
const BAR_H = 26
const PAD_X = 16
const TICK_H = 22
const BRACE_H = 26

/** 一行在 SVG 里的竖向占高：行程行带站点刻度要更高 */
function rowHeight(row: BarSpec['rows'][number]): number {
  return ROW_H + (row.ticks ? TICK_H : 0)
}

/** 段的相对权重：count 优先，其次 weight，兜底 1 */
function segWeight(seg: BarSpec['rows'][number]['segments'][number]): number {
  if (typeof seg.count === 'number' && seg.count > 0) return seg.count
  if (typeof seg.weight === 'number' && seg.weight > 0) return seg.weight
  return 1
}

export function BarDiagram({ spec }: { spec: BarSpec }) {
  const rows = spec.rows
  const heights = rows.map(rowHeight)
  // 缩放语义二分（几何正确性的根）：
  //  - 全部行都是 count（倍数/和差）→ **全局基准块**缩放：unit = barW / 最大行块数，
    //    "1 份"和"3 份"的长度比严格等于数值比——每行各自归一化会把倍数关系画没；
  //  - 出现 weight（行程）→ 行内归一化： Legs 只在本行内成比例，跨行不比。
  // unknown 且未给 count 的段按 1 个基准块参与（"要求的量"先画一格，解出来再换真值）
  const unitOf = (sg: BarSpec['rows'][number]['segments'][number]): number =>
    typeof sg.count === 'number' && sg.count > 0 ? sg.count : 1
  const isCountish = (sg: BarSpec['rows'][number]['segments'][number]): boolean =>
    (typeof sg.count === 'number' && sg.count > 0) || sg.unknown === true
  const allCount = rows.every(r => r.segments.every(isCountish))
  const maxRowUnits = allCount
    ? Math.max(...rows.map(r => r.segments.reduce((a, sg) => a + unitOf(sg), 0)))
    : 0
  const braces = spec.braces ?? []
  const bodyH =
    heights.reduce((a, b) => a + b, 0) +
    (braces.length ? BRACE_H : 0) +
    8
  const svgH = (spec.title ? 34 : 12) + bodyH
  const barX0 = LABEL_W + PAD_X
  const barW = SVG_W - barX0 - PAD_X - (rows.some(r => r.total) ? 56 : 0)
  // 大括号标签落在两行中点左侧的留白带里（x < barX0，不压条）

  const top0 = spec.title ? 34 : 12
  const rowTops = heights.map((_, i) => heights.slice(0, i).reduce((a, b) => a + b, top0))

  return (
    <figure
      className="k12-diagram"
      data-diagram="bar"
      data-row-count={rows.length}
      role="img"
      aria-label={spec.title || '线段图'}
    >
      {spec.title ? <figcaption className="k12-diagram__title">{spec.title}</figcaption> : null}
      <svg viewBox={`0 0 ${SVG_W} ${svgH}`} className="k12-diagram__svg" aria-hidden="true">
        {rows.map((row, rowIndex) => {
          const weights = row.segments.map(segWeight)
          const totalW = weights.reduce((a, b) => a + b, 0)
          const barY = rowTops[rowIndex] + 8
          let x = barX0
          const units = row.segments.map(unitOf)
          const segW = (segIndex: number): number =>
            allCount
              ? (barW * units[segIndex]) / maxRowUnits
              : (barW * weights[segIndex]) / totalW
          const rects = row.segments.map((seg, segIndex) => {
            const w = segW(segIndex)
            const rect = (
              <g
                key={`${rowIndex}-${segIndex}`}
                data-seg-row={rowIndex}
                data-seg-i={segIndex}
                data-seg-unknown={seg.unknown ? 'true' : undefined}
                className="k12-diagram__segwrap"
              >
                <rect
                  className={seg.unknown ? 'k12-diagram__seg k12-diagram__seg--unknown' : 'k12-diagram__seg'}
                  style={{ '--seg-i': segIndex } as React.CSSProperties}
                  x={x}
                  y={barY}
                  width={Math.max(w - 4, 6)}
                  height={BAR_H}
                  rx={5}
                />
                {seg.label ? (
                  // 标签放段上方：段内放 13px 文字过不了 4.5:1（brand-graphic 底），放外面用 ink-muted
                  <text
                    className="k12-diagram__seglabel"
                    x={x + (w - 4) / 2}
                    y={barY - 7}
                    textAnchor="middle"
                  >
                    {seg.label}
                  </text>
                ) : null}
                {seg.unknown ? (
                  <text
                    className="k12-diagram__qmark"
                    x={x + (w - 4) / 2}
                    y={barY + BAR_H / 2 + 6}
                    textAnchor="middle"
                  >
                    ?
                  </text>
                ) : null}
              </g>
            )
            x += w
            return rect
          })
          // 站点刻度（行程）：n 段 → n+1 个标签落在段边界上
          const ticks = row.ticks ?? []
          let tickX = barX0
          const tickEls = ticks.map((t, tickIndex) => {
            const el = (
              <g key={`tick-${rowIndex}-${tickIndex}`} className="k12-diagram__tickwrap">
                <line
                  className="k12-diagram__tick"
                  x1={tickX}
                  y1={barY}
                  x2={tickX}
                  y2={barY + BAR_H + 4}
                />
                <text className="k12-diagram__ticklabel" x={tickX} y={barY + BAR_H + 18} textAnchor="middle">
                  {t}
                </text>
              </g>
            )
            if (tickIndex < weights.length) tickX += segW(tickIndex)
            return el
          })

          const out = (
            <g key={`row-${rowIndex}`} data-row={rowIndex} data-row-i={rowIndex}>
              <text className="k12-diagram__rowlabel" x={0} y={barY + BAR_H / 2 + 4}>
                {row.label}
              </text>
              {rects}
              {row.total ? (
                <text className="k12-diagram__total num" x={SVG_W - PAD_X} y={barY + BAR_H / 2 + 4} textAnchor="end">
                  {row.total}
                </text>
              ) : null}
              {tickEls}
            </g>
          )
          return out
        })}

        {braces.map((brace: BarBrace, i) => {
          const fromTop = rowTops[brace.from] + 8
          const toTop = rowTops[brace.to] + 8
          const y1 = fromTop + BAR_H / 2
          const y2 = toTop + BAR_H / 2
          const midY = (y1 + y2) / 2
          return (
            <g key={`brace-${i}`} className="k12-diagram__bracewrap" data-brace-label={brace.label}>
              <path
                className="k12-diagram__brace"
                d={`M ${barX0 + 6} ${y1} C ${barX0 - 14} ${y1}, ${barX0 - 14} ${y2}, ${barX0 + 6} ${y2}`}
              />
              <text className="k12-diagram__bracelabel" x={barX0 - 2} y={midY + 4} textAnchor="end">
                {brace.label}
              </text>
            </g>
          )
        })}
      </svg>
      {spec.caption ? <figcaption className="k12-diagram__caption">{spec.caption}</figcaption> : null}
    </figure>
  )
}
