'use client'
/**
 * ChemEqDiagram（动画线，2026-11-24）。
 *
 * 化学方程式：模型只写反应物/生成物与条件，元素下标、电荷上标、加号和
 * 箭头由渲染器排。避免模型把 H2O 写成平排、把条件放到箭头外面。
 */

import {BalanceLab} from './Practice55'
import type { ReactNode } from 'react'
import type { ChemEqSpec } from './types'

function renderFormula(text: string): ReactNode[] {
  const nodes: ReactNode[] = []
  let index = 0
  let previous = ''
  while (index < text.length) {
    const char = text[index]
    if (char === '^') {
      let end = index + 1
      while (end < text.length && /[0-9+\-]/.test(text[end])) end += 1
      nodes.push(<sup key={`sup-${index}`}>{text.slice(index + 1, end)}</sup>)
      previous = text[end - 1] ?? ''
      index = end
      continue
    }
    if (/\d/.test(char) && /[A-Za-z)\]]/.test(previous)) {
      let end = index
      while (end < text.length && /\d/.test(text[end])) end += 1
      nodes.push(<sub key={`sub-${index}`}>{text.slice(index, end)}</sub>)
      previous = text[end - 1] ?? ''
      index = end
      continue
    }
    nodes.push(char)
    previous = char
    index += 1
  }
  return nodes
}

export function ChemEqDiagram({ spec }: { spec: ChemEqSpec }) {
  const arrow = (
    <span style={{ display: 'inline-flex', flexDirection: 'column', alignItems: 'center', margin: '0 18px' }}>
      <span style={{ fontSize: 20, lineHeight: 1.2, color: 'var(--muted-foreground, #6b7280)', minHeight: 24 }}>
        {spec.above || ''}
      </span>
      <span style={{ fontSize: 40, lineHeight: 1 }}>→</span>
      <span style={{ fontSize: 20, lineHeight: 1.2, color: 'var(--muted-foreground, #6b7280)', minHeight: 24 }}>
        {spec.below || ''}
      </span>
    </span>
  )

  return (
    <>
    <figure
      className="k12-diagram"
      data-diagram="chem-eq"
      role="img"
      aria-label={spec.title || '化学方程式'}
    >
      {spec.title ? (
        <figcaption
          className="k12-diagram__title"
          style={{ margin: '0 0 10px', fontSize: 15, fontWeight: 600, color: 'var(--foreground, #1f2937)' }}
        >
          {spec.title}
        </figcaption>
      ) : null}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 6,
          padding: '18px 8px',
          fontFamily: 'var(--font-serif, Georgia, serif)',
          fontSize: 40,
          color: 'var(--foreground, #1f2937)',
          lineHeight: 1.4,
        }}
      >
        <span>{spec.left.flatMap((term, index) => [
          ...(index ? [<span key={`plus-l-${index}`} style={{ margin: '0 8px' }}>+</span>] : []),
          <span key={`l-${index}`}>{renderFormula(term)}</span>,
        ])}</span>
        {arrow}
        <span>{spec.right.flatMap((term, index) => [
          ...(index ? [<span key={`plus-r-${index}`} style={{ margin: '0 8px' }}>+</span>] : []),
          <span key={`r-${index}`}>{renderFormula(term)}</span>,
        ])}</span>
      </div>
      {spec.caption ? (
        <figcaption
          className="k12-diagram__caption"
          style={{ margin: '2px 0 0', fontSize: 13, lineHeight: 1.5, color: 'var(--muted-foreground, #6b7280)', textAlign: 'center' }}
        >
          {spec.caption}
        </figcaption>
      ) : null}
    </figure>
    <BalanceLab key={JSON.stringify([spec.left,spec.right])} left={spec.left} right={spec.right}/>
    </>
  )
}
