'use client'
/**
 * Scene3DDiagram —— 3D 线框场景渲染器（figure 契约 space:"3d" v1）。
 *
 * 自研正交投影 + 指针拖动旋转，**零依赖**。为什么不用 Three.js：
 * 试卷立体图形是线框（实线棱 + 虚线隐藏棱），投影几何 ~200 行纯数学就能
 * 确定性画出；Three.js 的价值在面着色/光照，等需要"实体感"的场景再引入，
 * spec 契约不变、渲染器可换（见 diagram-spec.md §6）。
 *
 * 确定性纪律：
 *  - 投影是纯函数 `projectPoint`（可单测，不碰 canvas）；
 *  - 视角只来自 spec.view + 用户拖动，**没有自动旋转**——reduced-motion 下
 *    画面完全静止，截图取证可复现；
 *  - 虚线棱由 spec 声明（style:"dashed"），渲染器不做遮挡判定。
 *
 * 浮层放大（2026-11-02 用户需求）：图卡「放大查看」→ 全屏浮层大画布；
 * 主图与浮层**共享同一视角状态**——放大瞬间保持当前旋转角度，浮层内继续
 * 拖旋；Esc / 点背景关闭。GeoGebra 观感：浅色制图面板 + 半透明面 +
 * 彩色坐标轴 + 光晕标签，与主题解耦。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { applyScene3DParams, paramDisplay, scene3DParamDefaults, scene3DParams, scene3DParamsKey } from '@/lib/scene3d-param'
import { computeCrossSection, computeUnfoldNet, fitNetView } from '@/lib/scene3d-geometry'
import { usableStepView, verifyScene3D } from './verify'
import { projectPoint, type SceneView } from './scene3d-projection'
import type { Scene3DSpec } from './types'

// 投影/视图定义在 scene3d-projection.ts（无 React 依赖），此处转出保持既有引用不变。
export { projectPoint, type SceneView } from './scene3d-projection'

const DEFAULT_VIEW: SceneView = { yaw: -32, pitch: 18, zoom: 1 }

function specView(spec: Scene3DSpec): SceneView {
  return {
    yaw: spec.view?.yaw ?? DEFAULT_VIEW.yaw,
    pitch: spec.view?.pitch ?? DEFAULT_VIEW.pitch,
    zoom: spec.view?.zoom ?? DEFAULT_VIEW.zoom,
  }
}

// 制图仪色板：light = 试卷纸（默认，浮层/课件），dark = 讲解页舞台（V9 DEMO）。
// 同一套几何语义，两种底色下都要可读：暗底用亮青棱 + 金色焦点（DEMO 观感）。
export type SceneTone = 'light' | 'dark'

interface ScenePalette {
  ink: string
  muted: string
  accent: string
  halo: string
  edge: string
  /** 面填充的 RGB 分量（透明度由 spec/渲染器决定） */
  face: string
  point: string
  panel: string
}

const PALETTES: Record<SceneTone, ScenePalette> = {
  light: {
    ink: '#1a2433', muted: '#8a93a5', accent: '#0f3fbf', halo: '#f7f9fc',
    edge: '#1d5bd8', face: '96, 156, 255', point: '#ffffff', panel: '#f7f9fc',
  },
  dark: {
    ink: '#ECE8DC', muted: '#9BA49B', accent: '#DDC088', halo: '#0E1614',
    edge: '#7FBFAE', face: '127, 191, 174', point: '#0E1614', panel: '#0E1614',
  },
}

// 浮层/默认工具栏沿用 light 色板
const LIGHT = PALETTES.light
const INK = LIGHT.ink
const MUTED = LIGHT.muted
const ACCENT = LIGHT.accent
const EDGE_SOLID = LIGHT.edge
const PANEL = LIGHT.panel

interface SceneCanvasProps {
  spec: Scene3DSpec
  view: SceneView
  setView: (v: SceneView) => void
  logicalW: number
  logicalH: number
  className?: string
  ariaLabel: string
  /** 当前讲解步骤（anatomy 式分步聚焦；undefined = 不聚焦） */
  activeStep?: number
  /** 底色：试卷纸 / 讲解舞台 */
  tone?: SceneTone
  /** 透明面开关（讲解页工具栏） */
  facesEnabled?: boolean
  /** 展开图（net）视图：把立体面沿共享棱摊平在 2D 平面 */
  unfolded?: boolean
  /** 展开动画进度 0..1（1 = 完全摊平） */
  unfoldProgress?: number
}

/** 单个画布：指针拖旋 + 绘制。主图与放大浮层共用同一套绘制逻辑与视角。 */
/** 当前步骤的聚焦集（anatomy 式分步消隐）。null = 本步不聚焦（全部等权）。 */
export function stepFocusSet(
  spec: Scene3DSpec,
  activeStep?: number,
): Set<string> | null {
  const st = activeStep !== undefined ? spec.steps?.[activeStep] : null
  if (!st || !Array.isArray(st.focus)) return null
  const ids = st.focus.filter((x): x is string => typeof x === 'string')
  return ids.length > 0 ? new Set(ids) : null
}

