/**
 * Scene3D 约束验证（图可信闸门）——3D 版的"算术沙箱复核"。
 *
 * 铁律：**spec 里的坐标是否真的满足题意，可以程序化验证**。
 * LLM 出的 scene3d spec 带 checks（length/ratio/angle/dot），verify() 逐条
 * 算数值：全部通过 → 图可信；任何一条不过 → 图不可信（打回/标注降级），
 * 绝不"看起来对就行"。验证结果可被 QA 页与机器守卫消费。
 */

import { projectPoint, type SceneView } from './scene3d-projection'
import { add, angleBetween as angle2D, EPS, forceVector, inclineOf, len, type Vec } from './force-geom'
import type {
  ForceArrowSpec,
  ForceCheck,
  ForceSpec,
  GeoCheck,
  GeometrySpec,
  Scene3DCheck,
  Scene3DSpec,
} from './types'

export interface CheckResult {
  check: Scene3DCheck
  ok: boolean
  /** 实际值（人读）：长度/夹角/比值/点积 */
  actual: number
  detail: string
}

export interface VerifyReport {
  ok: boolean
  passed: number
  failed: number
  results: CheckResult[]
}

function pt(spec: Scene3DSpec, id: string): [number, number, number] | null {
  // LLM 输出 id 或 name 二选一（真机 2026-11-02）：两者都认
  const p = spec.points.find(q => q.id === id || q.name === id)
  return p ? p.at : null
}

function sub(a: [number, number, number], b: [number, number, number]): [number, number, number] {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

function norm(v: [number, number, number]): number {
  return Math.hypot(v[0], v[1], v[2])
}

function dot(a: [number, number, number], b: [number, number, number]): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

function cross(a: [number, number, number], b: [number, number, number]): [number, number, number] {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ]
}

/** 两向量夹角（度） */
function angleBetween(a: [number, number, number], b: [number, number, number]): number {
  const na = norm(a)
  const nb = norm(b)
  if (na === 0 || nb === 0) return NaN
  const c = dot(a, b) / (na * nb)
  return (Math.acos(Math.max(-1, Math.min(1, c))) * 180) / Math.PI
}

/** 几何实用容差：LLM 坐标通常舍入到 3 位小数（如 √4.5→2.121），
 *  沙箱级 1e-6 会把正确的图判成错的（真机 2026-11-02：0/6 全错的假阴性）。
 *  长度/比值/点积取 max(0.05, 2%)——远低于视觉可辨阈值，高于舍入噪声；
 *  角度单独 1°。容差收紧到沙箱级的前提是坐标改由约束求解器算出，不是 LLM 报数。 */
const relTol = (expected: number, tol?: number) => tol ?? Math.max(0.05, Math.abs(expected) * 0.02)
const ANGLE_TOL = 1.0

/**
 * 观察角可用性（步骤即镜头的质量判据）：把全部点投影到某视角下，
 * 二维散布（归一化）低于阈值 = 棱全部侧对镜头/所有点挤成一团——
 * 该角度"看不清"，飞过去等于白飞。散布 = 投影包围盒长边，除以世界包围盒
 * 对角线归一（与尺度无关）；阈值 0.25 的反证：正侧对视角散布趋近 0。
 */
export function isViewUsable(spec: Scene3DSpec, view: SceneView): boolean {
  if (spec.points.length < 2) return true
  const prs = spec.points.map(p => projectPoint(p.at, view))
  const xs = prs.map(p => p.x)
  const ys = prs.map(p => p.y)
  const spread = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys))
  // 世界尺度参照：所有点两两距离的最大值（直径）
  let diameter = 0
  const pts = spec.points.map(p => p.at)
  for (let i = 0; i < pts.length; i++)
    for (let j = i + 1; j < pts.length; j++)
      diameter = Math.max(diameter, Math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1], pts[i][2] - pts[j][2]))
  if (diameter === 0) return true // 所有点重合是 spec 的问题，不是视角的问题
  return spread / diameter >= 0.25
}

/** 按步骤序号给出可用观察角：spec.steps[i].view 可用就用之，退化角回退默认视角偏转 */
export function usableStepView(spec: Scene3DSpec, index: number): SceneView {
  const st = spec.steps?.[index]
  const fallback: SceneView = { yaw: -32 + index * 90, pitch: 18 + index * 12, zoom: 1.15 }
  if (!st?.view) return fallback
  const view: SceneView = {
    yaw: st.view.yaw ?? -32,
    pitch: st.view.pitch ?? 18,
    zoom: st.view.zoom ?? 1.15,
  }
  return isViewUsable(spec, view) ? view : fallback
}

