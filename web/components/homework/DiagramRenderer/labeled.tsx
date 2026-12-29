'use client'
/**
 * LabeledDiagram（动画线，2026-11-24）。
 *
 * 生物结构/化学装置：主体形状 + 锚点引线标注。模型只给主体范围与部件位置，
 * 标签放左/右、引线、同一侧标签的纵向错开都由渲染器算——不会出现引线穿过
 * 文字或标签叠在一起。
 */

import {useState} from 'react'
import {ChoiceCheck} from './Practice55'
import type { LabeledPart, LabeledSpec } from './types'

const W = 720
const H = 400
const LABEL_GAP = 30

export function LabeledDiagram({ spec, source }: { spec: LabeledSpec; source?: string }) {
  const body = spec.body
  const cx = body.x + body.w / 2
  const parts = spec.parts.map((part) => ({
    ...part,
    side: part.side ?? (part.at[0] < cx ? 'left' : 'right'),
  }))
  const left = parts.filter((part) => part.side === 'left').sort((a, b) => a.at[1] - b.at[1])
  const right = parts.filter((part) => part.side === 'right').sort((a, b) => a.at[1] - b.at[1])

  const place = (items: LabeledPart[], side: 'left' | 'right') => {
    let lastY = -Infinity
    return items.map((part) => {
      const y = Math.max(part.at[1], lastY + LABEL_GAP)
      lastY = y
      return { part, y }
    })
  }
  const labels = [...place(left, 'left'), ...place(right, 'right')]

  const [focus,setFocus]=useState(-1)
  const [isolate,setIsolate]=useState(false)
  const [zoom,setZoom]=useState(false)
  const [quiz,setQuiz]=useState(false)
  const active=labels[focus]?.part
  const names=Array.from(new Set(labels.map(l=>l.part.label)))
  const [broken, setBroken] = useState("")
  if (source && source !== broken) {
    // The model’s schematic anchors are not coordinates in the photograph.
    // Match the printed numerals instead of drawing misleading leader lines.
    const groups = new Map<string, string[]>()
    for (const part of spec.parts) {
      const text = part.label.trim()
      const match = text.match(/^图?([①-⑳])\s*[:：]?\s*(.*)$/u)
      const label = match ? "图" + match[1] : "要点"
      groups.set(label, [...(groups.get(label) ?? []), match?.[2] || text])
    }
    const entries = [...groups.entries()].sort(([a],[b])=>a<b?-1:a>b?1:0)
    return <figure className="my-2 min-w-0" data-diagram="labeled-source">
      <figcaption className="mb-2 flex flex-wrap items-center justify-between gap-2 font-semibold">
        {quiz && <style data-self-test="true">{"[data-visualization-card]:has([data-self-test]) ~ *{display:none!important}"}</style>}
        {quiz ? "看原图，先自己判断" : spec.title || "对照原图"}
        <button type="button" className="rounded-lg border px-3 py-1 text-sm" onClick={()=>{setQuiz(!quiz);setFocus(-1)}}>{quiz?"显示全部讲解":"遮住讲解自测"}</button>
      </figcaption>
      <img alt="原题图" src={source} onError={()=>setBroken(source)} className="block h-auto w-full rounded-xl border bg-white"/>
      <div className="mt-3 grid gap-2" style={{gridTemplateColumns:"repeat(auto-fit,minmax(min(100%, 175px),1fr))"}}>
        {entries.map(([name,notes],i)=><button key={name} type="button" aria-pressed={focus===i}
          className="min-w-0 rounded-xl border p-3 text-left text-sm leading-6"
          style={{borderColor:focus===i?"#0d9488":undefined,background:focus===i?"#0d948814":undefined,overflowWrap:"anywhere"}}
          onClick={()=>setFocus(focus===i?-1:i)}>
          <strong className="block text-teal-600">{name}</strong>
          {quiz && focus!==i ? "点击查看" : notes.map((note,j)=><span className="block" key={j}>{note}</span>)}
        </button>)}
      </div>
      {!quiz && spec.caption && <p className="mt-3 text-sm">{spec.caption}</p>}
    </figure>
  }
  const pad = Math.max(0,...labels.map(({part})=>part.label.length*15+28-(part.side==="left"?body.x:W-body.x-body.w)))
  return (
    <>
    <div className="my-2 flex flex-wrap gap-2 text-sm">
      <select aria-label="选择结构" className="rounded-lg border p-2" value={active?focus:-1} onChange={e=>{setFocus(Number(e.target.value));setQuiz(false);setZoom(false)}}>
        <option value={-1}>全部结构</option>
        {labels.map(({part},i)=><option key={i} value={i}>{quiz?"标记 "+(i+1):part.label}</option>)}
      </select>
      {active&&<button type="button" onClick={()=>setIsolate(!isolate)}>{isolate?"显示全部标注":"只看这一处"}</button>}
      {active&&<button type="button" onClick={()=>setZoom(!zoom)}>{zoom?"恢复全图":"局部放大 2×"}</button>}
      {names.length>1&&<button type="button" onClick={()=>{if(!active)setFocus(0);setQuiz(!quiz)}}>{quiz?"显示名称":"遮住名称自测"}</button>}
    </div>
    <figure
      className="k12-diagram"
      data-diagram="labeled"
      role="img"
      aria-label={spec.title || '结构标注图'}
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
        viewBox={active&&zoom?[Math.max(0,Math.min(W/2,active.at[0]-W/4)),Math.max(0,Math.min(H/2,active.at[1]-H/4)),W/2,H/2].join(" "):[-pad,0,W+2*pad,Math.max(H,...labels.map(({y})=>y+22))].join(" ")}
        className="k12-diagram__svg"
        aria-hidden="true"
        style={{ width: '100%', height: 'auto', display: 'block' }}
      >
        {body.shape === 'ellipse' ? (
          <ellipse cx={cx} cy={body.y + body.h / 2} rx={body.w / 2} ry={body.h / 2}
            fill="var(--muted, #f3f4f6)" fillOpacity={0.45} stroke="currentColor" strokeWidth={2.4} />
        ) : (
          <rect x={body.x} y={body.y} width={body.w} height={body.h}
            rx={body.shape === 'roundRect' ? 28 : 0}
            fill="var(--muted, #f3f4f6)" fillOpacity={0.45} stroke="currentColor" strokeWidth={2.4} />
        )}
        {body.label && !quiz ? (
          <text x={cx} y={body.y + body.h / 2 + 6} textAnchor="middle" fontSize={18} fontWeight={600} fill="currentColor">
            {body.label}
          </text>
        ) : null}

        {labels.map(({ part, y }, index) => {
          if(isolate&&active&&active!==part)return null
          const isLeft = part.side === 'left'
          const labelX = isLeft ? body.x - 18 : body.x + body.w + 18
          const anchor = isLeft ? 'end' : 'start'
          const endX = isLeft ? labelX + 8 : labelX - 8
          return (
            <g key={`${part.label}-${index}`}>
              {active===part&&<circle cx={part.at[0]} cy={part.at[1]} r={14} fill="#fbbf2444" stroke="#d97706" strokeWidth={3}/>}
              <line opacity={active&&active!==part?0.18:0.8} x1={part.at[0]} y1={part.at[1]} x2={endX} y2={y}
                stroke="currentColor" strokeWidth={1.4} />
              <circle cx={part.at[0]} cy={part.at[1]} r={3.4} fill="currentColor" />
              <text x={labelX} y={y + 5} textAnchor={anchor} fontSize={14} fill="currentColor">
                {quiz?index+1:part.label}
              </text>
            </g>
          )
        })}
      </svg>
      {spec.caption && !quiz ? (
        <figcaption
          className="k12-diagram__caption"
          style={{ margin: '6px 0 0', fontSize: 13, lineHeight: 1.5, color: 'var(--muted-foreground, #6b7280)' }}
        >
          {spec.caption}
        </figcaption>
      ) : null}
    </figure>
    {active&&quiz&&<ChoiceCheck key={focus} prompt={"金色圆圈标出的第 "+(focus+1)+" 处是什么？"} choices={[...names].sort()} answer={active.label}
      hint="沿标注线找到圆圈，比较它与主体中心和边缘的位置。" reason={"此处是"+active.label+"。"}
      advance={()=>setFocus((focus+1)%labels.length)}/>}
    {active&&!quiz&&<p className="text-center text-sm">当前结构 · {active.label}</p>}
    </>
  )
}
