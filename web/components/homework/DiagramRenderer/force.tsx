'use client'
/**
 * ForceDiagram —— 受力图渲染器（2026-11-04，补齐矩阵里唯一 ★★★ 无落点的图种）。
 *
 * 为什么必须自建而不是"让模型画箭头"：受力图的错法特别隐蔽 ——
 * 箭头方向差 90°、少画一个支持力、分解画到错的一边，图**看起来都很正常**，
 * 而孩子照着它列平衡方程，一路推到底。所以这里的纪律比几何图更硬：
 *
 *  1. **方向只认语义锚**。`normal` / `alongDown` 这类方向由渲染器按斜面倾角算，
 *     模型不需要把 30° 旋转成 "deg: 300" —— 那一步错一个符号就画反，肉眼看不出。
 *  2. **长度为物理量服务**。`mag` 是真值（N），统一归一化后画长；不按 mag 画长
 *     就没有"这个力更大"这回事，分解图也就失去意义。
 *  3. **y 轴向上 + 等比缩放**。非等比会让平衡状态下三个力"看起来不闭合"。
 *  4. **可机器验**：`equilibrium` 直接算矢量和，`angle`/`perpendicular` 算夹角 ——
 *     图对不对不靠"看起来像"，靠算术。
 *
 * 与 scene3d 的一处一致：checks 不过仍然画，只在 `<figure>` 上打
 * `data-verify="fail"`。理由同 2D 几何：箭头画歪 3° 的受力图仍有讲解价值，
 * 丢弃反而让孩子看不到"错在哪"；可信度判定留给消费侧。
 */

import { verifyForce } from './verify'
import {
  add,
  dot,
  EPS,
  dirOf,
  forceDir,
  inclineOf,
  len,
  mul,
  rot,
  unit,
  type Vec,
} from './force-geom'
import type { ForceArrowSpec, ForceDecomposeSpec, ForceSpec } from './types'

const W = 560
const PAD = 30
const MIN_H = 220
const MAX_H = 460
const ARROW_MAX = 96 // 最长力箭头的世界长度

/** 一根力的世界向量（画图用）：方向 × 归一化长度，最短也留 18% 让细箭头看得见 */
function vectorOf(f: ForceArrowSpec, inclineDeg: number | null, maxMag: number): Vec {
  const mag = Number.isFinite(f.mag) && f.mag > 0 ? f.mag : 1
  const scale = maxMag > 0 ? mag / maxMag : 1
  return mul(forceDir(f, inclineDeg), ARROW_MAX * Math.max(0.18, scale))
}