export function verifyScene3D(spec: Scene3DSpec): VerifyReport {
  const results: CheckResult[] = (spec.checks ?? []).map(check => {
    const fail = (actual: number, detail: string): CheckResult => ({ check, ok: false, actual, detail })
    try {
      if (check.kind === 'length') {
        const a = pt(spec, check.edge[0])
        const b = pt(spec, check.edge[1])
        if (!a || !b) return fail(NaN, `点缺失: ${!a ? check.edge[0] : check.edge[1]}`)
        const actual = norm(sub(a, b))
        const tol = relTol(check.equals, check.tol)
        return {
          check,
          ok: Math.abs(actual - check.equals) <= tol,
          actual,
          detail: `|${check.edge[0]}${check.edge[1]}| = ${actual.toFixed(4)}（期望 ${check.equals}）`,
        }
      }
      if (check.kind === 'ratio') {
        const p1 = pt(spec, check.path[0])
        const p2 = pt(spec, check.path[1])
        const q1 = pt(spec, check.of[0])
        const q2 = pt(spec, check.of[1])
        if (!p1 || !p2 || !q1 || !q2) return fail(NaN, '点缺失')
        const num = norm(sub(p2, p1))
        const den = norm(sub(q2, q1))
        if (den === 0) return fail(NaN, '分母线段长度为 0')
        const actual = num / den
        const tol = relTol(check.ratio, check.tol)
        return {
          check,
          ok: Math.abs(actual - check.ratio) <= tol,
          actual,
          detail: `|${check.path[0]}${check.path[1]}| / |${check.of[0]}${check.of[1]}| = ${actual.toFixed(4)}（期望 ${check.ratio}）`,
        }
      }
      if (check.kind === 'angle') {
        const v = pt(spec, check.vertex)
        const a = pt(spec, check.from)
        const b = pt(spec, check.to)
        if (!v || !a || !b) return fail(NaN, '点缺失')
        const actual = angleBetween(sub(a, v), sub(b, v))
        const tol = check.tol ?? ANGLE_TOL
        return {
          check,
          ok: Math.abs(actual - check.deg) <= tol,
          actual,
          detail: `∠${check.from}${check.vertex}${check.to} = ${actual.toFixed(3)}°（期望 ${check.deg}°）`,
        }
      }
      if (check.kind === 'dot') {
        const a1 = pt(spec, check.a[0])
        const a2 = pt(spec, check.a[1])
        const b1 = pt(spec, check.b[0])
        const b2 = pt(spec, check.b[1])
        if (!a1 || !a2 || !b1 || !b2) return fail(NaN, '点缺失')
        const actual = dot(sub(a2, a1), sub(b2, b1))
        const tol = relTol(check.equals, check.tol)
        return {
          check,
          ok: Math.abs(actual - check.equals) <= tol,
          actual,
          detail: `(${check.a[0]}→${check.a[1]})·(${check.b[0]}→${check.b[1]}) = ${actual.toFixed(4)}（期望 ${check.equals}）`,
        }
      }
      if (check.kind === 'parallel' || check.kind === 'perpendicular') {
        const a1 = pt(spec, check.a[0])
        const a2 = pt(spec, check.a[1])
        const b1 = pt(spec, check.b[0])
        const b2 = pt(spec, check.b[1])
        if (!a1 || !a2 || !b1 || !b2) return fail(NaN, '点缺失')
        const va = sub(a2, a1)
        const vb = sub(b2, b1)
        if (norm(va) === 0 || norm(vb) === 0) return fail(NaN, '线段长度为 0')
        const actual = angleBetween(va, vb)
        const tol = check.tol ?? ANGLE_TOL
        const within = check.kind === 'parallel'
          ? Math.min(actual, Math.abs(180 - actual)) <= tol
          : Math.abs(actual - 90) <= tol
        return {
          check,
          ok: within,
          actual,
          detail: `${check.a[0]}${check.a[1]} 与 ${check.b[0]}${check.b[1]} 夹角 ${actual.toFixed(3)}°（期望${check.kind === 'parallel' ? '平行' : '垂直'}）`,
        }
      }
      if (check.kind === 'coplanar') {
        const names = check.points
        const a = pt(spec, names[0])
        const b = pt(spec, names[1])
        const c = pt(spec, names[2])
        const d = pt(spec, names[3])
        if (!a || !b || !c || !d) return fail(NaN, '点缺失')
        const u = sub(b, a)
        const v = sub(c, a)
        const w = sub(d, a)
        const normal = cross(u, v)
        const normalLen = norm(normal)
        if (normalLen === 0) return fail(NaN, '前三点共线，无法确定平面')
        const distance = Math.abs(dot(w, normal)) / normalLen
        const span = Math.max(norm(u), norm(v), norm(w), 1)
        const tol = check.tol ?? 0.02
        return {
          check,
          ok: distance <= tol * span,
          actual: distance,
          detail: `${names[3]} 到平面 ${names[0]}${names[1]}${names[2]} 距离 = ${distance.toFixed(4)}（期望共面）`,
        }
      }
      if (check.kind === 'midpoint' || check.kind === 'on_segment') {
        const m = pt(spec, check.point)
        const a = pt(spec, check.edge[0])
        const b = pt(spec, check.edge[1])
        if (!m || !a || !b) return fail(NaN, '点缺失')
        const ab = sub(b, a)
        const abLen = norm(ab)
        if (abLen === 0) return fail(NaN, '线段长度为 0')
        const ratio = check.kind === 'midpoint' ? 0.5 : check.ratio
        if (!(ratio >= 0 && ratio <= 1)) return fail(NaN, 'ratio 必须在 0 到 1 之间')
        const expected: [number, number, number] = [
          a[0] + ab[0] * ratio,
          a[1] + ab[1] * ratio,
          a[2] + ab[2] * ratio,
        ]
        const distance = norm(sub(m, expected))
        const tol = check.tol ?? Math.max(0.05, abLen * 0.02)
        return {
          check,
          ok: distance <= tol,
          actual: distance,
          detail: `${check.point} 到 ${check.edge[0]}${check.edge[1]} 上比例 ${ratio} 的点距离 ${distance.toFixed(4)}（期望 ${check.kind === 'midpoint' ? '中点' : '在线段上'}）`,
        }
      }
      return fail(NaN, `不支持的检查类型: ${String((check as {kind?: string}).kind)}`)
    } catch (exc) {
      return fail(NaN, `验证异常: ${String(exc).slice(0, 80)}`)
    }
  })
  const passed = results.filter(r => r.ok).length
  return { ok: passed === results.length, passed, failed: results.length - passed, results }
}

