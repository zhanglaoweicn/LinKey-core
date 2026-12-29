'use client'
/**
 * MermaidDiagram —— 文科导图（历史时间轴/思维导图/关系图，T5.4 收尾）。
 *
 * mermaid 库内核已在用（transpilePackages），strict 安全级别防 XSS。
 * 渲染是异步的：source 变化重渲；失败显示错误框（宁缺毋滥，不画猜出来的图）。
 */

import { useEffect, useRef, useState } from 'react'
import type { MermaidSpec } from './types'

const W = 560

export function MermaidDiagram({ spec }: { spec: MermaidSpec }) {
  const holderRef = useRef<HTMLDivElement | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    const render = async () => {
      const holder = holderRef.current
      if (!holder) return
      setError('')
      try {
        const mermaid = (await import('mermaid')).default
        mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', theme: 'neutral' })
        const { svg } = await mermaid.render(`k12-mm-${Math.abs(hash(spec.source))}`, spec.source)
        if (cancelled) return
        holder.innerHTML = svg
        const el = holder.querySelector('svg')
        if (el) {
          el.style.width = '100%'
          el.style.maxWidth = `${W}px`
          el.removeAttribute('height')
        }
      } catch (e) {
        if (!cancelled) setError(String((e as Error).message || e).slice(0, 160))
      }
    }
    void render()
    return () => {
      cancelled = true
    }
  }, [spec.source])

  return (
    <figure className="k12-diagram" data-diagram="mermaid" role="img" aria-label={spec.title || '导图'}>
      {spec.title ? <figcaption className="k12-diagram__title">{spec.title}</figcaption> : null}
      {error ? (
        <p className="k12-tutor__processempty" style={{ color: 'var(--k12-danger)' }}>导图渲染失败：{error}</p>
      ) : (
        <div ref={holderRef} className="k12-diagram__svg" />
      )}
      {spec.caption ? <figcaption className="k12-diagram__caption">{spec.caption}</figcaption> : null}
    </figure>
  )
}

function hash(s: string): number {
  let h = 0
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0
  return h
}
