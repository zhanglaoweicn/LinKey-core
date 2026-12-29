'use client'
/**
 * PlotDiagram —— 函数/关系绘图（智能几何槽位 v1，T5.4 补件）。
 *
 * 与 bar 同一条纪律：LLM 出**采样点列**而不是表达式——前端零求值
 * （安全边界：不在浏览器里跑模型给的代码），绘制确定性、可快照。
 * 网格 + 坐标轴 + 多系列折线，配色固定制图仪色板。
 */

import { useId, useState } from 'react'
import type { PlotSpec } from './types'

const W = 560
const H = 400
const PAD = { l: 52, r: 20, t: 18, b: 40 }

export function PlotDiagram({ spec }: { spec: PlotSpec }) {
  const clipId = useId().replace(/:/g, '')
  const [stage, setStage] = useState(2)
  const points = spec.crossings
  const chord = Array.isArray(points) && points.length === 2 &&
    points.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))
  const format = (v: number) => Number(v.toFixed(3))
  const [x0, x1] = spec.xRange
  const allY = spec.series.flatMap(s => s.points.map(pt => pt[1]))
  const dataYMin = Math.min(...allY, 0)
  const dataYMax = Math.max(...allY, 0)
  const [y0raw, y1raw] = spec.yRange ?? [dataYMin - (dataYMax - dataYMin) * 0.12, dataYMax + (dataYMax - dataYMin) * 0.12]
  const yMin = spec.yRange ? y0raw : Math.max(y0raw, dataYMin - Math.abs(dataYMax) * 3)
  const yMax = spec.yRange ? y1raw : Math.min(y1raw, dataYMax + Math.abs(dataYMax) * 3)
  const spanX = x1 - x0 || 1
  const spanY = yMax - yMin || 1
  const px = (x: number) => PAD.l + ((x - x0) / spanX) * (W - PAD.l - PAD.r)
  const py = (y: number) => H - PAD.b - ((y - yMin) / spanY) * (H - PAD.t - PAD.b)

  const xTicks = 6
  const yTicks = 5

  return (
    <figure className="k12-diagram" data-diagram="plot" data-series={spec.series.length} role={chord ? "group" : "img"} aria-label={spec.title || '函数图像'}>
      {spec.title ? <figcaption className="k12-diagram__title">{spec.title}</figcaption> : null}
      <svg viewBox={`0 0 ${W} ${H}`} className="k12-diagram__svg" aria-hidden="true">
        {/* 网格 */}
        {Array.from({ length: xTicks + 1 }, (_, i) => {
          const x = x0 + (spanX * i) / xTicks
          return (
            <g key={`gx-${i}`}>
              <line className="k12-diagram__grid" x1={px(x)} y1={PAD.t} x2={px(x)} y2={H - PAD.b} />
              <text className="k12-diagram__ticklabel num" x={px(x)} y={H - PAD.b + 16} textAnchor="middle">
                {Number(x.toFixed(2))}
              </text>
            </g>
          )
        })}
        {Array.from({ length: yTicks + 1 }, (_, i) => {
          const y = yMin + (spanY * i) / yTicks
          return (
            <g key={`gy-${i}`}>
              <line className="k12-diagram__grid" x1={PAD.l} y1={py(y)} x2={W - PAD.r} y2={py(y)} />
              <text className="k12-diagram__ticklabel num" x={PAD.l - 6} y={py(y) + 4} textAnchor="end">
                {Number(y.toFixed(2))}
              </text>
            </g>
          )
        })}
        {/* 坐标轴（过原点） */}
        <line className="k12-diagram__axis" x1={PAD.l} y1={py(0)} x2={W - PAD.r} y2={py(0)} />
        <line className="k12-diagram__axis" x1={px(0)} y1={PAD.t} x2={px(0)} y2={H - PAD.b} />
        <defs><clipPath id={clipId}><rect x={PAD.l} y={PAD.t} width={W-PAD.l-PAD.r} height={H-PAD.t-PAD.b}/></clipPath></defs>
        <g clipPath={'url(#' + clipId + ')'}>
        {/* 系列 */}
        {spec.series.map((s, si) => {
          if (chord && stage === 0 && si === spec.chordLineIndex) return null
          const pts = [...s.points].sort((a, b) => a[0] - b[0])
            .filter(pt => pt[0] >= x0 && pt[0] <= x1)
          if (pts.length < 2) return null
          const path = pts.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${px(pt[0]).toFixed(1)} ${py(pt[1]).toFixed(1)}`).join(' ')
          const color = s.color || (si === 0 ? '#1d5bd8' : si === 1 ? '#c9a227' : '#c0504d')
          return (
            <g key={si} data-series-i={si} data-series-label={s.label}>
              <path d={path} fill="none" stroke={color} strokeWidth={2.5} strokeLinecap="round"
                strokeDasharray={s.dashed ? '6 5' : undefined} />
              {(pts.length <= 20 || !s.expression) && pts.map((pt, pi) => (
                <circle key={pi} cx={px(pt[0])} cy={py(pt[1])} r={2.5} fill={color} />
              ))}
            </g>
          )
        })}
        {chord && stage >= 1 && points.map(([x, y], i) => (
          <circle key={i} cx={px(x)} cy={py(y)} r={5} fill="#b3441c" stroke="white" strokeWidth={1.5} />
        ))}
        {chord && stage === 2 && <circle cx={px((points[0][0]+points[1][0])/2)}
          cy={py((points[0][1]+points[1][1])/2)} r={6} fill="#007b68" stroke="white" strokeWidth={2} />}
        </g>
      </svg>
      <div className="flex flex-wrap justify-center gap-x-4 text-sm">
        {spec.series.map((s,i) => chord && stage === 0 && i === spec.chordLineIndex ? null : (
          <span key={i} className="k12-diagram__serieslabel" style={{color:s.color || (i === 0 ? '#1d5bd8' : i === 1 ? '#946e10' : '#c0504d')}}>{s.label}</span>
        ))}
      </div>
      {chord && <div className="mt-2 text-center text-sm">
        {['观察曲线','显示交点','验证中点'].map((label,i) =>
          <button type="button" key={i} aria-pressed={stage === i} onClick={() => setStage(i)}
            className="mx-1 rounded-md border px-2 py-1 aria-pressed:bg-teal-700 aria-pressed:text-white">{label}</button>)}
        <p className="mt-2" aria-live="polite">
          {stage === 0 ? '先猜一猜，直线会在哪里与曲线相交？' :
           stage === 1 ? '两交点约为 ' + points.map(([x,y]) => '(' + format(x) + ', ' + format(y) + ')').join('、') :
           '横纵坐标分别取平均，得到弦中点 ≈ (' + format((points[0][0]+points[1][0])/2) + ', ' + format((points[0][1]+points[1][1])/2) + ')'}
        </p>
      </div>}
      {(spec.xLabel || spec.yLabel) && (
        <figcaption className="k12-diagram__caption">
          {spec.yLabel ? `纵轴 ${spec.yLabel}` : ''}{spec.xLabel ? ` · 横轴 ${spec.xLabel}` : ''}
        </figcaption>
      )}
      {spec.caption ? <figcaption className="k12-diagram__caption">{spec.caption}</figcaption> : null}
    </figure>
  )
}