import { ParameterLab } from './ParameterLab'
export function ForceDiagram({ spec }: { spec: ForceSpec }) {
  return <><ForceDrawing spec={spec}/><ParameterLab key={JSON.stringify(spec)} circuit={false}/></>
}
function ForceDrawing({ spec }: { spec: ForceSpec }) {
  const incline = inclineOf(spec)
  const forces = Array.isArray(spec.forces) ? spec.forces.filter(f => f && f.id) : []
  if (forces.length === 0) return null
  const maxMag = Math.max(...forces.map(f => (Number.isFinite(f.mag) && f.mag > 0 ? f.mag : 1)), EPS)

  const shape = spec.body?.shape ?? 'block'
  const side = 46 // 物体边长（世界单位）
  const bodyLabel = String(spec.body?.label ?? '').slice(0, 6)

  // 物体中心：斜面题要沿法向抬半个身位，"坐在"面上；水平面同理
  const center: Vec = incline === null ? [0, 0] : mul(dirOf('normal', incline), side / 2)
  const contact: Vec = incline === null ? [0, -side / 2] : [0, 0]

  const vecs = forces.map(f => vectorOf(f, incline, maxMag))

  // ── 世界坐标要素 ──────────────────────────────────────────────
  const surfacePts: Vec[] = []
  if (incline !== null) {
    const d: Vec = [Math.cos((incline * Math.PI) / 180), Math.sin((incline * Math.PI) / 180)]
    const v = mul(d, -190) // 斜面起点（左下）
    const L = 380
    surfacePts.push(v, add(v, mul(d, L)), [v[0] + L, v[1]]) // 斜面两端 + 地面右端
  } else if (spec.surface?.type === 'horizontal') {
    surfacePts.push([-190, -side / 2], [190, -side / 2])
  }

  const bodyPts: Vec[] = shape === 'ball'
    ? [add(center, [side / 2, side / 2]), add(center, [-side / 2, -side / 2])]
    : [
        add(center, rot([-side / 2, -side / 2], incline ?? 0)),
        add(center, rot([side / 2, -side / 2], incline ?? 0)),
        add(center, rot([side / 2, side / 2], incline ?? 0)),
        add(center, rot([-side / 2, side / 2], incline ?? 0)),
      ]

  const tips = forces.map((f, i) => add(f.origin === 'contact' ? contact : center, vecs[i]))
  const all = [...surfacePts, ...bodyPts, ...tips, center]

  // ── 视窗：等比缩放（硬要求：非等比会让"合力为零"看起来不闭合）─────────
  const xs = all.map(p => p[0])
  const ys = all.map(p => p[1])
  const minX = Math.min(...xs), maxX = Math.max(...xs)
  const minY = Math.min(...ys), maxY = Math.max(...ys)
  const wSpan = Math.max(1, maxX - minX)
  const hSpan = Math.max(1, maxY - minY)
  const inner = W - PAD * 2
  const scale = inner / wSpan
  const H = Math.min(MAX_H, Math.max(MIN_H, hSpan * scale + PAD * 2))
  const offX = PAD - minX * scale
  // 屏幕 y 向下：世界 y 向上，翻转一次（唯一一处）
  const offY = PAD + maxY * scale
  const px = (p: Vec): [number, number] => [offX + p[0] * scale, offY - p[1] * scale]

  const report = verifyForce(spec)

  /** 箭头：线 + 三角头。头长按像素给，不随 mag 缩放（细箭头会看不清） */
  const arrow = (from: Vec, to: Vec, cls: string, dash?: string) => {
    const [x1, y1] = px(from)
    const [x2, y2] = px(to)
    const a = Math.atan2(y2 - y1, x2 - x1)
    const head = 9
    const spread = 0.42
    const hx = x2 - Math.cos(a) * head
    const hy = y2 - Math.sin(a) * head
    const p1 = [hx + Math.cos(a + Math.PI / 2) * head * spread, hy + Math.sin(a + Math.PI / 2) * head * spread]
    const p2 = [hx + Math.cos(a - Math.PI / 2) * head * spread, hy + Math.sin(a - Math.PI / 2) * head * spread]
    return (
      <>
        <line className={cls} x1={x1} y1={y1} x2={hx} y2={hy} strokeDasharray={dash} />
        <polygon className={`${cls} k12-diagram__force-head`} points={`${x2},${y2} ${p1[0]},${p1[1]} ${p2[0]},${p2[1]}`} />
      </>
    )
  }

  const decompose = Array.isArray(spec.decompose) ? spec.decompose : []

  return (
    <figure className="k12-diagram k12-diagram--force" data-verify={report.ok ? 'pass' : 'fail'} data-forces={forces.length}>
      {spec.title ? <figcaption className="k12-diagram__title">{spec.title}</figcaption> : null}
      <svg
        className="k12-diagram__svg"
        viewBox={`0 0 ${W} ${H.toFixed(1)}`}
        role="img"
        aria-label={spec.title ? `受力图：${spec.title}` : '受力图'}
      >
        {/* 承托面画在最底层：力箭头必须压在面上方，否则箭头被线切断 */}
        {incline !== null ? (
          <g data-surface="incline" data-incline-deg={incline}>
            <line
              className="k12-diagram__force-surface"
              x1={px(surfacePts[0])[0]} y1={px(surfacePts[0])[1]}
              x2={px(surfacePts[1])[0]} y2={px(surfacePts[1])[1]}
            />
            <line
              className="k12-diagram__force-surface k12-diagram__force-surface--ground"
              x1={px(surfacePts[0])[0]} y1={px(surfacePts[0])[1]}
              x2={px(surfacePts[2])[0]} y2={px(surfacePts[2])[1]}
            />
            <text
              className="k12-diagram__force-angle"
              x={px(surfacePts[0])[0] + 42}
              y={px(surfacePts[0])[1] - 8}
            >
              {incline}°
            </text>
          </g>
        ) : spec.surface?.type === 'horizontal' ? (
          <line
            className="k12-diagram__force-surface k12-diagram__force-surface--ground"
            data-surface="horizontal"
            x1={px(surfacePts[0])[0]} y1={px(surfacePts[0])[1]}
            x2={px(surfacePts[1])[0]} y2={px(surfacePts[1])[1]}
          />
        ) : null}

        {/* 物体 */}
        <g data-body={shape}>
          {shape === 'ball' ? (
            <circle
              className="k12-diagram__force-body"
              cx={px(center)[0]} cy={px(center)[1]} r={(side / 2) * scale}
            />
          ) : (
            <polygon
              className="k12-diagram__force-body"
              points={bodyPts.map(p => px(p).join(',')).join(' ')}
            />
          )}
          {bodyLabel ? (
            <text
              className="k12-diagram__force-bodylabel"
              x={px(center)[0]} y={px(center)[1] + 5}
              textAnchor="middle"
            >
              {bodyLabel}
            </text>
          ) : null}
          <circle className="k12-diagram__force-dot" cx={px(center)[0]} cy={px(center)[1]} r={2.4} />
        </g>

        {/* 正交分解（虚线）：先画虚线，分力箭头压在它上方 */}
        {decompose.map((dec, i) => {
          const idx = forces.findIndex(f => f.id === dec.of)
          if (idx < 0) return null
          const v = vecs[idx]
          const origin = forces[idx].origin === 'contact' ? contact : center
          const tip = add(origin, v)
          const axes = axisPair(dec, incline)
          const c1 = mul(axes[0], dot(v, axes[0]))
          const c2 = mul(axes[1], dot(v, axes[1]))
          return (
            <g key={`dec-${i}`} data-decompose={dec.of}>
              <line
                className="k12-diagram__force-aux"
                x1={px(tip)[0]} y1={px(tip)[1]}
                x2={px(add(origin, c1))[0]} y2={px(add(origin, c1))[1]}
              />
              <line
                className="k12-diagram__force-aux"
                x1={px(tip)[0]} y1={px(tip)[1]}
                x2={px(add(origin, c2))[0]} y2={px(add(origin, c2))[1]}
              />
              {dec.showParts === false ? null : (
                <>
                  {arrow(origin, add(origin, c1), 'k12-diagram__force-part', '5 4')}
                  {arrow(origin, add(origin, c2), 'k12-diagram__force-part', '5 4')}
                </>
              )}
            </g>
          )
        })}

        {/* 力箭头 */}
        {forces.map((f, i) => {
          const origin = f.origin === 'contact' ? contact : center
          const tip = tips[i]
          const cls = f.emphasis
            ? 'k12-diagram__force-arrow k12-diagram__force-arrow--strong'
            : 'k12-diagram__force-arrow'
          const dash = f.style === 'dashed' ? '6 5' : undefined
          const u = unit(vecs[i])
          const [lx, ly] = px(add(tip, mul(u, 12 / scale)))
          const anchor = u[0] > 0.3 ? 'start' : u[0] < -0.3 ? 'end' : 'middle'
          const degText = Math.round(((Math.atan2(vecs[i][1], vecs[i][0]) * 180) / Math.PI + 360) % 360)
          return (
            <g
              key={`f-${f.id}`}
              data-force-id={f.id}
              data-force-deg={degText}
              data-force-len={len(vecs[i]).toFixed(2)}
              data-force-style={f.style ?? 'solid'}
            >
              {arrow(origin, tip, cls, dash)}
              <text className="k12-diagram__force-label" x={lx} y={ly + 4} textAnchor={anchor}>
                {String(f.label ?? f.id).slice(0, 6)}
              </text>
            </g>
          )
        })}
      </svg>
      {spec.caption ? <figcaption className="k12-diagram__caption">{spec.caption}</figcaption> : null}
      {report.results.length > 0 && !report.ok ? (
        <figcaption className="k12-diagram__verify" data-verify="fail">
          受力图与题意不符（{report.failed} 处待核）
        </figcaption>
      ) : null}
    </figure>
  )
}

/** 分解轴对：沿面/垂直面 或 水平/竖直 */
function axisPair(dec: ForceDecomposeSpec, inclineDeg: number | null): [Vec, Vec] {
  if (dec.axes === 'h-v') return [[1, 0], [0, 1]]
  const n = dirOf('normal', inclineDeg)
  const along = dirOf('alongUp', inclineDeg)
  return [along, n]
}