/* ────────────────────────── 平面几何（2026-11-03） ────────────────────────── */

export interface GeoCheckResult {
  check: GeoCheck
  ok: boolean
  /** 实际值（人读）：长度/比值/度数/点积 */
  actual: number
  detail: string
}

export interface GeoVerifyReport {
  ok: boolean
  passed: number
  failed: number
  results: GeoCheckResult[]
}

type V2 = [number, number]
const sub2 = (a: V2, b: V2): V2 => [a[0] - b[0], a[1] - b[1]]
const len2 = (a: V2): number => Math.hypot(a[0], a[1])
const dot2 = (a: V2, b: V2): number => a[0] * b[0] + a[1] * b[1]
const cross2 = (a: V2, b: V2): number => a[0] * b[1] - a[1] * b[0]

function angle2(a: V2, b: V2): number {
  const na = len2(a)
  const nb = len2(b)
  if (na === 0 || nb === 0) return NaN
  const c = dot2(a, b) / (na * nb)
  return (Math.acos(Math.max(-1, Math.min(1, c))) * 180) / Math.PI
}

/**
 * 平面几何的"图可信闸门"——与 verifyScene3D 同一条铁律：
 * **spec 里的坐标是否真的满足题意，可以程序化验证**。
 *
 * 与 3D 版的差别只在一处：2D 里"垂直/平行/共线/点在圆上"是最常见的
 * 题给条件，2D 的 dot/叉积表达更直接，所以 checks 种类从 4 种扩到 7 种。
 * 容差沿用实测口径（2% 或 0.05，角度 1°）——见上文 relTol 的注释。
 */
