'use client'
import { useState } from 'react'
import { TriangleMotion, type Motion } from './TriangleMotion'
import {ChoiceCheck} from './Practice55'
import { StepControls } from './StepControls'
/**
 * GeometryDiagram —— 平面几何渲染器（2026-11-03，GeoGebra 的替代槽位）。
 *
 * 为什么不用 GeoGebra：见 types.ts 里 GeometrySpec 的注释（商用授权 + CDN
 * 运行时依赖 + 母公司破产重整，三条任一条都不适合"常驻桌面的商业产品"）。
 * 平面几何在 K12 里要的是**关系读得清**（垂直、相等、相切、共圆），
 * 不是拖动探索；坐标化的声明式 spec 已能覆盖，且能机器验证。
 *
 * 三条确定性纪律（与 scene3d 同源）：
 *  1. **坐标来自 spec，渲染器不改几何**——只做等比缩放与平移，不做任何
 *     布局美化。等比是硬要求：非等比会把 70° 画成 55°，孩子就直接看错了。
 *  2. **y 轴向上**（数学惯例）。屏幕翻转只在映射函数里做一次。
 *  3. **没有动画、没有自动居中抖动**——同一份 spec 任何机器上像素一致，
 *     可快照、可截图取证、reduced-motion 下完全静止。
 *
 * checks 不为空时在 `<figure>` 上打 `data-verify`：**图照画**（几何图坐标
 * 差一点仍是有效讲解），但消费侧（QA 页 / 机器守卫 / 语音讲解的"可不可信"
 * 判定）据此降级——不像 isDiagramSpec 那样整块丢弃。
 */

import { verifyGeometry } from './verify'
import type { GeometrySpec, GeoStroke } from './types'

const W = 560
const PAD = 26
const MIN_H = 220
const MAX_H = 440
const EPS = 1e-9

type Vec = [number, number]

const sub = (a: Vec, b: Vec): Vec => [a[0] - b[0], a[1] - b[1]]
const len = (a: Vec): number => Math.hypot(a[0], a[1])
const unit = (a: Vec): Vec => {
  const n = len(a)
  return n < EPS ? [1, 0] : [a[0] / n, a[1] / n]
}

/** 线型 → 描边属性（solid/dashed/aux 三档，语义上是"实体/隐藏/辅助"） */
function strokeProps(style: GeoStroke | undefined): { strokeDasharray?: string; className: string } {
  if (style === 'dashed') return { className: 'k12-diagram__geo-edge k12-diagram__geo-edge--hidden', strokeDasharray: '6 5' }
  if (style === 'aux') return { className: 'k12-diagram__geo-edge k12-diagram__geo-edge--aux', strokeDasharray: '3 4' }
  return { className: 'k12-diagram__geo-edge' }
}

/** 线段所在直线与视野矩形的交点（Liang–Barsky 裁剪），返回两端世界坐标 */
function clipLine(a: Vec, b: Vec, rect: [number, number, number, number], allowNegative: boolean, allowPositive: boolean): [Vec, Vec] | null {
  const d = sub(b, a)
  const p = [-d[0], d[0], -d[1], d[1]]
  const q = [a[0] - rect[0], rect[2] - a[0], a[1] - rect[1], rect[3] - a[1]]
  let t0 = allowNegative ? -Infinity : 0
  let t1 = allowPositive ? Infinity : 1
  for (let i = 0; i < 4; i += 1) {
    if (Math.abs(p[i]) < EPS) {
      if (q[i] < 0) return null
      continue
    }
    const r = q[i] / p[i]
    if (p[i] < 0) t0 = Math.max(t0, r)
    else t1 = Math.min(t1, r)
  }
  if (!Number.isFinite(t0)) t0 = -1000
  if (!Number.isFinite(t1)) t1 = 1000
  if (t0 > t1) return null
  // 视野外也不画无限长：夹到一个合理倍数，避免超大坐标撑爆坐标值
  const lo = Math.max(t0, -1000)
  const hi = Math.min(t1, 1000)
  return [
    [a[0] + d[0] * lo, a[1] + d[1] * lo],
    [a[0] + d[0] * hi, a[1] + d[1] * hi],
  ]
}

