'use client'
/**
 * OpticsDiagram（动画讲解线，2026-11-24）。
 *
 * 「光路/透镜」的确定性渲染器：模型只给物理事实（焦距、物距、物高、
 * 折射率、入射角），**成像位置和三条特殊光线由渲染器算**——这是
 * scene3d 同一条纪律：不让孩子看到一张"看起来像"但位置错的图。
 *
 * 三种场景：
 *  - lens       薄透镜成像：v = uf/(u-f)，m = -v/u（实像倒立、虚像正立）
 *  - mirror     平面镜成像：等大、等距、虚像（反射定律）
 *  - refraction 光的折射：n1·sin i = n2·sin r；sin r>1 时画全反射
 *
 * 图上的文字标签只写符号（F、F′、物、像、i、r），不写算出来的数值，
 * 避免把"求像距/求折射角"的答案直接印在图上。
 */

import type { ReactNode } from 'react'
import type { OpticsSpec } from './types'

const W = 720
const H = 400
const PAD = 52

const INK = 'var(--foreground, #1f2937)'
const SOFT = 'var(--muted-foreground, #6b7280)'
const ACCENT = 'var(--primary, #2563eb)'
const RAY_A = '#dc2626'
const RAY_B = '#0ea5e9'
const RAY_C = '#7c3aed'

type Pt = [number, number]

interface View {
  x: (v: number) => number
  y: (v: number) => number
  scale: number
}

function fitView(points: Pt[]): View {
  const xs = points.map((p) => p[0])
  const ys = points.map((p) => p[1])
  const minX = Math.min(...xs)
  const maxX = Math.max(...xs)
  const minY = Math.min(...ys)
  const maxY = Math.max(...ys)
  const bw = Math.max(maxX - minX, 1e-6)
  const bh = Math.max(maxY - minY, 1e-6)
  const scale = Math.min((W - PAD * 2) / bw, (H - PAD * 2) / bh)
  const cx = (minX + maxX) / 2
  const cy = (minY + maxY) / 2
  return {
    x: (v) => W / 2 + (v - cx) * scale,
    y: (v) => H / 2 - (v - cy) * scale,
    scale,
  }
}

function Arrow({
  x,
  y0,
  y1,
  color,
  dashed,
  width = 2.2,
}: {
  x: number
  y0: number
  y1: number
  color: string
  dashed?: boolean
  width?: number
}) {
  if (Math.abs(y1 - y0) < 1) return null
  const dir = y1 < y0 ? -1 : 1
  const base = y1 - dir * 9
  return (
    <g stroke={color} fill={color} strokeWidth={width} strokeLinecap="round">
      <line x1={x} y1={y0} x2={x} y2={base} strokeDasharray={dashed ? '6 5' : undefined} />
      <polygon points={`${x},${y1} ${x - 4.5},${base} ${x + 4.5},${base}`} stroke="none" />
    </g>
  )
}

function seg(
  a: Pt,
  b: Pt,
  view: View,
  { color = INK, dashed = false, width = 2 }: { color?: string; dashed?: boolean; width?: number } = {},
): ReactNode {
  return (
    <line
      key={`${a[0]},${a[1]}-${b[0]},${b[1]}-${color}-${dashed ? 1 : 0}`}
      x1={view.x(a[0])}
      y1={view.y(a[1])}
      x2={view.x(b[0])}
      y2={view.y(b[1])}
      stroke={color}
      strokeWidth={width}
      strokeLinecap="round"
      strokeDasharray={dashed ? '7 6' : undefined}
    />
  )
}

function label(
  at: Pt,
  text: string,
  view: View,
  { color = SOFT, dy = -8, anchor = 'middle' as 'start' | 'middle' | 'end' } = {},
): ReactNode {
  return (
    <text
      key={`${at[0]},${at[1]}-${text}`}
      x={view.x(at[0])}
      y={view.y(at[1]) + dy}
      textAnchor={anchor}
      fontSize={14}
      fontWeight={500}
      fill={color}
      stroke="none"
    >
      {text}
    </text>
  )
}