export function verifyGeometry(spec: GeometrySpec): GeoVerifyReport {
  const lookup = new Map<string, V2>()
  for (const p of spec.points ?? []) {
    if (Array.isArray(p.at) && p.at.length === 2 && Number.isFinite(p.at[0]) && Number.isFinite(p.at[1])) {
      lookup.set(p.id, [p.at[0], p.at[1]])
    }
  }
  const at = (id: string): V2 | null => lookup.get(id) ?? null

  const results: GeoCheckResult[] = (spec.checks ?? []).map(check => {
    const fail = (actual: number, detail: string): GeoCheckResult => ({ check, ok: false, actual, detail })
    try {
      if (check.kind === 'length') {
        const a = at(check.edge[0])
        const b = at(check.edge[1])
        if (!a || !b) return fail(NaN, `点缺失: ${!a ? check.edge[0] : check.edge[1]}`)
        const actual = len2(sub2(a, b))
        const tol = relTol(check.equals, check.tol)
        return {
          check,
          ok: Math.abs(actual - check.equals) <= tol,
          actual,
          detail: `|${check.edge[0]}${check.edge[1]}| = ${actual.toFixed(4)}（期望 ${check.equals}）`,
        }
      }
      if (check.kind === 'ratio') {
        const p1 = at(check.path[0])
        const p2 = at(check.path[1])
        const q1 = at(check.of[0])
        const q2 = at(check.of[1])
        if (!p1 || !p2 || !q1 || !q2) return fail(NaN, '点缺失')
        const den = len2(sub2(q2, q1))
        if (den === 0) return fail(NaN, '分母线段长度为 0')
        const actual = len2(sub2(p2, p1)) / den
        const tol = relTol(check.ratio, check.tol)
        return {
          check,
          ok: Math.abs(actual - check.ratio) <= tol,
          actual,
          detail: `|${check.path[0]}${check.path[1]}| / |${check.of[0]}${check.of[1]}| = ${actual.toFixed(4)}（期望 ${check.ratio}）`,
        }
      }
      if (check.kind === 'angle') {
        const v = at(check.vertex)
        const a = at(check.from)
        const b = at(check.to)
        if (!v || !a || !b) return fail(NaN, '点缺失')
        const actual = angle2(sub2(a, v), sub2(b, v))
        const tol = check.tol ?? ANGLE_TOL
        return {
          check,
          ok: Math.abs(actual - check.deg) <= tol,
          actual,
          detail: `∠${check.from}${check.vertex}${check.to} = ${actual.toFixed(3)}°（期望 ${check.deg}°）`,
        }
      }
      if (check.kind === 'perpendicular' || check.kind === 'parallel') {
        const a1 = at(check.a[0])
        const a2 = at(check.a[1])
        const b1 = at(check.b[0])
        const b2 = at(check.b[1])
        if (!a1 || !a2 || !b1 || !b2) return fail(NaN, '点缺失')
        const u = sub2(a2, a1)
        const v = sub2(b2, b1)
        if (len2(u) === 0 || len2(v) === 0) return fail(NaN, '线段长度为 0')
        const label = `${check.a.join('')} ${check.kind === 'parallel' ? '∥' : '⊥'} ${check.b.join('')}`
        if (check.kind === 'perpendicular') {
          // 用夹角度量：比点积更直观，也自动与长度尺度无关
          const actual = angle2(u, v)
          const tol = check.tol ?? ANGLE_TOL
          return {
            check,
            ok: Math.abs(90 - actual) <= tol,
            actual,
            detail: `${label}：夹角 ${actual.toFixed(3)}°（期望 90°）`,
          }
        }
        // 平行：叉积归一到 sin(θ)，θ 取 0 或 180 都算平行
        const sin = Math.abs(cross2(u, v)) / (len2(u) * len2(v))
        const actual = (Math.asin(Math.min(1, sin)) * 180) / Math.PI
        const tol = check.tol ?? ANGLE_TOL
        return {
          check,
          ok: actual <= tol,
          actual,
          detail: `${label}：夹角 ${actual.toFixed(3)}°（期望 0°/180°）`,
        }
      }
      if (check.kind === 'collinear') {
        const [a, b, c] = check.points.map(at)
        if (!a || !b || !c) return fail(NaN, '点缺失')
        const u = sub2(b, a)
        const v = sub2(c, a)
        const nu = len2(u)
        if (nu === 0) return fail(NaN, '前两点重合，无法判共线')
        // 点到直线距离：|u × v| / |u|
        const actual = Math.abs(cross2(u, v)) / nu
        const tol = relTol(0, check.tol)
        return {
          check,
          ok: actual <= tol,
          actual,
          detail: `${check.points.join('、')} 共线：C 到 AB 距离 ${actual.toFixed(4)}（期望 0）`,
        }
      }
      // onCircle
      const p = at(check.point)
      const o = at(check.center)
      const t = at(check.through)
      if (!p || !o || !t) return fail(NaN, '点缺失')
      const actual = len2(sub2(p, o)) - len2(sub2(t, o))
      const radius = len2(sub2(t, o))
      const tol = relTol(radius, check.tol)
      return {
        check,
        ok: Math.abs(actual) <= tol,
        actual,
        detail: `${check.point} 在圆${check.center}上：半径差 ${actual.toFixed(4)}（半径 ${radius.toFixed(4)}）`,
      }
    } catch (exc) {
      return fail(NaN, `验证异常: ${String(exc).slice(0, 80)}`)
    }
  })
  const passed = results.filter(r => r.ok).length
  return { ok: passed === results.length, passed, failed: results.length - passed, results }
}

