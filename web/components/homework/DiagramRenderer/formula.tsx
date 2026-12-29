'use client'
import { useState } from 'react'
import { StepControls } from './StepControls'
/**
 * FormulaDiagram（动画线，2026-11-24；多步推导 2026-12-01）。
 *
 * 公式/推导排版：模型只给 KaTeX 源码，渲染器负责排版与错误兜底。
 * - 单个公式：`latex`
 * - 代数推导：`steps[]`（原式 → 去括号 → 合并同类项 → 代入 → 结果）
 *
 * 多步形态是整式/方程类题目的正确教学形态：学生要看的不是一张示意图，
 * 而是“这一步变了什么”。
 */

import katex from 'katex'
import 'katex/dist/katex.min.css'
import type { FormulaSpec, FormulaStepSpec } from './types'

function renderKatex(latex: string): string {
  try {
    return katex.renderToString(latex, {
      throwOnError: false,
      displayMode: true,
      strict: 'ignore',
      trust: false,
    })
  } catch {
    return ''
  }
}

function FormulaBlock({ latex }: { latex: string }) {
  const html = renderKatex(latex)
  if (!html) {
    return (
      <pre
        style={{
          margin: 0,
          whiteSpace: 'pre-wrap',
          fontSize: 15,
          color: 'var(--muted-foreground, #6b7280)',
        }}
      >
        {latex}
      </pre>
    )
  }
  return (
    <div
      style={{ overflowX: 'auto', padding: '4px 0', color: 'var(--foreground, #1f2937)' }}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  )
}

function StepRow({ step, index, active }: { step: FormulaStepSpec; index: number; active: boolean }) {
  return (
    <li
      style={{
        display: 'grid',
        gridTemplateColumns: '22px minmax(0, 1fr)',
        gap: 8,
        padding: '6px 8px',
        borderRadius: 8,
        background: active ? 'rgba(13,148,136,0.10)' : undefined,
        boxShadow: active ? 'inset 3px 0 #0f8979' : undefined,
        borderTop: index === 0 ? 'none' : '1px dashed var(--border, #e5e7eb)',
      }}
    >
      <span
        aria-hidden
        style={{
          width: 18,
          height: 18,
          marginTop: 3,
          borderRadius: 999,
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontSize: 10.5,
          fontWeight: 600,
          color: 'var(--muted-foreground, #6b7280)',
          background: 'var(--muted, #f3f4f6)',
        }}
      >
        {index + 1}
      </span>
      <div style={{ minWidth: 0 }}>
        {step.note ? (
          <div
            style={{
              marginBottom: 2,
              fontSize: 12,
              lineHeight: 1.4,
              color: 'var(--muted-foreground, #6b7280)',
            }}
          >
            {step.note}
          </div>
        ) : null}
        <FormulaBlock latex={step.latex} />
      </div>
    </li>
  )
}

export function FormulaDiagram({ spec }: { spec: FormulaSpec }) {
  return <FormulaBoard key={JSON.stringify(spec)} spec={spec}/>
}
function FormulaBoard({ spec }: { spec: FormulaSpec }) {
  return <FormulaView key={JSON.stringify(spec)} spec={spec} />
}

function FormulaView({ spec }: { spec: FormulaSpec }) {
  const [prediction,setPrediction]=useState("")
  const [attempt,setAttempt]=useState("")
  const [position, setPosition] = useState<number | null>(null)
  const steps = Array.isArray(spec.steps) ? spec.steps.filter(step => step?.latex?.trim()) : []
  const ariaLabel =
    spec.title ||
    steps[0]?.latex ||
    spec.latex ||
    spec.caption ||
    '公式推导'

  return (
    <>
    {steps.length > 1 && <StepControls interrupted={!!prediction} action="逐行推导" count={steps.length-1} position={position} onChange={n=>{setPosition(n);setPrediction("");setAttempt("")}}
      hint={position === null ? "" : `第 ${position+1} / ${steps.length} 行 · ${position === steps.length-1 ? "回代或逆推，检查结果" : "先想一想，下一行怎样变形？"}`} />}
    {position!==null&&position<steps.length-1&&<div className="my-2 flex flex-wrap gap-2 text-sm">
      <input aria-label="预测下一行" className="min-w-0 flex-1 rounded-lg border p-2" placeholder="写出下一行，或说说要做什么" value={prediction} onChange={e=>setPrediction(e.target.value)}/>
      <button type="button" disabled={!prediction.trim()} onClick={()=>{setAttempt(prediction);setPrediction("");setPosition(position+1)}}>展开对照</button>
    </div>}
    {attempt&&position!==null&&<p role="status" className="my-2 break-words text-sm">你的想法 · {attempt}。对照第 {position+1} 行，检查符号和等式两边的变化。</p>}
    <figure
      className="k12-diagram"
      data-diagram="formula"
      role="img"
      aria-label={ariaLabel}
    >
      {spec.title ? (
        <figcaption
          className="k12-diagram__title"
          style={{ margin: '0 0 6px', fontSize: 15, fontWeight: 600, color: 'var(--foreground, #1f2937)' }}
        >
          {spec.title}
        </figcaption>
      ) : null}
      {steps.length > 0 ? (
        <ol style={{ listStyle: 'none', margin: 0, padding: '2px 0' }}>
          {steps.slice(0, position === null ? steps.length : position+1).map((step, index) => (
            <StepRow key={`${index}-${step.latex.slice(0, 16)}`} step={step} index={index} active={position === index} />
          ))}
        </ol>
      ) : spec.latex ? (
        <FormulaBlock latex={spec.latex} />
      ) : (
        <p style={{ margin: 0, fontSize: 13, color: 'var(--muted-foreground, #6b7280)' }}>
          没有可显示的公式。
        </p>
      )}
      {spec.caption && (position === null || position === steps.length-1) ? (
        <figcaption
          className="k12-diagram__caption"
          style={{ margin: '4px 0 0', fontSize: 13, lineHeight: 1.5, color: 'var(--muted-foreground, #6b7280)' }}
        >
          {spec.caption}
        </figcaption>
      ) : null}
    </figure>
    </>
  )
}