function Frame({ spec, children }: { spec: OpticsSpec; children: ReactNode }) {
  return (
    <figure
      className="k12-diagram"
      data-diagram="optics"
      data-scene={spec.scene}
      role="img"
      aria-label={spec.title || '光路图'}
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
        viewBox={`0 0 ${W} ${H}`}
        className="k12-diagram__svg"
        aria-hidden="true"
        style={{ width: '100%', height: 'auto', display: 'block' }}
        fill="none"
      >
        {children}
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

/* ── 1. 薄透镜成像 ───────────────────────────────────────────────────── */

function LensScene({ spec, showAnswer = true }: { spec: OpticsSpec; showAnswer?: boolean }) {
  const focal = Math.abs(spec.focal ?? 10) || 10
  const f = spec.lens === 'concave' ? -focal : focal
  const u = Math.max(spec.objectDistance ?? focal * 3, 1e-6)
  const h = Math.max(spec.objectHeight ?? focal * 0.4, 1e-6)
  const unit = Math.max(u, focal, 1)

  const denom = u - f
  const degenerate = Math.abs(denom) < 1e-6
  const v = degenerate ? Number.NaN : (u * f) / denom
  const imgH = degenerate ? Number.NaN : (-v / u) * h
  const real = Number.isFinite(v) && v > 0

  const lensH = Math.max(h, Math.abs(imgH), unit * 0.45)
  const xRight = Number.isFinite(v)
    ? Math.max(v, 0, unit * 0.8) + unit * 0.35
    : unit * 1.15
  const xLeft = Math.min(-u, 0, f, -focal) - unit * 0.18

  const rays: Array<{ a: Pt; b: Pt; color: string; dashed?: boolean }> = []
  const push = (a: Pt, b: Pt, color: string, dashed?: boolean) => rays.push({ a, b, color, dashed })

  // 特殊光线 1：平行主轴 → 过像方焦点（凹透镜为反向延长过焦点）
  const s1 = -h / f
  push([-u, h], [0, h], RAY_A)
  push([0, h], [xRight, h + s1 * xRight], RAY_A)

  // 特殊光线 2：过光心 → 方向不变
  push([-u, h], [0, 0], RAY_B)
  push([0, 0], [xRight, (-h / u) * xRight], RAY_B)

  // 特殊光线 3（凸透镜、物在焦点外）：过物方焦点 → 出射平行主轴
  let y3: number | null = null
  if (f > 0 && u > f * 1.02) {
    y3 = (-h * f) / (u - f)
    if (Math.abs(y3) <= lensH * 1.15) {
      push([-u, h], [0, y3], RAY_C)
      push([0, y3], [xRight, y3], RAY_C)
    } else {
      y3 = null
    }
  }

  // 虚像：出射光反向延长（虚线）汇聚到像点
  if (Number.isFinite(v) && v < 0) {
    if (Math.abs(y3 ?? 0) <= lensH * 1.15) {
      push([0, h], [v, imgH], SOFT, true)
      push([0, 0], [v, imgH], SOFT, true)
      if (y3 !== null) push([0, y3], [v, imgH], SOFT, true)
    }
  }

  const frameRight = showAnswer ? xRight : Math.max(focal * 1.6, unit * 0.6)
  const bbox: Pt[] = [
    [xLeft, 0],
    [frameRight, 0],
    [0, lensH],
    [0, -lensH],
    [-u, 0],
    [-u, h],
    [-f, 0],
    [f, 0],
  ]
  if (showAnswer) {
    bbox.push(...rays.flatMap((r) => [r.a, r.b]))
    if (Number.isFinite(v)) {
      bbox.push([v, 0], [v, imgH])
    }
  }
  const view = fitView(bbox)
  const lensTop = view.y(lensH)
  const lensBottom = view.y(-lensH)
  const lensMid = view.y(0)
  const lx = view.x(0)
  const bulge = Math.min(26, Math.max(10, lensH * view.scale * 0.09))

  return (
    <Frame spec={spec}>
      {/* 主轴 */}
      <line
        x1={view.x(xLeft)}
        y1={lensMid}
        x2={view.x(frameRight)}
        y2={lensMid}
        stroke={SOFT}
        strokeWidth={1.2}
        strokeDasharray="10 7"
        opacity={0.7}
      />

      {/* 焦点 */}
      {[-focal, focal].map((fx) => (
        <g key={fx}>
          <circle cx={view.x(fx)} cy={lensMid} r={3.4} fill={SOFT} stroke="none" />
          {label([fx, 0], fx < 0 ? 'F' : 'F′', view, {
            dy: fx < 0 ? 20 : -10,
            color: SOFT,
          })}
        </g>
      ))}

      {/* 透镜 */}
      {f > 0 ? (
        <path
          d={`M ${lx} ${lensTop} C ${lx + bulge} ${(lensTop + lensMid) / 2} ${lx + bulge} ${(lensMid + lensBottom) / 2} ${lx} ${lensBottom}
              C ${lx - bulge} ${(lensMid + lensBottom) / 2} ${lx - bulge} ${(lensTop + lensMid) / 2} ${lx} ${lensTop} Z`}
          fill={ACCENT}
          fillOpacity={0.1}
          stroke={ACCENT}
          strokeWidth={2.2}
        />
      ) : (
        <path
          d={`M ${lx - 9} ${lensTop} Q ${lx + 7} ${lensMid} ${lx - 9} ${lensBottom}
              L ${lx + 9} ${lensBottom} Q ${lx - 7} ${lensMid} ${lx + 9} ${lensTop} Z`}
          fill={ACCENT}
          fillOpacity={0.08}
          stroke={ACCENT}
          strokeWidth={2.2}
        />
      )}

      {/* 光线（过程模式只画已知条件，不画会聚/反向延长） */}
      {showAnswer
        ? rays.map((r, i) => seg(r.a, r.b, view, { color: r.color, dashed: r.dashed, width: 1.9 }))
        : null}

      {/* 物 */}
      <Arrow x={view.x(-u)} y0={view.y(0)} y1={view.y(h)} color={INK} />
      {label([-u, h], '物', view, { dy: -12, color: INK })}

      {/* 像（过程模式不画像） */}
      {showAnswer && Number.isFinite(v) && Number.isFinite(imgH) && Math.abs(imgH) > 1e-6 ? (
        <>
          <Arrow
            x={view.x(v)}
            y0={view.y(0)}
            y1={view.y(imgH)}
            color={real ? ACCENT : SOFT}
            dashed={!real}
          />
          {label([v, imgH], real ? '实像' : '虚像', view, {
            dy: imgH > 0 ? -12 : 22,
            color: real ? ACCENT : SOFT,
          })}
        </>
      ) : null}

      {!showAnswer ? (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          先自己画出三条特殊光线，再核对结论
        </text>
      ) : degenerate ? (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          物在焦点上：出射光线互相平行，不成像
        </text>
      ) : null}
    </Frame>
  )
}

/* ── 2. 平面镜成像 ───────────────────────────────────────────────────── */

function MirrorScene({ spec, showAnswer = true }: { spec: OpticsSpec; showAnswer?: boolean }) {
  const u = Math.max(spec.objectDistance ?? 15, 1e-6)
  const h = Math.max(spec.objectHeight ?? 4, 1e-6)
  const mh = Math.max(spec.mirrorHeight ?? h * 2.6, h * 1.4)

  const rays: Array<{ a: Pt; b: Pt; color: string; dashed?: boolean }> = []
  const push = (a: Pt, b: Pt, color: string, dashed?: boolean) => rays.push({ a, b, color, dashed })

  // 两条入射光线打到镜面不同高度，反射后反向延长交于像点 (u, h)
  const hits = [h * 0.05, -h * 0.35]
  const xLeft = Math.min(-u, 0) - u * 0.55
  const xRight = u + u * 0.35
  hits.forEach((hitY, i) => {
    push([-u, h], [0, hitY], i === 0 ? RAY_A : RAY_B)
    // 反射：x 方向取反，y 不变
    const dx = xLeft - 0
    const dy = (hitY - h) / u
    const endY = hitY + dy * Math.abs(dx)
    push([0, hitY], [xLeft, endY], i === 0 ? RAY_A : RAY_B)
    push([0, hitY], [u, h], SOFT, true)
  })

  const frameRight = showAnswer ? xRight : u * 0.35
  const bbox: Pt[] = [
    [-u, 0],
    [-u, h],
    [0, mh],
    [0, -mh],
    [xLeft, -mh],
    [xLeft, mh],
    [frameRight, 0],
  ]
  if (showAnswer) {
    bbox.push([u, 0], [u, h], ...rays.flatMap((r) => [r.a, r.b]))
  }
  const view = fitView(bbox)
  const mx = view.x(0)

  return (
    <Frame spec={spec}>
      <line
        x1={view.x(xLeft)}
        y1={view.y(0)}
        x2={mx}
        y2={view.y(0)}
        stroke={SOFT}
        strokeWidth={1.2}
        strokeDasharray="10 7"
        opacity={0.6}
      />
      <line x1={view.x(frameRight)} y1={view.y(0)} x2={mx} y2={view.y(0)} stroke={SOFT} strokeWidth={1.2} strokeDasharray="10 7" opacity={0.6} />

      {/* 镜面 + 背面斜线 */}
      <line x1={mx} y1={view.y(mh)} x2={mx} y2={view.y(-mh)} stroke={INK} strokeWidth={3.4} />
      {Array.from({ length: 8 }, (_, i) => {
        const y = view.y(mh) + ((view.y(-mh) - view.y(mh)) * (i + 0.5)) / 8
        return <line key={i} x1={mx} y1={y} x2={mx + 14} y2={y + 12} stroke={INK} strokeWidth={1.4} opacity={0.65} />
      })}

      {showAnswer
        ? rays.map((r, i) => seg(r.a, r.b, view, { color: r.color, dashed: r.dashed, width: 1.9 }))
        : null}

      <Arrow x={view.x(-u)} y0={view.y(0)} y1={view.y(h)} color={INK} />
      {label([-u, h], '物', view, { dy: -12, color: INK })}

      {showAnswer ? (
        <>
          <Arrow x={view.x(u)} y0={view.y(0)} y1={view.y(h)} color={SOFT} dashed />
          {label([u, h], '虚像', view, { dy: -12, color: SOFT })}
        </>
      ) : (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          先自己画出两条反射光线，再核对像的位置
        </text>
      )}
    </Frame>
  )
}

/* ── 3. 光的折射 ─────────────────────────────────────────────────────── */

function RefractionScene({ spec, showAnswer = true }: { spec: OpticsSpec; showAnswer?: boolean }) {
  const n1 = Math.max(spec.n1 ?? 1, 1e-6)
  const n2 = Math.max(spec.n2 ?? 1.33, 1e-6)
  const inc = Math.min(Math.max(spec.incidence ?? 45, 0), 89)
  const rad = (deg: number) => (deg * Math.PI) / 180
  const sinR = (n1 * Math.sin(rad(inc))) / n2
  const totalInternal = sinR > 1
  const refr = totalInternal ? inc : (Math.asin(sinR) * 180) / Math.PI

  const L = 10
  const origin: Pt = [0, 0]
  const start: Pt = [-L * Math.sin(rad(inc)), L * Math.cos(rad(inc))]
  const end: Pt = totalInternal
    ? [L * Math.sin(rad(inc)), L * Math.cos(rad(inc))]
    : [L * Math.sin(rad(refr)), -L * Math.cos(rad(refr))]

  const bbox: Pt[] = [
    start,
    origin,
    end,
    [0, L],
    [0, -L],
    [-L * 0.6, 0],
    [L * 0.6, 0],
  ]
  const view = fitView(bbox)
  const ox = view.x(0)
  const oy = view.y(0)

  return (
    <Frame spec={spec}>
      {/* 界面 + 法线 */}
      <line x1={view.x(-L * 0.62)} y1={oy} x2={view.x(L * 0.62)} y2={oy} stroke={INK} strokeWidth={2.4} />
      <line x1={ox} y1={view.y(L)} x2={ox} y2={view.y(-L)} stroke={SOFT} strokeWidth={1.6} strokeDasharray="8 6" />

      {/* 入射光 / 折射（或全反射）光 */}
      <line
        x1={view.x(start[0])}
        y1={view.y(start[1])}
        x2={ox}
        y2={oy}
        stroke={RAY_A}
        strokeWidth={2.2}
        strokeLinecap="round"
      />
      {showAnswer ? (
        <line
          x1={ox}
          y1={oy}
          x2={view.x(end[0])}
          y2={view.y(end[1])}
          stroke={totalInternal ? RAY_C : RAY_B}
          strokeWidth={2.2}
          strokeLinecap="round"
        />
      ) : null}

      {label([0, L * 0.92], `介质 1  n₁=${n1}`, view, { dy: -8, anchor: 'start', color: SOFT })}
      {label([0, -L * 0.82], `介质 2  n₂=${n2}`, view, { dy: 20, anchor: 'start', color: SOFT })}
      {label([-L * 0.13, L * 0.26], 'i', view, { dy: -4, color: RAY_A })}
      {showAnswer
        ? label([L * 0.14, -L * 0.24], totalInternal ? 'i′' : 'r', view, {
            dy: 14,
            color: totalInternal ? RAY_C : RAY_B,
          })
        : null}
      {!showAnswer ? (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          先用 n₁ sin i = n₂ sin r 判断折射角，再核对光路
        </text>
      ) : totalInternal ? (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          发生全反射：折射角不再存在，光线全部返回介质 1
        </text>
      ) : null}
    </Frame>
  )
}

/* ── 2b. 凹面镜 / 凸面镜（近轴示意） ─────────────────────────────────── */

function CurvedMirrorScene({ spec, showAnswer = true }: { spec: OpticsSpec; showAnswer?: boolean }) {
  const fMag = Math.abs(spec.focal ?? 10) || 10
  const concave = spec.mirror !== 'convex'
  const f = concave ? fMag : -fMag
  const u = Math.max(spec.objectDistance ?? fMag * 3, 1e-6)
  const h = Math.max(spec.objectHeight ?? fMag * 0.4, 1e-6)
  const v = (u * f) / (u - f)
  const imgH = (-v / u) * h
  const real = v > 0
  const imageX = -v
  const Fx = -f
  const R = 2 * fMag
  const centerX = concave ? -R : R
  const mirrorH = Math.max(h, Math.abs(imgH), fMag * 0.9) * 1.2
  const xLeft = Math.min(-u, imageX, Fx) - fMag * 0.6
  const xRight = fMag * 0.5

  const surfaceX = (y: number) => {
    const inside = Math.max(R * R - y * y, 0)
    return centerX + (concave ? 1 : -1) * Math.sqrt(inside)
  }
  const arc: Pt[] = []
  for (let i = 0; i <= 24; i += 1) {
    const y = mirrorH - (2 * mirrorH * i) / 24
    arc.push([surfaceX(y), y])
  }

  const refDir = (mirrorY: number): Pt => {
    const len = Math.hypot(Fx, mirrorY) || 1
    return [(-Math.abs(Fx) / len) * fMag, (Fx > 0 ? mirrorY : -mirrorY) / len * fMag]
  }
  const rays: Array<{ a: Pt; b: Pt; color: string; dashed?: boolean }> = []
  const push = (a: Pt, b: Pt, color: string, dashed?: boolean) => rays.push({ a, b, color, dashed })

  // 平行主轴 → 反射后过焦点（凸面镜为反向延长过焦点）
  push([-u, h], [0, h], RAY_A)
  const d1 = refDir(h)
  push([0, h], [xLeft, h + (d1[1] / d1[0]) * xLeft], RAY_A)
  // 顶点光线：入射到镜面顶点，反射角对称
  push([-u, h], [0, 0], RAY_B)
  push([0, 0], [xLeft, (h / u) * xLeft], RAY_B)
  if (imageX < 0 || !real) {
    push([0, h], [imageX, imgH], SOFT, true)
    push([0, 0], [imageX, imgH], SOFT, true)
  }

  const bbox: Pt[] = [
    [xLeft, 0],
    [xRight, 0],
    [0, mirrorH],
    [0, -mirrorH],
    [-u, 0],
    [-u, h],
    [Fx, 0],
    [centerX, 0],
    [imageX, 0],
    [imageX, imgH],
    ...arc,
    ...rays.flatMap((ray) => [ray.a, ray.b]),
  ]
  const view = fitView(bbox)
  const mirrorPath = arc
    .map((point, index) => `${index === 0 ? 'M' : 'L'} ${view.x(point[0])} ${view.y(point[1])}`)
    .join(' ')

  return (
    <Frame spec={spec}>
      <line x1={view.x(xLeft)} y1={view.y(0)} x2={view.x(xRight)} y2={view.y(0)}
        stroke={SOFT} strokeWidth={1.2} strokeDasharray="10 7" opacity={0.7} />
      <path d={mirrorPath} fill="none" stroke={ACCENT} strokeWidth={3.2} strokeLinecap="round" />
      {[Fx, centerX].map((fx, index) => (
        <g key={`${fx}-${index}`}>
          <circle cx={view.x(fx)} cy={view.y(0)} r={3.4} fill={SOFT} />
          <text x={view.x(fx)} y={view.y(0) + 20} textAnchor="middle" fontSize={13} fill={SOFT}>
            {index === 0 ? 'F' : 'C'}
          </text>
        </g>
      ))}
      {showAnswer
        ? rays.map((ray, index) => seg(ray.a, ray.b, view, { color: ray.color, dashed: ray.dashed, width: 1.9 }))
        : null}
      <Arrow x={view.x(-u)} y0={view.y(0)} y1={view.y(h)} color={INK} />
      {label([-u, h], '物', view, { dy: -12, color: INK })}
      {showAnswer ? (
        <>
          <Arrow x={view.x(imageX)} y0={view.y(0)} y1={view.y(imgH)}
            color={real ? ACCENT : SOFT} dashed={!real} />
          {label([imageX, imgH], real ? '实像' : '虚像', view, {
            dy: imgH > 0 ? -12 : 22,
            color: real ? ACCENT : SOFT,
          })}
        </>
      ) : (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          先画平行主轴和到顶点的两条光线，再核对像
        </text>
      )}
    </Frame>
  )
}

/* ── 2c. 眼睛 / 多层介质 / 双透镜（望远镜、显微镜） ─────────────────── */

function EyeScene({ spec, showAnswer = true }: { spec: OpticsSpec; showAnswer?: boolean }) {
  const condition = spec.condition ?? 'normal'
  const u = Math.max(spec.objectDistance ?? 180, 40)
  const h = Math.max(spec.objectHeight ?? 30, 5)
  const retinaX = 80
  const focusX = condition === 'myopia' ? 52 : condition === 'hyperopia' ? 124 : retinaX
  const eyeCx = 20
  const lensX = -20
  const frontX = -50
  const correction = Boolean(spec.correction)
  const correctionX = -95

  const rays: Array<{ a: Pt; b: Pt; color: string }> = []
  const push = (a: Pt, b: Pt, color: string) => rays.push({ a, b, color })
  push([-u, h], [lensX, 12], RAY_A)
  push([-u, h], [lensX, -12], RAY_B)
  for (const [startY, color] of [[12, RAY_A], [-12, RAY_B]] as Array<[number, string]>) {
    const dx = focusX - lensX
    const dy = 0 - startY
    const t = (retinaX - lensX) / (dx || 1)
    push([lensX, startY], [retinaX, startY + dy * t], color)
    if (condition === 'hyperopia') {
      push([lensX, startY], [focusX, 0], color)
    }
  }
  if (correction) {
    push([-u, h], [correctionX, 18], RAY_A)
    push([-u, h], [correctionX, -18], RAY_B)
    push([correctionX, 18], [retinaX, 0], RAY_A)
    push([correctionX, -18], [retinaX, 0], RAY_B)
  }

  const bbox: Pt[] = [
    [-u, 0], [-u, h], [eyeCx - 70, 0], [eyeCx + 70, 0], [0, 60], [0, -60],
    [retinaX, 0], [focusX, 0], ...rays.flatMap((r) => [r.a, r.b]),
  ]
  const view = fitView(bbox)
  const eyeTop = view.y(55)
  const eyeBottom = view.y(-55)
  const eyeMid = view.y(0)

  return (
    <Frame spec={spec}>
      {/* 眼球、角膜/晶状体、视网膜 */}
      <ellipse cx={view.x(eyeCx)} cy={eyeMid} rx={70 * view.scale} ry={55 * view.scale}
        fill="var(--muted, #f3f4f6)" fillOpacity={0.16} stroke={INK} strokeWidth={2.3} />
      <ellipse cx={view.x(lensX)} cy={eyeMid} rx={9 * view.scale} ry={24 * view.scale}
        fill="none" stroke={ACCENT} strokeWidth={2.4} />
      <path d={`M ${view.x(retinaX)} ${eyeTop + 6} Q ${view.x(retinaX + 14)} ${eyeMid} ${view.x(retinaX)} ${eyeBottom - 6}`}
        fill="none" stroke={INK} strokeWidth={2.4} />
      {correction ? (
        <ellipse cx={view.x(correctionX)} cy={eyeMid} rx={5 * view.scale} ry={32 * view.scale}
          fill={ACCENT} fillOpacity={0.08} stroke={ACCENT} strokeWidth={2} />
      ) : null}

      <line x1={view.x(-u - 20)} y1={eyeMid} x2={view.x(130)} y2={eyeMid}
        stroke={SOFT} strokeWidth={1.2} strokeDasharray="10 7" opacity={0.55} />
      {showAnswer
        ? rays.map((r, i) => seg(r.a, r.b, view, { color: r.color, width: 2 }))
        : null}
      <Arrow x={view.x(-u)} y0={eyeMid} y1={view.y(h)} color={INK} />
      {label([-u, h], '物', view, { dy: -12, color: INK })}
      <circle cx={view.x(focusX)} cy={eyeMid} r={4} fill={showAnswer ? ACCENT : SOFT} />
      {showAnswer ? label([focusX, 0], condition === 'normal' ? '视网膜上' : condition === 'myopia' ? '焦点在视网膜前' : '焦点在视网膜后',
        view, { dy: 24, color: ACCENT }) : null}
      {label([lensX, 24], '晶状体', view, { dy: -8, color: SOFT })}
      {label([retinaX, -44], '视网膜', view, { dy: 18, color: SOFT })}
      {correction ? label([correctionX, 40], '矫正镜', view, { dy: -8, color: ACCENT }) : null}
      {!showAnswer ? (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          先判断焦点落在视网膜前、上还是后，再想矫正镜怎么帮忙
        </text>
      ) : null}
    </Frame>
  )
}

function LayersScene({ spec, showAnswer = true }: { spec: OpticsSpec; showAnswer?: boolean }) {
  const layers = (spec.layers && spec.layers.length >= 2 ? spec.layers : [1, 1.33]).slice(0, 4)
  const inc = Math.min(Math.max(spec.incidence ?? 45, 0), 89)
  const rad = (deg: number) => (deg * Math.PI) / 180
  const thick = 70
  const top = thick * (layers.length - 1)
  const L = 85
  const start: Pt = [-L * Math.sin(rad(inc)), top + L * Math.cos(rad(inc))]
  const points: Pt[] = [start, [0, top]]
  let x = 0
  let y = top
  let angle = inc
  let tir = false
  for (let i = 0; i < layers.length - 1; i += 1) {
    const sinR = (layers[i] * Math.sin(rad(angle))) / layers[i + 1]
    if (sinR > 1) {
      tir = true
      break
    }
    angle = (Math.asin(sinR) * 180) / Math.PI
    const nextY = y - thick
    const nextX = x + Math.tan(rad(angle)) * thick
    points.push([nextX, nextY])
    x = nextX
    y = nextY
  }
  const bbox: Pt[] = [[-L, top], [L, top], [0, top + L], [0, -thick * layers.length], ...points]
  const view = fitView(bbox)
  const ox = view.x(0)

  return (
    <Frame spec={spec}>
      {layers.map((_, index) => {
        const yLine = top - index * thick
        return (
          <g key={`layer-${index}`}>
            <line x1={view.x(-L - 20)} y1={view.y(yLine)} x2={view.x(L + 20)} y2={view.y(yLine)}
              stroke={INK} strokeWidth={2.2} />
            <text x={view.x(-L - 10)} y={view.y(yLine) - 8} textAnchor="end" fontSize={13} fill={SOFT}>
              介质 {index + 1}  n{index + 1}={layers[index]}
            </text>
          </g>
        )
      })}
      {Array.from({ length: layers.length - 1 }, (_, index) => {
        const yLine = top - index * thick
        return <line key={`normal-${index}`} x1={ox} y1={view.y(yLine)} x2={ox} y2={view.y(yLine - thick)}
          stroke={SOFT} strokeWidth={1.3} strokeDasharray="7 6" opacity={0.6} />
      })}
      {showAnswer
        ? points.slice(0, -1).map((point, index) => (
            <line key={`ray-${index}`} x1={view.x(point[0])} y1={view.y(point[1])}
              x2={view.x(points[index + 1][0])} y2={view.y(points[index + 1][1])}
              stroke={index % 2 === 0 ? RAY_A : RAY_B} strokeWidth={2.3} strokeLinecap="round" />
          ))
        : null}
      {!showAnswer ? (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          逐层用 n₁ sin i = n₂ sin r 判断方向，注意可能全反射
        </text>
      ) : tir ? (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          某一层发生全反射：光线不再进入下一层
        </text>
      ) : null}
    </Frame>
  )
}

function TwoLensScene({ spec, showAnswer = true }: { spec: OpticsSpec; showAnswer?: boolean }) {
  const telescope = spec.mode !== 'microscope'
  const f1 = Math.max(spec.focal1 ?? 30, 1)
  const f2 = Math.max(spec.focal2 ?? 10, 1)
  const d = Math.max(spec.separation ?? (telescope ? f1 + f2 : f1 * 2.2), f1 + 2)
  const u = Math.max(spec.objectDistance ?? f1 * 1.6, 2)
  const h = Math.max(spec.objectHeight ?? f1 * 0.18, 2)
  const v1 = (u * f1) / (u - f1)
  const lenses: Array<{ x: number; label: string }> = [
    { x: 0, label: '物镜' },
    { x: d, label: '目镜' },
  ]
  const rays: Array<{ a: Pt; b: Pt; color: string; dashed?: boolean }> = []
  const push = (a: Pt, b: Pt, color: string, dashed?: boolean) => rays.push({ a, b, color, dashed })

  if (telescope) {
    // 远处物体：平行光入物镜 → 焦平面会聚 → 目镜后近似平行出射。
    const h0 = Math.max(h / 2, f1 * 0.18);
    const outY = -h0 * (f2 / f1);
    push([-100, h0], [0, h0], RAY_A)
    push([0, h0], [f1, 0], RAY_A)
    push([f1, 0], [d, outY], RAY_A)
    push([d, outY], [d + 110, outY], RAY_A)
    push([-100, -h0], [0, -h0], RAY_B)
    push([0, -h0], [f1, 0], RAY_B)
    push([f1, 0], [d, -outY], RAY_B)
    push([d, -outY], [d + 110, -outY], RAY_B)
  } else {
    push([-u, h], [0, h * 0.7], RAY_A)
    push([-u, h], [0, -h * 0.7], RAY_B)
    push([0, h * 0.7], [d, -h * 0.7], RAY_A)
    push([0, -h * 0.7], [d, h * 0.7], RAY_B)
  }

  const bbox: Pt[] = [
    [-u - 10, 0], [d + 120, 0], [-u, h], [v1, 0], [v1, -h], [0, h * 2], [0, -h * 2],
    [d, h * 2], [d, -h * 2], [f1, 0], ...rays.flatMap((r) => [r.a, r.b]),
  ]
  const view = fitView(bbox)
  const axisY = view.y(0)

  return (
    <Frame spec={spec}>
      <line x1={view.x(-u - 20)} y1={axisY} x2={view.x(d + 40)} y2={axisY}
        stroke={SOFT} strokeWidth={1.2} strokeDasharray="10 7" opacity={0.55} />
      {lenses.map((lens) => (
        <g key={lens.label}>
          <ellipse cx={view.x(lens.x)} cy={axisY} rx={7 * view.scale} ry={48 * view.scale}
            fill={ACCENT} fillOpacity={0.08} stroke={ACCENT} strokeWidth={2.4} />
          <text x={view.x(lens.x)} y={axisY + 62} textAnchor="middle" fontSize={14} fill={SOFT}>{lens.label}</text>
        </g>
      ))}
      {showAnswer
        ? rays.map((r, i) => seg(r.a, r.b, view, { color: r.color, dashed: r.dashed, width: 2 }))
        : null}
      {!telescope ? (
        <>
          <Arrow x={view.x(-u)} y0={axisY} y1={view.y(h)} color={INK} />
          {label([-u, h], '物', view, { dy: -12, color: INK })}
          {showAnswer ? <Arrow x={view.x(v1)} y0={axisY} y1={view.y(-h)} color={SOFT} dashed /> : null}
        </>
      ) : null}
      {!showAnswer ? (
        <text x={W / 2} y={H - 12} textAnchor="middle" fontSize={14} fill={SOFT}>
          先分清物镜和目镜，再看中间像落在哪里
        </text>
      ) : null}
    </Frame>
  )
}

export function OpticsDiagram({ spec, showAnswer = true }: { spec: OpticsSpec; showAnswer?: boolean }) {
  if (spec.scene === 'eye') return <EyeScene spec={spec} showAnswer={showAnswer} />
  if (spec.scene === 'layers') return <LayersScene spec={spec} showAnswer={showAnswer} />
  if (spec.scene === 'two-lens') return <TwoLensScene spec={spec} showAnswer={showAnswer} />
  if (spec.scene === 'mirror') {
    if (spec.mirror === 'concave' || spec.mirror === 'convex') {
      return <CurvedMirrorScene spec={spec} showAnswer={showAnswer} />
    }
    return <MirrorScene spec={spec} showAnswer={showAnswer} />
  }
  if (spec.scene === 'refraction') return <RefractionScene spec={spec} showAnswer={showAnswer} />
  return <LensScene spec={spec} showAnswer={showAnswer} />
}
