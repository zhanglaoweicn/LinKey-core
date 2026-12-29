'use client'
/**
 * ColumnArithmeticDiagram — 小学竖式/数位表（2026-12-22）。
 *
 * 只渲染契约里已经过确定性校验的整数算式：a/b/result 均为数字串，
 * 进位/借位与乘法部分积由后端 validator 推导后随 payload 下发；前端
 * 不重新计算答案，只按数位右对齐排版并高亮进位/借位标记。
 */

import type { ColumnArithmeticSpec } from './types'

function digitsOf(value: string): string[] {
  return Array.from(String(value || '').trim() || '0')
}

export function ColumnArithmeticDiagram({ spec }: { spec: ColumnArithmeticSpec }) {
  const a = digitsOf(spec.a)
  const b = digitsOf(spec.b)
  const result = digitsOf(spec.result)
  const partials = spec.partials ?? []
  const carries = spec.carries ?? []
  const borrows = spec.borrows ?? []
  const columns = Math.max(a.length, b.length, result.length, 1)
  const rowHeight = 46
  const markHeight = 28
  const top = 16
  const width = Math.max(280, 150 + columns * 54)
  const height = top + markHeight * 2 + rowHeight * (3 + Math.max(partials.length, 0)) + 28
  const cell = (index: number, total: number) => 40 + index * ((width - 80) / Math.max(total, 1))

  const renderDigits = (
    digits: string[],
    y: number,
    opts: { key: string; highlight?: number; dim?: boolean },
  ) =>
    digits.map((digit, index) => {
      const column = columns - digits.length + index
      return (
        <text
          key={`${opts.key}-${index}`}
          x={cell(column, columns) + (width - 80) / Math.max(columns, 1) / 2}
          y={y}
          textAnchor="middle"
          fontSize={30}
          fontWeight={opts.highlight === column ? 700 : 500}
          fill={
            opts.highlight === column
              ? 'var(--primary, #b0501e)'
              : opts.dim
                ? 'var(--muted-foreground, #6b7280)'
                : 'var(--foreground, #1f2937)'
          }
          fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
        >
          {digit}
        </text>
      )
    })

  // 进位标记画在上方（每一列进到下一位），借位标记画在被借位数字上方。
  const marks: Array<{ column: number; text: string }> = []
  if (spec.operator === '+') {
    carries.forEach((carry, pos) => {
      if (carry) {
        const column = columns - 1 - (pos + 1)
        if (column >= 0) marks.push({ column, text: String(carry) })
      }
    })
  } else if (spec.operator === '-') {
    borrows.forEach((borrow, pos) => {
      if (borrow) {
        // 个位不够减向十位借 1：点在十位数字上方（被减小的那一位）。
        const column = columns - 1 - (pos + 1)
        if (column >= 0) marks.push({ column, text: '·' })
      }
    })
  }

  const aY = top + markHeight + 26
  const bY = aY + rowHeight
  let cursorY = bY + rowHeight
  const partialRows = partials.map((partial, index) => {
    const y = cursorY
    cursorY += rowHeight
    return { partial, index, y }
  })
  const lineY = cursorY - 8
  const resultY = cursorY + 28

  return (
    <figure
      className="k12-diagram"
      data-diagram="column-arithmetic"
      role="img"
      aria-label={spec.title || `竖式 ${spec.a} ${spec.operator} ${spec.b} = ${spec.result}`}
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
        viewBox={`0 0 ${width} ${height}`}
        className="k12-diagram__svg"
        aria-hidden="true"
        style={{ width: '100%', maxWidth: 520, height: 'auto', display: 'block', margin: '0 auto' }}
      >
        {marks.map((mark, index) => (
          <text
            key={`mark-${index}`}
            x={cell(mark.column, columns) + (width - 80) / Math.max(columns, 1) / 2}
            y={top + 18}
            textAnchor="middle"
            fontSize={15}
            fontWeight={700}
            fill="var(--primary, #b0501e)"
          >
            {mark.text}
          </text>
        ))}
        {renderDigits(a, aY, { key: 'a' })}
        {renderDigits(b, bY, { key: 'b' })}
        <text
          x={22}
          y={bY + 2}
          fontSize={26}
          fontWeight={600}
          fill="var(--foreground, #1f2937)"
        >
          {spec.operator === '×' ? '×' : spec.operator}
        </text>
        {partialRows.map(({ partial, index, y }) => (
          <g key={`partial-${index}`}>
            {renderDigits(digitsOf(partial.value), y, {
              key: `partial-${index}`,
              dim: true,
            })}
          </g>
        ))}
        <line
          x1={24}
          y1={lineY}
          x2={width - 24}
          y2={lineY}
          stroke="currentColor"
          strokeWidth={2}
        />
        {renderDigits(result, resultY, { key: 'result', highlight: -1 })}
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