export function GeometryDiagram({ spec }: { spec: GeometrySpec }) {
  return <GeometryView key={JSON.stringify(spec)} spec={spec} />
}

function GeometryView({ spec }: {spec: GeometrySpec}) {
  const [position,setPosition] = useState<number | null>(null)
  const [motion,setMotion] = useState<Motion>("translate")
  const [edgeIndex,setEdgeIndex] = useState(0)
  const [moved,setMoved]=useState<Record<string,Vec>>({})
  const [degrees,setDegrees]=useState(90)
  const [factor,setFactor]=useState(2)
  const [custom,setCustom]=useState(false)
  const [xy,setXY]=useState(["0","0"])
  const [percent,setPercent] = useState(0)
  const [pair,setPair] = useState<number[]>([])
  const [target,setTarget] = useState("")
  const pts = new Map<string, Vec>()
  for (const p of spec.points) {
    if (Array.isArray(p.at) && p.at.length === 2 && Number.isFinite(p.at[0]) && Number.isFinite(p.at[1])) {
      pts.set(p.id, [p.at[0], p.at[1]])
    }
  }
  if (pts.size === 0) return null

  const radiusOf = (c: { center: string; r?: number; through?: string }): number | null => {
    const o = pts.get(c.center)
    if (!o) return null
    if (typeof c.r === 'number' && c.r > 0) return c.r
    if (c.through) {
      const t = pts.get(c.through)
      if (t) return len(sub(t, o))
    }
    return null
  }

  // 视野：显式 view 优先，缺边用内容包围盒补
  const xs = [...pts.values()].map(p => p[0])
  const ys = [...pts.values()].map(p => p[1])
  for (const c of spec.circles ?? []) {
    const o = pts.get(c.center)
    const r = radiusOf(c)
    if (!o || r === null) continue
    xs.push(o[0] - r, o[0] + r)
    ys.push(o[1] - r, o[1] + r)
  }
  const bMinX = Math.min(...xs)
  const bMaxX = Math.max(...xs)
  const bMinY = Math.min(...ys)
  const bMaxY = Math.max(...ys)
  const padW = Math.max((bMaxX - bMinX) * 0.08, 0.5)
  const padH = Math.max((bMaxY - bMinY) * 0.08, 0.5)
  const minX = spec.view?.xMin ?? bMinX - padW
  const maxX = spec.view?.xMax ?? bMaxX + padW
  const minY = spec.view?.yMin ?? bMinY - padH
  const maxY = spec.view?.yMax ?? bMaxY + padH
  const spanX = Math.max(maxX - minX, EPS)
  const spanY = Math.max(maxY - minY, EPS)

  const innerW = W - PAD * 2
  const H = Math.round(Math.min(MAX_H, Math.max(MIN_H, (innerW * spanY) / spanX + PAD * 2)))
  const innerH = H - PAD * 2
  const s = Math.min(innerW / spanX, innerH / spanY)
  const offX = PAD + (innerW - spanX * s) / 2
  const offY = PAD + (innerH - spanY * s) / 2
  const px = (x: number) => offX + (x - minX) * s
  const py = (y: number) => H - (offY + (y - minY) * s)

  const P = (id: string) => {
    const w = pts.get(id)
    return w ? { x: px(w[0]), y: py(w[1]) } : null
  }
  const rect: [number, number, number, number] = [minX, minY, maxX, maxY]

  // 标签默认朝"远离图形重心"的方向，减少压线
  const gx = xs.reduce((a, b) => a + b, 0) / xs.length
  const gy = ys.reduce((a, b) => a + b, 0) / ys.length

  const aux = (spec.segments ?? []).filter(edge => edge.style === "aux" && pts.has(edge.from) && pts.has(edge.to))
  const active = position ? aux[position-1] : undefined
  const hidden = (a:string,b:string) => position !== null && aux.slice(position).some(edge =>
    (edge.from === a && edge.to === b) || (edge.from === b && edge.to === a))
  const point = P(target)
  const zoom = point ? 2 : 1
  const left = point ? Math.max(0,Math.min(W/2,point.x-W/4)) : 0
  const top = point ? Math.max(0,Math.min(H/2,point.y-H/4)) : 0
  const visible = spec.points.filter(p => !p.hidden && pts.has(p.id))
  const edges = (spec.segments ?? []).map((edge,i)=>({...edge,i})).filter(e =>
    e.from !== e.to && pts.has(e.from) && pts.has(e.to) && !(e.style === "aux" && hidden(e.from,e.to)))
  const colors = ["#0369a1","#b45309"]
  const names = pair.map(i=>edges.find(e=>e.i===i)).map(e=>e ? e.from+e.to : "")
  const refEdge=edges[edgeIndex] ?? edges[0]
  const third=visible.find(v=>v.id!==refEdge?.from && v.id!==refEdge?.to)
  const triangle=visible.length===3 && refEdge && third && [refEdge.from,refEdge.to].every(id=>
    visible.some(v=>v.id===id) && edges.some(e=>(e.from===id && e.to===third.id)||(e.to===id && e.from===third.id)))
    ? [refEdge.from,refEdge.to,third.id].map(id=>({id,x:pts.get(id)![0],y:pts.get(id)![1]})) : []
  const experiment=triangle.map(v=>({...v,x:moved[v.id]?.[0]??v.x,y:moved[v.id]?.[1]??v.y}))
  const area=experiment.length===3 ? Math.abs((experiment[1].x-experiment[0].x)*(experiment[2].y-experiment[0].y)-(experiment[2].x-experiment[0].x)*(experiment[1].y-experiment[0].y))/2 : 0
  const report = (spec.checks?.length ?? 0) > 0 ? verifyGeometry(spec) : null

  return (
    <>
    <StepControls interrupted={!!target||pair.length>0} action="逐笔作辅助线" count={aux.length} position={position}
      onChange={next=>{setPosition(next);setTarget("");setPair([])}}
      hint={active ? `辅助线 ${position} / ${aux.length} · 连接 ${active.from} 与 ${active.to}，观察新增的关系。` : "先看原图，试着找出需要连接的两个点。"}>
      {visible.length > 0 && <label className="flex items-center gap-2">局部放大
        <select className="max-w-40 rounded-lg border bg-white px-2 py-1.5" value={target} onChange={e=>setTarget(e.target.value)}>
          <option value="">全图</option>
          {visible.map(p=><option key={p.id} value={p.id}>{p.label || p.id} · 2×</option>)}
        </select>
      </label>}
      {point && <button type="button" onClick={()=>setTarget("")}>恢复全图</button>}
    </StepControls>
    {position!==null && aux[position] && <ChoiceCheck key={position}
      prompt={"按本图的辅助线顺序，从 "+aux[position].from+" 出发，下一笔连到哪里？"}
      choices={visible.map(p=>p.id).filter(id=>id!==aux[position].from)}
      answer={aux[position].to} hint="先想要构造哪个三角形，或哪两个点需要建立联系。"
      reason={"下一笔连接 "+aux[position].from+" 和 "+aux[position].to+"。"}
      advance={()=>{setTarget("");setPosition(position+1)}}/>}
    {edges.length >= 2 && <details className="my-2 rounded-xl border px-3 py-2 text-sm" onToggle={e=>{if(!e.currentTarget.open)setPair([])}}>
      <summary className="cursor-pointer font-medium">对照两条边</summary>
      <div className="my-2 flex flex-wrap gap-2">
        {edges.map(({from,to,i})=>{
          const slot = pair.indexOf(i)
          return <button key={i} type="button" aria-pressed={slot>=0}
            className="rounded-lg border px-3 py-1.5" style={slot>=0 ? {background:colors[slot],color:"white"} : undefined}
            onClick={()=>setPair(old=>old.includes(i) ? old.filter(v=>v!==i) : [...old.slice(-1),i])}>
            {slot>=0 ? (slot+1)+" · " : ""}{from}{to}
          </button>
        })}
        {pair.length>0 && <button type="button" onClick={()=>setPair([])}>清除对照</button>}
      </div>
      <p aria-live="polite">{pair.length===2 ? `对照 ${names[0]} 与 ${names[1]}。根据题设，哪些顶点对应？仅凭图形外观不能判断边长相等。` : "依次选两条边，观察它们的位置和端点。"}</p>
    </details>}
    {triangle.length===3 && Math.abs((triangle[1].x-triangle[0].x)*(triangle[2].y-triangle[0].y)-(triangle[2].x-triangle[0].x)*(triangle[1].y-triangle[0].y))>EPS &&
      <details className="my-2 rounded-xl border p-3 text-sm">
        <summary className="cursor-pointer font-medium">三角形变换实验</summary>
        <details className="mt-2">
          <summary className="cursor-pointer">拖动顶点 · 仅修改实验副本</summary>
          <svg viewBox={`0 0 ${W} ${H}`} className="mx-auto max-h-48 w-full rounded-lg bg-slate-50">
            <polygon points={experiment.map(v=>px(v.x)+","+py(v.y)).join(" ")} stroke="#175d99" fill="#175d9914" strokeWidth="3"/>
            {experiment.map(v=><g key={v.id}>
              <circle cx={px(v.x)} cy={py(v.y)} r="11" fill="#0369a1" style={{touchAction:"none",cursor:"grab"}}
                onPointerDown={e=>e.currentTarget.setPointerCapture(e.pointerId)}
                onPointerMove={e=>{
                  if(!e.currentTarget.hasPointerCapture(e.pointerId))return
                  const matrix=e.currentTarget.ownerSVGElement?.getScreenCTM()
                  if(!matrix)return
                  const q=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse())
                  const x=minX+(Math.max(PAD,Math.min(W-PAD,q.x))-px(minX))/(px(maxX)-px(minX))*spanX
                  const y=minY+(Math.max(PAD,Math.min(H-PAD,q.y))-py(minY))/(py(maxY)-py(minY))*spanY
                  setMoved(prev=>({...prev,[v.id]:[x,y] as Vec}))
                }}/>
              <text x={px(v.x)+12} y={py(v.y)-6} fontSize="20" fill="#175d99">{v.id}</text>
            </g>)}
          </svg>
          <p>原面积 {Number(area.toPrecision(5))} · {experiment.map((v,i)=>{const w=experiment[(i+1)%3];return v.id+w.id+" = "+Number(Math.hypot(v.x-w.x,v.y-w.y).toPrecision(4))}).join(" · ")}</p>
          <button type="button" onClick={()=>setMoved({})}>恢复原题坐标</button>
        </details>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {(["translate","rotate","reflect","scale"] as const).map((item,i)=><button type="button" key={item} aria-pressed={motion===item}
            className="rounded-md border px-3 py-1 aria-pressed:bg-sky-800 aria-pressed:text-white"
            onClick={()=>{setMotion(item);setPercent(0);setCustom(false)}}>{["平移","旋转","轴对称","相似缩放"][i]}</button>)}
          <select aria-label="参照边" value={edgeIndex} onChange={e=>{setEdgeIndex(Number(e.target.value));setPercent(0)}}>
            {edges.map((e,i)=><option key={i} value={i}>{e.from} → {e.to}</option>)}
          </select>
        </div>
        <div className="my-2 flex flex-wrap items-center gap-3">
          {motion==="rotate" && <label>旋转角度 <input aria-label="旋转角度" type="range" min="-360" max="360" value={degrees} onChange={e=>{setDegrees(+e.target.value);setPercent(100)}}/> {degrees}°</label>}
          {motion==="scale" && <label>相似比 <input aria-label="相似比" type="range" min="0.1" max="5" step="0.1" value={factor} onChange={e=>{setFactor(+e.target.value);setPercent(100)}}/> {factor} : 1</label>}
          {motion!=="reflect" && <label><input type="checkbox" checked={custom} onChange={e=>setCustom(e.target.checked)}/> {motion==="translate"?"自定向量":"自定中心 O"}</label>}
          {custom && motion!=="reflect" && ["x","y"].map((axis,i)=><label key={axis}>{axis} <input className="w-24 rounded border p-1" type="number" step="any" value={xy[i]} onChange={e=>{setXY(xy.map((v,j)=>j===i?e.target.value:v));setPercent(100)}}/></label>)}
        </div>
        {area<=EPS ? <p role="alert">三个点已共线或重合，请拖开顶点。</p> : custom && motion!=="reflect" && xy.some(v=>!v.trim() || !Number.isFinite(Number(v)) || Math.abs(Number(v))>10000)
          ? <p role="alert">请输入绝对值不超过 10000 的两个坐标。</p>
          : <TriangleMotion vertices={experiment} mode={motion} progress={percent/100} options={{degrees,factor,...(custom && motion!=="reflect" ? motion==="translate" ? {vector:xy.map(Number)} : {center:xy.map(Number)} : {})}}/>}
        <div className="flex items-center gap-2">
          <button type="button" onClick={()=>setPercent(0)}>回到起点</button>
          <input className="min-w-0 flex-1" type="range" aria-label="变换进度" min={0} max={100} value={percent} onChange={e=>setPercent(Number(e.target.value))}/>
          <span>{percent}%</span>
          <button type="button" onClick={()=>setPercent(100)}>看终点</button>
        </div>
        <p className="mt-2">{motion==="scale" ? "对应边变为原来的 k 倍，面积变为 k² 倍。试试 k = 0.5。" : motion==="reflect" ? "中间画面是翻折投影。到终点时，观察对应点连线与对称轴的关系。" : motion==="rotate" ? "绕选定中心旋转，观察顶点到旋转中心的距离。" : "比较三个顶点的位移，方向和距离有什么共同点？"}</p>
      </details>}
    <figure
      className="k12-diagram"
      data-diagram="geometry"
      data-points={spec.points.length}
      data-checks={spec.checks?.length ?? 0}
      data-verify={report ? (report.ok ? 'pass' : 'fail') : 'none'}
      data-geometry-w={W}
      data-geometry-h={H}
      role="img"
      aria-label={spec.title || '几何图'}
    >
      {spec.title ? <figcaption className="k12-diagram__title">{spec.title}</figcaption> : null}
      <svg viewBox={`${left} ${top} ${W/zoom} ${H/zoom}`} className="k12-diagram__svg" aria-hidden="true">
        {(spec.circles ?? []).map((c, i) => {
          const o = P(c.center)
          const r = radiusOf(c)
          if (!o || r === null) return null
          const sp = strokeProps(c.style)
          return (
            <circle
              key={`c-${i}`}
              data-circle={c.center}
              className={`k12-diagram__geo-circle ${sp.className}`}
              cx={o.x}
              cy={o.y}
              r={r * s}
              strokeDasharray={sp.strokeDasharray}
            />
          )
        })}

        {(spec.lines ?? []).map((l, i) => {
          const a = pts.get(l.through[0])
          const b = pts.get(l.through[1])
          if (!a || !b) return null
          const seg = clipLine(a, b, rect, true, true)
          if (!seg) return null
          const sp = strokeProps(l.style)
          return (
            <line
              key={`l-${i}`}
              data-line={l.through.join('-')}
              className={sp.className}
              x1={px(seg[0][0])}
              y1={py(seg[0][1])}
              x2={px(seg[1][0])}
              y2={py(seg[1][1])}
              strokeDasharray={sp.strokeDasharray}
            />
          )
        })}

        {(spec.rays ?? []).map((r, i) => {
          const a = pts.get(r.from)
          const b = pts.get(r.through)
          if (!a || !b) return null
          const seg = clipLine(a, b, rect, false, true)
          if (!seg) return null
          const sp = strokeProps(r.style)
          return (
            <line
              key={`r-${i}`}
              data-ray={r.from}
              className={sp.className}
              x1={px(seg[0][0])}
              y1={py(seg[0][1])}
              x2={px(seg[1][0])}
              y2={py(seg[1][1])}
              strokeDasharray={sp.strokeDasharray}
            />
          )
        })}

        {(spec.segments ?? []).map((sg, i) => {
          if (sg.style === "aux" && hidden(sg.from,sg.to)) return null
          const a = P(sg.from)
          const b = P(sg.to)
          if (!a || !b) return null
          const sp = strokeProps(sg.style)
          return (
            <g key={`s-${i}`} data-seg={`${sg.from}-${sg.to}`} data-seg-style={sg.style ?? 'solid'}>
              {active === sg ? <line key="drawing" x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#0f8979" strokeWidth={2.5} strokeDasharray="5 4">
                <animate attributeName="x2" from={a.x} to={b.x} dur="0.48s" fill="freeze" />
                <animate attributeName="y2" from={a.y} to={b.y} dur="0.48s" fill="freeze" />
              </line> : <line className={sp.className} x1={a.x} y1={a.y} x2={b.x} y2={b.y} strokeDasharray={sp.strokeDasharray} />}
              {pair.includes(i) && <line data-pair={pair.indexOf(i)+1} x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                stroke={colors[pair.indexOf(i)]} strokeWidth={4} strokeLinecap="round"
                strokeDasharray={sg.style==="aux" || sg.style==="dashed" ? "6 4" : undefined}/>}
              {sg.label ? (
                <text
                  className="k12-diagram__geo-edgelabel"
                  x={(a.x + b.x) / 2}
                  y={(a.y + b.y) / 2 - 6}
                  textAnchor="middle"
                >
                  {sg.label}
                </text>
              ) : null}
            </g>
          )
        })}

        {(spec.arcs ?? []).map((arc, i) => {
          const o = P(arc.center)
          const a = P(arc.from)
          const b = P(arc.to)
          if (!o || !a || !b) return null
          const r = Math.hypot(a.x - o.x, a.y - o.y)
          const t1 = Math.atan2(a.y - o.y, a.x - o.x)
          const t2 = Math.atan2(b.y - o.y, b.x - o.x)
          // 归一到劣弧：角度差控制在 (-π, π]
          let d = t2 - t1
          while (d > Math.PI) d -= Math.PI * 2
          while (d <= -Math.PI) d += Math.PI * 2
          const sweep = d > 0 ? 1 : 0
          const sp = strokeProps(arc.style)
          return (
            <path
              key={`a-${i}`}
              data-arc={`${arc.from}${arc.to}`}
              className={sp.className}
              d={`M ${a.x.toFixed(2)} ${a.y.toFixed(2)} A ${r.toFixed(2)} ${r.toFixed(2)} 0 0 ${sweep} ${b.x.toFixed(2)} ${b.y.toFixed(2)}`}
              fill="none"
              strokeDasharray={sp.strokeDasharray}
            />
          )
        })}

        {(spec.angles ?? []).map((ang, i) => {
          if (hidden(ang.vertex,ang.from) || hidden(ang.vertex,ang.to)) return null
          const v = P(ang.vertex)
          const f = P(ang.from)
          const t = P(ang.to)
          if (!v || !f || !t) return null
          const u = unit([f.x - v.x, f.y - v.y])
          const w = unit([t.x - v.x, t.y - v.y])
          const count = Math.min(3, Math.max(1, ang.count ?? 1))
          if (ang.right) {
            const R = 16
            const p1 = { x: v.x + u[0] * R, y: v.y + u[1] * R }
            const p3 = { x: v.x + w[0] * R, y: v.y + w[1] * R }
            const p2 = { x: p1.x + w[0] * R, y: p1.y + w[1] * R }
            return (
              <g key={`ang-${i}`} data-angle-right="true" data-angle-at={ang.vertex}>
                <path
                  className="k12-diagram__geo-angle"
                  d={`M ${p1.x.toFixed(2)} ${p1.y.toFixed(2)} L ${p2.x.toFixed(2)} ${p2.y.toFixed(2)} L ${p3.x.toFixed(2)} ${p3.y.toFixed(2)}`}
                  fill="none"
                />
                {ang.label ? (
                  <text
                    className="k12-diagram__geo-anglelabel"
                    x={v.x + (u[0] + w[0]) * 26}
                    y={v.y + (u[1] + w[1]) * 26}
                    textAnchor="middle"
                  >
                    {ang.label}
                  </text>
                ) : null}
              </g>
            )
          }
          const bis = unit([u[0] + w[0], u[1] + w[1]])
          let d = Math.atan2(w[1], w[0]) - Math.atan2(u[1], u[0])
          while (d > Math.PI) d -= Math.PI * 2
          while (d <= -Math.PI) d += Math.PI * 2
          const sweep = d > 0 ? 1 : 0
          const label = ang.label ?? (typeof ang.deg === 'number' ? `${ang.deg}°` : '')
          return (
            <g key={`ang-${i}`} data-angle-at={ang.vertex} data-angle-deg={ang.deg ?? ''} data-angle-count={count}>
              {Array.from({ length: count }, (_, k) => {
                const R = 16 + k * 5
                return (
                  <path
                    key={k}
                    className="k12-diagram__geo-angle"
                    data-angle-arc={k}
                    d={`M ${(v.x + u[0] * R).toFixed(2)} ${(v.y + u[1] * R).toFixed(2)} A ${R} ${R} 0 0 ${sweep} ${(v.x + w[0] * R).toFixed(2)} ${(v.y + w[1] * R).toFixed(2)}`}
                    fill="none"
                  />
                )
              })}
              {label ? (
                <text
                  className="k12-diagram__geo-anglelabel"
                  x={v.x + bis[0] * (16 + count * 5 + 12)}
                  y={v.y + bis[1] * (16 + count * 5 + 12)}
                  textAnchor="middle"
                >
                  {label}
                </text>
              ) : null}
            </g>
          )
        })}

        {(spec.ticks ?? []).map((tk, i) => {
          if (hidden(tk.from,tk.to)) return null
          const a = P(tk.from)
          const b = P(tk.to)
          if (!a || !b) return null
          const e = unit([b.x - a.x, b.y - a.y])
          const n: Vec = [-e[1], e[0]]
          const count = Math.min(3, Math.max(1, tk.count ?? 1))
          const mx = (a.x + b.x) / 2
          const my = (a.y + b.y) / 2
          return (
            <g key={`tk-${i}`} data-tick={`${tk.from}-${tk.to}`} data-tick-count={count}>
              {Array.from({ length: count }, (_, k) => {
                const off = (k - (count - 1) / 2) * 4
                const cx = mx + e[0] * off
                const cy = my + e[1] * off
                return (
                  <line
                    key={k}
                    className="k12-diagram__geo-tick"
                    x1={cx - n[0] * 5}
                    y1={cy - n[1] * 5}
                    x2={cx + n[0] * 5}
                    y2={cy + n[1] * 5}
                  />
                )
              })}
            </g>
          )
        })}

        {spec.points.map(p => {
          if (p.hidden) return null
          const q = P(p.id)
          if (!q) return null
          const dx = p.labelDx ?? (pts.get(p.id)![0] >= gx ? 8 : -8)
          const dy = p.labelDy ?? (pts.get(p.id)![1] >= gy ? -9 : 16)
          return (
            <g key={`p-${p.id}`} data-point-id={p.id} data-point-x={px(pts.get(p.id)![0]).toFixed(2)} data-point-y={py(pts.get(p.id)![1]).toFixed(2)}>
              <circle className="k12-diagram__geo-point" cx={q.x} cy={q.y} r={3.2} />
              <text
                className="k12-diagram__geo-pointlabel"
                x={q.x + dx}
                y={q.y + dy}
                textAnchor={dx > 0 ? 'start' : 'end'}
              >
                {p.label ?? p.id}
              </text>
            </g>
          )
        })}
      </svg>
      {spec.caption && (position === null || position === aux.length) ? <figcaption className="k12-diagram__caption">{spec.caption}</figcaption> : null}
      {report && !report.ok ? (
        <figcaption className="k12-diagram__verify" data-verify="fail">
          图与题意不符（{report.failed} 处待核）
        </figcaption>
      ) : null}
    </figure>
    </>
  )
}