function SceneCanvas({
  spec, view, setView, logicalW, logicalH, className, ariaLabel, activeStep,
  tone = 'light', facesEnabled = true, unfolded = false, unfoldProgress = 1,
}: SceneCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const dragRef = useRef<{ x: number; y: number } | null>(null)
  const [dragging, setDragging] = useState(false)
  const C = PALETTES[tone]

  const onPointerDown = useCallback((e: React.PointerEvent<HTMLCanvasElement>) => {
    dragRef.current = { x: e.clientX, y: e.clientY }
    setDragging(true)
    e.currentTarget.setPointerCapture(e.pointerId)
  }, [])

  const onPointerMove = useCallback((e: React.PointerEvent<HTMLCanvasElement>) => {
    const start = dragRef.current
    if (!start) return
    const dx = e.clientX - start.x
    const dy = e.clientY - start.y
    dragRef.current = { x: e.clientX, y: e.clientY }
    setView({
      yaw: view.yaw + dx * 0.5,
      pitch: Math.max(-85, Math.min(85, view.pitch + dy * 0.5)),
      zoom: view.zoom,
    })
  }, [setView, view])

  const onPointerUp = useCallback(() => {
    dragRef.current = null
    setDragging(false)
  }, [])

  // 滚轮缩放（DEMO 工具栏同款）：0.5x–3x，指针拖旋不变
  const onWheel = useCallback((e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault()
    const next = Math.max(0.5, Math.min(3, view.zoom * (e.deltaY > 0 ? 0.9 : 1.1)))
    setView({ ...view, zoom: next })
  }, [setView, view])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = window.devicePixelRatio || 1
    canvas.width = logicalW * dpr
    canvas.height = logicalH * dpr
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, logicalW, logicalH)

    const points = new Map(spec.points.map(p => [p.id || p.name || "", p]))
    const labelOf = (p: Scene3DSpec["points"][number]) => p.label ?? p.id ?? p.name ?? ""
    // 居中：用**所有点投影的包围盒**取中心，任何视角下图形都在画布正中
    const projected = spec.points.map(p => ({ p, pr: projectPoint(p.at, view) }))
    const cx0 = projected.reduce((a, it) => a + it.pr.x, 0) / Math.max(projected.length, 1)
    const cy0 = projected.reduce((a, it) => a + it.pr.y, 0) / Math.max(projected.length, 1)
    // 比例随画布逻辑尺寸走：放大浮层（1120 逻辑宽）里图形是真放大，不是白板居中小图
    // 自动取景（2026-11-24）：按投影包围盒撑满画布，默认就看得清，
    // 不用先滚轮放大。0.80/0.78 是给标签留的边距；用户滚轮缩放仍在其上叠加。
    const spanX = Math.max(1e-6, Math.max(...projected.map((it) => it.pr.x)) - Math.min(...projected.map((it) => it.pr.x)))
    const spanY = Math.max(1e-6, Math.max(...projected.map((it) => it.pr.y)) - Math.min(...projected.map((it) => it.pr.y)))
    // 留出固定边距给顶点标签（约 28/24px），避免标签贴边被裁掉。
    const padX = 28
    const padY = 32
    const fit = Math.min((logicalW - padX * 2) / spanX, (logicalH - padY * 2) / spanY)
    const S = Math.max(8, Math.min(520, fit)) * view.zoom
    const toScreen = (pr: { x: number; y: number }) => ({
      x: logicalW / 2 + (pr.x - cx0) * S,
      y: logicalH / 2 - (pr.y - cy0) * S, // 画布 y 向下 → 翻转
    })

    const haloText = (
      text: string, x: number, y: number,
      fill: string, font: string, align: CanvasTextAlign = 'left',
    ) => {
      // 标签光晕：先描底色再填字——任何背景下可读
      ctx.font = font
      ctx.textAlign = align
      ctx.lineJoin = 'round'
      ctx.strokeStyle = C.halo
      ctx.lineWidth = 4
      ctx.strokeText(text, x, y)
      ctx.fillStyle = fill
      ctx.fillText(text, x, y)
    }

    // 展开图（net）：只画 2D 摊开面，不画 3D 投影
    if (unfolded) {
      const netFaces = (spec.faces ?? []).map(f => {
        const ids = Array.isArray(f.ids) ? f.ids
          : Array.isArray((f as { vertices?: unknown }).vertices)
            ? ((f as unknown as { vertices: string[] }).vertices)
            : Array.isArray(f)
              ? (f as unknown as string[])
              : []
        return { ...f, ids }
      }).filter(f => f.ids.length >= 3 && f.ids.every(id => points.has(id)))
      const nets = computeUnfoldNet(
        spec.points.map(p => ({ id: p.id || p.name || '', at: p.at })),
        netFaces,
      )
      const fitted = nets ? fitNetView(nets, logicalW, logicalH, 56) : null
      if (nets && fitted) {
        // 动画：顶点从当前 3D 投影位置插值到摊平后的 2D 位置（smoothstep）。
        const raw = Math.max(0, Math.min(1, unfoldProgress))
        const t = raw * raw * (3 - 2 * raw)
        const screenById = new Map<string, [number, number]>()
        for (const face of nets) {
          const poly: Array<[number, number]> = []
          face.ids.forEach((id, index) => {
            const p = points.get(id)
            const target = fitted.toScreen(face.poly[index])
            if (!p) return
            const from = toScreen(projectPoint(p.at, view))
            const xy: [number, number] = [
              from.x + (target[0] - from.x) * t,
              from.y + (target[1] - from.y) * t,
            ]
            poly.push(xy)
            if (!screenById.has(id)) screenById.set(id, xy)
          })
          if (poly.length < 3) continue
          ctx.beginPath()
          ctx.moveTo(poly[0][0], poly[0][1])
          for (let i = 1; i < poly.length; i += 1) ctx.lineTo(poly[i][0], poly[i][1])
          ctx.closePath()
          ctx.fillStyle = `rgba(${C.face}, 0.16)`
          ctx.fill()
          ctx.strokeStyle = C.edge
          ctx.lineWidth = 2
          ctx.setLineDash([])
          ctx.stroke()
        }
        screenById.forEach((xy, id) => {
          const p = points.get(id)
          ctx.beginPath()
          ctx.arc(xy[0], xy[1], 3, 0, Math.PI * 2)
          ctx.fillStyle = C.point
          ctx.fill()
          ctx.strokeStyle = C.edge
          ctx.lineWidth = 1.4
          ctx.stroke()
          if (p) {
            const label = p.label ?? p.id ?? p.name ?? ''
            if (label) haloText(label, xy[0] + 7, xy[1] - 8, C.ink, '600 14px var(--k12-font-sans, sans-serif)')
          }
        })
        ctx.globalAlpha = 1
        return
      }
    }

    // ── ① 实体面（画家算法：远的先画）。半透明蓝面让"体"读作体 ──
    const depthOf = (ids: string[]): number => {
      const ds = ids
        .map(id => spec.points.find(p => (p.id || p.name) === id))
        .filter(Boolean)
        .map(p => projectPoint(p!.at, view).depth)
      return ds.length ? ds.reduce((a, b) => a + b, 0) / ds.length : 0
    }
    // LLM 补生成的 spec 曾用 "vertices" 专名（真机 2026-11-04：face 缺 ids →
    // undefined.length 崩掉整页）。渲染器对字段名容错：ids ?? vertices，
    // 且 face 项非数组形态一律剔除——一个坏面不许拖死整幅 3D。
    const faces = (spec.faces ?? [])
      .map(f => {
        // 三种历史形态都接住：{ids}（契约）/ {vertices}（LLM 别名）/ 裸 id 数组
        const ids = Array.isArray(f.ids) ? f.ids
          : Array.isArray((f as { vertices?: unknown }).vertices)
            ? ((f as unknown as { vertices: string[] }).vertices)
            : Array.isArray(f)
              ? (f as unknown as string[])
              : []
        return { ...f, ids }
      })
      .filter(f => f.ids.length >= 3 && f.ids.every(id => points.has(id)))
      .sort((a, b) => depthOf(a.ids) - depthOf(b.ids))
    for (const face of facesEnabled ? faces : []) {
      const poly = face.ids.map(id => {
        const p = points.get(id)
        return p ? toScreen(projectPoint(p.at, view)) : null
      }).filter(Boolean) as Array<{ x: number; y: number }>
      if (poly.length < 3) continue
      ctx.beginPath()
      ctx.moveTo(poly[0].x, poly[0].y)
      for (let i = 1; i < poly.length; i++) ctx.lineTo(poly[i].x, poly[i].y)
      ctx.closePath()
      ctx.fillStyle = `rgba(${C.face}, ${face.opacity ?? 0.16})`
      ctx.fill()
    }

    // ── ② 坐标轴（向量/坐标系题）：GeoGebra 惯例 x 红 / y 绿 / z 蓝 ──
    const AXIS_COLORS = { x: '#e05252', y: '#3fa455', z: '#3b6fe0' }
    if (spec.axes) {
      const o = points.get(spec.axes.origin)
      if (o) {
        const oo = toScreen(projectPoint(o.at, view))
        const L = spec.axes.length
        const dirs: Array<[string, [number, number, number], string]> = [
          ['x', [1, 0, 0], AXIS_COLORS.x],
          ['y', [0, 1, 0], AXIS_COLORS.y],
          ['z', [0, 0, 1], AXIS_COLORS.z],
        ]
        for (const [name, dir, color] of dirs) {
          const tipW = { x: o.at[0] + dir[0] * L, y: o.at[1] + dir[1] * L, z: o.at[2] + dir[2] * L }
          const tip = toScreen(projectPoint([tipW.x, tipW.y, tipW.z], view))
          const ticks = spec.axes.ticks ?? 0
          ctx.strokeStyle = color
          ctx.lineWidth = 1.6
          ctx.setLineDash([])
          ctx.beginPath(); ctx.moveTo(oo.x, oo.y); ctx.lineTo(tip.x, tip.y); ctx.stroke()
          ctx.font = '500 11px var(--k12-font-num, monospace)'
          for (let t = 1; t <= ticks; t++) {
            const tw = { x: o.at[0] + dir[0] * t, y: o.at[1] + dir[1] * t, z: o.at[2] + dir[2] * t }
            const tp = toScreen(projectPoint([tw.x, tw.y, tw.z], view))
            ctx.beginPath(); ctx.arc(tp.x, tp.y, 2, 0, Math.PI * 2); ctx.fillStyle = color; ctx.fill()
            const back = { x: o.at[0] + dir[0] * (t - 0.28), y: o.at[1] + dir[1] * (t - 0.28), z: o.at[2] + dir[2] * (t - 0.28) }
            const bp = toScreen(projectPoint([back.x, back.y, back.z], view))
            haloText(String(t), bp.x, bp.y, color, '500 11px var(--k12-font-num, monospace)', 'center')
          }
          const ang = Math.atan2(tip.y - oo.y, tip.x - oo.x)
          ctx.fillStyle = color
          ctx.beginPath()
          ctx.moveTo(tip.x + Math.cos(ang) * 9, tip.y + Math.sin(ang) * 9)
          ctx.lineTo(tip.x + Math.cos(ang + 2.5) * 7, tip.y + Math.sin(ang + 2.5) * 7)
          ctx.lineTo(tip.x + Math.cos(ang - 2.5) * 7, tip.y + Math.sin(ang - 2.5) * 7)
          ctx.closePath(); ctx.fill()
          const labW = { x: o.at[0] + dir[0] * (L + 0.5), y: o.at[1] + dir[1] * (L + 0.5), z: o.at[2] + dir[2] * (L + 0.5) }
          const lp = toScreen(projectPoint([labW.x, labW.y, labW.z], view))
          haloText(name, lp.x, lp.y, color, '600 13px var(--k12-font-sans, sans-serif)', 'center')
        }
      }
    }

    // ── ③ 棱：实线醒目亮蓝、遮挡棱虚线灰 ──
    // anatomy 式分步聚焦（2026-11-04）：当前步骤声明了 focus 时，
    // edges 缺失兜底（2026-11-09 真机：模型偶尔漏输出棱，画布只剩孤点）：
    // 按点序连成闭合环——几何关系可能不完整，但"看得见形体"比"几个孤点"强，
    // 并配 verify 徽章如实提示。就地补齐让下游（dashed 计数等）一致。
    const edgesForDraw: import('./types').Scene3DEdge[] =
      spec.edges && spec.edges.length > 0
        ? spec.edges
        : spec.points.length >= 2
          ? spec.points.map((pt, i) => ({
              from: String(pt.id ?? (pt as { name?: string }).name ?? `p${i}`),
              to: String(
                spec.points[(i + 1) % spec.points.length].id ??
                  (spec.points[(i + 1) % spec.points.length] as { name?: string }).name ??
                  `p${(i + 1) % spec.points.length}`,
              ),
            }))
          : []
    // 两端点都不在焦点集的棱降透明度——"沿着关键线段看懂空间关系"
    const focusSet = stepFocusSet(spec, activeStep)
    const edgeDimmed = (edge: { from: string; to: string }) =>
      focusSet !== null && !(focusSet.has(edge.from) && focusSet.has(edge.to))
    ctx.lineCap = 'round'
    for (const edge of edgesForDraw) {
      const a = points.get(edge.from)
      const b = points.get(edge.to)
      if (!a || !b) continue
      const dim = edgeDimmed(edge)
      const pa = toScreen(projectPoint(a.at, view))
      const pb = toScreen(projectPoint(b.at, view))
      ctx.globalAlpha = dim ? 0.16 : 1
      ctx.strokeStyle = edge.style === 'dashed' ? C.muted : C.edge
      ctx.lineWidth = edge.style === 'dashed' ? 1.8 : 2.6
      ctx.setLineDash(edge.style === 'dashed' ? [7, 6] : [])
      ctx.beginPath()
      ctx.moveTo(pa.x, pa.y)
      ctx.lineTo(pb.x, pb.y)
      ctx.stroke()
      ctx.setLineDash([])
      if (edge.label) {
        const mx = (pa.x + pb.x) / 2
        const my = (pa.y + pb.y) / 2
        ctx.setLineDash([])
        haloText(edge.label, mx + 6, my - 6, C.accent, '600 14px var(--k12-font-num, monospace)')
      }
    }
    ctx.setLineDash([])

    // ── ③.2 截面：过 crossSection.plane 三点的平面与棱框求交 ──
    if (spec.crossSection) {
      const section = computeCrossSection(
        spec.points.map(p => ({ id: p.id || p.name || '', at: p.at })),
        edgesForDraw,
        spec.crossSection.plane,
      )
      if (section && section.poly.length >= 3) {
        const sec = section.poly.map(pt => toScreen(projectPoint(pt, view)))
        ctx.beginPath()
        ctx.moveTo(sec[0].x, sec[0].y)
        for (let i = 1; i < sec.length; i += 1) ctx.lineTo(sec[i].x, sec[i].y)
        ctx.closePath()
        ctx.fillStyle = `rgba(${C.face}, 0.3)`
        ctx.fill()
        ctx.strokeStyle = C.accent
        ctx.lineWidth = 2.2
        ctx.setLineDash([7, 5])
        ctx.stroke()
        ctx.setLineDash([])
        const cx = sec.reduce((sum, p) => sum + p.x, 0) / sec.length
        const cy = sec.reduce((sum, p) => sum + p.y, 0) / sec.length
        haloText(
          (spec.crossSection.label || '截面').trim(),
          cx, cy, C.accent, '600 15px var(--k12-font-sans, sans-serif)', 'center',
        )
      }
    }

    // ── ③.5 所求目标线段（2026-11-10）：金色虚线 + "XX = ?"——上游解题
    // 标注图的关键一层。条件图只画条件，这条线让孩子一眼看见"题目要什么"。
    const targetColor = tone === 'dark' ? '#DDC088' : '#B7791F'
    for (const tgt of spec.targets ?? []) {
      const a = points.get(tgt.from)
      const b = points.get(tgt.to)
      if (!a || !b) continue
      const pa = toScreen(projectPoint(a.at, view))
      const pb = toScreen(projectPoint(b.at, view))
      ctx.globalAlpha = 1
      ctx.strokeStyle = targetColor
      ctx.lineWidth = 2.8
      ctx.setLineDash([9, 6])
      ctx.beginPath()
      ctx.moveTo(pa.x, pa.y)
      ctx.lineTo(pb.x, pb.y)
      ctx.stroke()
      ctx.setLineDash([])
      const label = (tgt.label ?? '').trim() || `${tgt.from}${tgt.to} = ?`
      const mx = (pa.x + pb.x) / 2
      const my = (pa.y + pb.y) / 2
      haloText(label, mx + 8, my - 8, targetColor, '700 15px var(--k12-font-num, monospace)')
    }

    // ── ④ 点（白核蓝环）与标签（光晕）── 分步聚焦时非焦点点变淡、焦点点放大
    for (const { p, pr } of projected) {
      const pt = toScreen(pr)
      const name = p.id || p.name || ''
      const focused = focusSet === null ? null : focusSet.has(name)
      const dimPt = focused === false
      ctx.globalAlpha = dimPt ? 0.22 : 1
      ctx.beginPath(); ctx.arc(pt.x, pt.y, 5.5, 0, Math.PI * 2)
      ctx.fillStyle = C.edge; ctx.globalAlpha = dimPt ? 0.1 : 0.35; ctx.fill()
      ctx.globalAlpha = dimPt ? 0.22 : 1
      ctx.beginPath(); ctx.arc(pt.x, pt.y, focused ? 4 : 3, 0, Math.PI * 2)
      ctx.fillStyle = C.point; ctx.fill()
      ctx.strokeStyle = focused ? C.accent : C.edge; ctx.lineWidth = focused ? 2 : 1.5; ctx.stroke()
      const label = labelOf(p)
      if (label) {
        haloText(
          label, pt.x + (p.labelDx ?? 7), pt.y + (p.labelDy ?? -8),
          dimPt ? C.muted : C.ink, '600 15px var(--k12-font-sans, sans-serif)',
        )
      }
      ctx.globalAlpha = 1
    }
  }, [spec, view, logicalW, logicalH, activeStep, tone, facesEnabled, unfolded, unfoldProgress])

  return (
    <canvas
      ref={canvasRef}
      className={className}
      style={{
        display: 'block',
        width: '100%',
        maxWidth: logicalW,
        aspectRatio: `${logicalW} / ${logicalH}`,
        touchAction: 'none',
        cursor: dragging ? 'grabbing' : 'grab',
      }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onWheel={onWheel}
      role="img"
      aria-label={ariaLabel}
    />
  )
}