// ==================== 受力图（2026-11-04）====================

export interface ForceCheckResult {
  check: ForceCheck
  ok: boolean
  actual: number
  detail: string
}

export interface ForceVerifyReport {
  ok: boolean
  passed: number
  failed: number
  results: ForceCheckResult[]
}

/**
 * 受力图约束验证。
 *
 * 与几何版的差别在**被验的东西**：几何验的是坐标（点在线/圆上），
 * 受力图验的是**矢量关系**（夹角、比例、合力为零）。`equilibrium` 是这里
 * 最有价值的一条 —— 它是"这张图是不是一个物理上成立的受力分析"的判据，
 * 靠肉眼永远看不出来：三个力各差 2°，图上完全正常，合力却有 3% 的残差。
 *
 * 用 `mag` 当物理量（不是像素长度）：于是 equilibrium 可以真的算，
 * 不需要知道渲染器把图画了多大。
 */
export function verifyForce(spec: ForceSpec): ForceVerifyReport {
  const incline = inclineOf(spec)
  const byId = new Map<string, ForceArrowSpec>()
  for (const f of Array.isArray(spec.forces) ? spec.forces : []) {
    if (f && typeof f.id === 'string') byId.set(f.id, f)
  }
  const checks = Array.isArray(spec.checks) ? spec.checks : []

  const results: ForceCheckResult[] = checks.map(check => {
    const fail = (detail: string): ForceCheckResult => ({ check, ok: false, actual: NaN, detail })
    try {
      if (check.kind === 'equilibrium') {
        const ids = check.forces?.length ? check.forces : [...byId.keys()]
        const list = ids.map(id => byId.get(id)).filter((f): f is ForceArrowSpec => !!f)
        if (list.length === 0) return fail('没有可求和的力')
        const sum = list.reduce<Vec>((acc, f) => add(acc, forceVector(f, incline)), [0, 0])
        const peak = Math.max(...list.map(f => (f.mag > 0 ? f.mag : 1)))
        const residual = len(sum) / peak
        const tol = check.tol ?? 0.02
        return {
          check,
          ok: residual <= tol,
          actual: residual,
          detail: `合力残差 ${(residual * 100).toFixed(1)}%（期望 ≤${(tol * 100).toFixed(0)}%，合力 ${len(sum).toFixed(2)}）`,
        }
      }

      const fa = byId.get(check.a)
      const fb = byId.get(check.b)
      if (!fa || !fb) return fail(`力缺失：${check.a} / ${check.b}`)
      const va = forceVector(fa, incline)
      const vb = forceVector(fb, incline)
      const ang = angle2D(va, vb)

      if (check.kind === 'angle') {
        const tol = check.tol ?? 1
        return {
          check,
          ok: Math.abs(ang - check.deg) <= tol,
          actual: ang,
          detail: `∠(${check.a}, ${check.b}) = ${ang.toFixed(1)}°（期望 ${check.deg}°）`,
        }
      }
      if (check.kind === 'perpendicular') {
        const tol = check.tol ?? 1
        const delta = Math.abs(ang - 90)
        return { check, ok: delta <= tol, actual: delta, detail: `${check.a} ⊥ ${check.b}：夹角 ${ang.toFixed(1)}°` }
      }
      if (check.kind === 'parallel') {
        const tol = check.tol ?? 1
        const delta = Math.min(ang, 180 - ang)
        return { check, ok: delta <= tol, actual: delta, detail: `${check.a} ∥ ${check.b}：夹角 ${ang.toFixed(1)}°` }
      }
      // ratio
      const la = len(va)
      const lb = len(vb)
      if (lb < EPS) return fail('分母力大小为 0，无法判比值')
      const actual = la / lb
      const tol = relTol(check.ratio, check.tol)
      return {
        check,
        ok: Math.abs(actual - check.ratio) <= tol,
        actual,
        detail: `|${check.a}|/|${check.b}| = ${actual.toFixed(3)}（期望 ${check.ratio}）`,
      }
    } catch (exc) {
      return fail(`验证异常: ${String(exc).slice(0, 80)}`)
    }
  })

  const passed = results.filter(r => r.ok).length
  return { ok: passed === results.length, passed, failed: results.length - passed, results }
}