export function Scene3DDiagram({
  spec,
  viewSignal,
  activeStep,
  variant = 'default',
  tone,
}: {
  spec: Scene3DSpec
  /** 相机飞行信号（T5.7 联动）：nonce 变化即把视角切到指定角度 */
  viewSignal?: { view: SceneView; nonce: number }
  /** 当前解题步骤序号（步骤即镜头深化）：变化时相机飞到该步可用观察角 */
  activeStep?: number
  /** default = 独立图卡（课件/浮层）；stage = 讲解页大图舞台（无标题/无放大，带工具栏） */
  variant?: 'default' | 'stage'
  /** 舞台底色：由页面主题决定（dark 用亮青棱 + 金色焦点） */
  tone?: SceneTone
}) {
  const stage = variant === 'stage'
  const sceneTone: SceneTone = tone ?? (stage ? 'dark' : 'light')
  const [expanded, setExpanded] = useState(false)
  const [autoRotate, setAutoRotate] = useState(false)
  const [facesOn, setFacesOn] = useState(true)
  const [unfolded, setUnfolded] = useState(false)
  const [unfoldProgress, setUnfoldProgress] = useState(0)
  useEffect(() => {
    if (!unfolded) {
      setUnfoldProgress(0)
      return
    }
    if (
      typeof window === 'undefined' ||
      (typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches)
    ) {
      setUnfoldProgress(1)
      return
    }
    let raf = 0
    const started = performance.now()
    const duration = 420
    const tick = (now: number) => {
      const p = Math.min(1, (now - started) / duration)
      setUnfoldProgress(p)
      if (p < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [unfolded])
  const canUnfold = useMemo(
    () =>
      computeUnfoldNet(
        spec.points.map(p => ({ id: p.id || p.name || '', at: p.at })),
        spec.faces,
      ) !== null,
    [spec],
  )
  const unfoldKey = `${spec.points.length}:${spec.edges?.length ?? 0}:${JSON.stringify(spec.points.map(p => p.at))}:${JSON.stringify(spec.faces ?? [])}`
  useEffect(() => {
    setUnfolded(false)
  }, [unfoldKey])

  /* 可调参数（2026-11-24）：1–3 个点各沿自己的线段移动，其余几何不动。
     默认位置来自各自 value（缺省中点）；几何校验仍按 spec 原坐标。 */
  const params = useMemo(() => scene3DParams(spec), [spec])
  const paramKey = scene3DParamsKey(params)
  const [paramState, setParamState] = useState<{ key: string; ts: number[] } | null>(null)
  const paramTs = paramState && paramState.key === paramKey ? paramState.ts : scene3DParamDefaults(params)
  const setParamT = useCallback(
    (index: number, t: number) => {
      const clamped = Math.max(0, Math.min(1, t))
      setParamState((prev) => {
        const base = prev && prev.key === paramKey ? prev.ts : scene3DParamDefaults(params)
        return { key: paramKey, ts: base.map((value, i) => (i === index ? clamped : value)) }
      })
    },
    [paramKey, params],
  )
  const drawnSpec = useMemo(
    () => (params.length ? { ...spec, points: applyScene3DParams(spec.points, params, paramTs) } : spec),
    [spec, params, paramTs],
  )

  /* 视角 = 基准视角 ∩ 用户手动视角（2026-11-04 改写）。
   *
   * 原来用两个 effect 把 prop 变化"写进" state（`setView(viewSignal.view)`、
   * `setView(usableStepView(...))`）。那有两个毛病：
   *  ① 每次 prop 变都多一轮渲染（effect 里 setState → 级联渲染）；
   *  ② 用户拖过视角之后再切步骤时，**effect 与拖动会打架**，表现为视角"先飞走再弹回"。
   *
   * 现在改成渲染期派生：`manual` 带上它对应的基准键，键一变就自然失效，
   * 回到基准视角；用户拖动则写一条带当前键的 manual。没有 effect、没有中间态。
   */
  const signalView = viewSignal ? viewSignal.view : null
  const stepView = activeStep === undefined ? null : usableStepView(spec, activeStep)
  const baseView = signalView ?? stepView ?? specView(spec)
  // 基准键：任一来源变化 → 之前手动拖的视角作废
  const baseKey = `${viewSignal?.nonce ?? '-'}|${activeStep ?? '-'}|${spec.points.length}:${spec.edges?.length ?? 0}`

  const [manual, setManual] = useState<{ key: string; view: SceneView } | null>(null)
  const view = manual && manual.key === baseKey ? manual.view : baseView
  const setView = useCallback(
    (next: SceneView) => setManual({ key: baseKey, view: next }),
    [baseKey],
  )

  const reset = useCallback(() => setManual(null), [])

  // 自动旋转（DEMO 工具栏）：仅动画循环，不改 spec 的确定性——关掉即回到手动态。
  // 最新值写进 ref 只在提交后做（渲染期写 ref 在并发渲染下会读到错帧）。
  const baseKeyRef = useRef(baseKey)
  const viewRef = useRef(view)
  useEffect(() => {
    baseKeyRef.current = baseKey
    viewRef.current = view
  })
  useEffect(() => {
    if (!autoRotate) return
    let raf = 0
    let last = 0
    const tick = (now: number) => {
      if (!last) last = now
      const dt = Math.min(48, Math.max(0, now - last))
      last = now
      const cur = viewRef.current
      // ~0.03°/ms ≈ 1.8°/帧：看得到在转，又不至于晕
      setManual({ key: baseKeyRef.current, view: { ...cur, yaw: cur.yaw + dt * 0.03 } })
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [autoRotate])

  const zoomBy = useCallback((factor: number) => {
    const next = Math.max(0.5, Math.min(3, view.zoom * factor))
    setView({ ...view, zoom: next })
  }, [setView, view])

  // 浮层打开时 Esc 关闭
  useEffect(() => {
    if (!expanded) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setExpanded(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [expanded])

  // 图可信闸门：checks 全过才亮绿。验证是纯数值（不随视角变化），渲染期一次即可。
  const report = verifyScene3D(spec)

  const toolbar = (large: boolean) => {
    if (stage) {
      /* DEMO 讲解页工具栏：复位 / 自动旋转 / 透明面 + 缩放（无放大浮层——
         舞台本身就是大图，再开浮层是重复动作）。 */
      return (
        <div className="k12-diagram__actions k12-diagram__stage-tools">
          <button type="button" className="k12-btn k12-btn--ghost k12-btn--sm" onClick={reset}>
            复位视角
          </button>
          <button
            type="button"
            className="k12-btn k12-btn--ghost k12-btn--sm"
            aria-pressed={autoRotate}
            onClick={() => setAutoRotate(v => !v)}
          >
            {autoRotate ? '自动旋转 · 开' : '自动旋转'}
          </button>
          <button
            type="button"
            className="k12-btn k12-btn--ghost k12-btn--sm"
            aria-pressed={facesOn}
            onClick={() => setFacesOn(v => !v)}
          >
            透明面 · {facesOn ? '开' : '关'}
          </button>
          {canUnfold ? (
            <button
              type="button"
              className="k12-btn k12-btn--ghost k12-btn--sm"
              aria-pressed={unfolded}
              onClick={() => setUnfolded(v => !v)}
            >
              {unfolded ? '折回立体' : '展开图'}
            </button>
          ) : null}
          <span className="k12-diagram__spacer" aria-hidden="true" />
          <button type="button" className="k12-btn k12-btn--ghost k12-btn--sm" aria-label="缩小" onClick={() => zoomBy(0.9)}>
            −
          </button>
          <span className="k12-diagram__zoom num">{Math.round(view.zoom * 100)}%</span>
          <button type="button" className="k12-btn k12-btn--ghost k12-btn--sm" aria-label="放大" onClick={() => zoomBy(1.1)}>
            ＋
          </button>
        </div>
      )
    }
    return (
      <div className="k12-diagram__actions">
        <button type="button" className="k12-btn k12-btn--ghost k12-btn--sm" onClick={reset}>
          复位视角
        </button>
        {!large && (
          <button type="button" className="k12-btn k12-btn--ghost k12-btn--sm" onClick={() => setExpanded(true)}>
            放大查看
          </button>
        )}
        <span className="k12-diagram__hint">拖动旋转 · 按住不放即可</span>
        {canUnfold ? (
          <button
            type="button"
            className="k12-btn k12-btn--ghost k12-btn--sm"
            aria-pressed={unfolded}
            onClick={() => setUnfolded(v => !v)}
          >
            {unfolded ? '折回立体' : '展开图'}
          </button>
        ) : null}
        {spec.checks && spec.checks.length > 0 && (
          /* 图可信闸门外显：让"图是可信的"成为界面上的一个事实，而不是默认假设 */
          <span
            className="k12-diagram__verify"
            data-verify={report.ok ? 'pass' : 'fail'}
            role="status"
          >
            {report.ok ? `几何校验 ${report.passed}/${report.passed + report.failed} ✓` : `几何校验未通过 ${report.passed}/${report.passed + report.failed}`}
          </span>
        )}
        {large && (
          <button type="button" className="k12-btn k12-btn--secondary k12-btn--sm" onClick={() => setExpanded(false)}>
            关闭
          </button>
        )}
      </div>
    )
  }

  const figureBody = (large: boolean) => (
    <>
      {!stage && spec.title ? (
        <figcaption className="k12-diagram__title" style={large ? { color: INK } : undefined}>
          {spec.title}
        </figcaption>
      ) : null}
      {!report.ok && (
        /* 图可信闸门的另一半：校验未通过 → 明确话术（"看着是直角实际不是"的图
           比没有图更误导）。读题管线已有一次坐标修复重试；走到这里的未通过 =
           修后仍不符，如实降级。 */
        <p className="k12-diagram__verifynote" role="status">
          这张示意图没有画准（几何校验 {report.passed}/{report.passed + report.failed}）——
          以题目文字为准，图中的形状与数值可能不对。
        </p>
      )}
      {/* 2026-11-09 真机裁决（用户：3/6 部分通过的图形状照样崩——面全叠在一处）：
          校验**未通过一律不渲染**图形。全过才画；无 checks 的 spec（模型没给校验）不拦。 */}
      {!report.ok && (spec.checks ?? []).length > 0 ? null : (
        <div style={!report.ok ? { opacity: 0.45 } : undefined}>
          <SceneCanvas
            spec={drawnSpec}
            view={view}
            setView={setView}
            logicalW={large ? 940 : stage ? 760 : 560}
            logicalH={large ? 560 : stage ? 460 : 340}
            className="k12-diagram__canvas"
            ariaLabel={spec.title || '立体图形（可拖动旋转）'}
            activeStep={activeStep}
            tone={sceneTone}
            facesEnabled={facesOn}
            unfolded={unfolded}
            unfoldProgress={unfoldProgress}
          />
        </div>
      )}
      {params.length ? (
        <div className="k12-diagram__console" data-scene3d-console={params.length}>
          {params.map((param, index) => {
            const id = `scene3d-param-${param.point}-${index}`
            const value = paramTs[index] ?? 0
            const text = param.label || '拖动改变位置'
            return (
              <div key={id} className="k12-diagram__param" data-scene3d-param={param.point}>
                <label htmlFor={id}>{text}</label>
                <input
                  id={id}
                  type="range"
                  min={0}
                  max={1}
                  step={0.01}
                  value={value}
                  onChange={(e) => setParamT(index, Number(e.target.value))}
                  aria-label={text}
                />
                <span className="k12-diagram__param-value">{paramDisplay(param, value)}</span>
              </div>
            )
          })}
        </div>
      ) : null}
      {toolbar(large)}
      {spec.caption ? <figcaption className="k12-diagram__caption">{spec.caption}</figcaption> : null}
    </>
  )

  return (
    <figure
      className={`k12-diagram${stage ? ' k12-diagram--stage' : ''}`}
      data-diagram="scene3d"
      data-stage={stage ? 'true' : undefined}
      data-tone={sceneTone}
      data-point-count={spec.points.length}
      data-edge-dashed={spec.edges.filter(e => e.style === 'dashed').length}
    >
      {figureBody(false)}
      {expanded &&
        createPortal(
          /* 全屏浮层：点背景关闭，卡片 stopPropagation 防误关 */
          <div
            className="k12-diagram__overlay"
            /* 样式内联：浮层不依赖宿主页面引没引 kid.css（demo 页只引 tokens） */
            style={{
              position: 'fixed',
              inset: 0,
              zIndex: 9999,
              background: 'rgba(10, 14, 24, 0.72)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
            role="dialog"
            aria-modal="true"
            aria-label={spec.title || '立体图形放大查看'}
            onClick={() => setExpanded(false)}
          >
            <figure
              className="k12-diagram k12-diagram--modal"
              data-diagram="scene3d"
              style={{
                color: INK,
                background: PANEL,
                borderRadius: 14,
                padding: 16,
                maxWidth: 'min(92vw, 1020px)',
                maxHeight: '88vh',
                overflow: 'auto',
                boxShadow: '0 18px 60px rgba(6, 12, 30, 0.45)',
                margin: 0,
              }}
              onClick={e => e.stopPropagation()}
            >
              {figureBody(true)}

              {/* 图例（anatomy iso-legend 式）：读图的视觉编码一目了然 */}
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 16px', padding: '2px 22px 10px', fontSize: 11, color: MUTED }}>
                <span><span style={{ display: 'inline-block', width: 22, borderTop: '2.5px solid ' + EDGE_SOLID, verticalAlign: 'middle', marginRight: 6 }} />实线＝看得见的棱</span>
                <span><span style={{ display: 'inline-block', width: 22, borderTop: '2px dashed ' + MUTED, verticalAlign: 'middle', marginRight: 6 }} />虚线＝被遮挡的棱</span>
                <span><span style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: '#fff', border: '2px solid ' + EDGE_SOLID, verticalAlign: 'middle', marginRight: 6 }} />蓝圈＝顶点</span>
                {(spec.steps ?? []).some(st => Array.isArray(st.focus) && st.focus.length > 0) ? (
                  <span><span style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: '#fff', border: '2.5px solid ' + ACCENT, verticalAlign: 'middle', marginRight: 6 }} />描边＝当前步骤的焦点</span>
                ) : null}
                {spec.checks && spec.checks.length > 0 ? (
                  <span><span style={{ display: 'inline-block', width: 14, borderTop: '2.5px solid ' + ACCENT, verticalAlign: 'middle', marginRight: 6 }} />红/金＝目标线段</span>
                ) : null}
              </div>            </figure>
          </div>,
          document.body,
        )}
    </figure>
  )
}
