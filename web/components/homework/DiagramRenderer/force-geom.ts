/**
 * 受力图的纯几何：方向解析与矢量工具。
 *
 * 单独成文件是为了让**渲染器与校验器用同一套方向定义**——
 * 渲染器画 `normal` 朝左上、校验器按朝右下算夹角，图就会"看起来对、验证全错"，
 * 而且这种错最难查（两处各自都能自圆其说）。同一份 `dirOf` 是唯一真源。
 */

import type { ForceArrowSpec, ForceSpec, ForceDir } from './types'

export type Vec = [number, number]

export const EPS = 1e-9

export const add = (a: Vec, b: Vec): Vec => [a[0] + b[0], a[1] + b[1]]
export const mul = (a: Vec, k: number): Vec => [a[0] * k, a[1] * k]
export const sub = (a: Vec, b: Vec): Vec => [a[0] - b[0], a[1] - b[1]]
export const len = (a: Vec): number => Math.hypot(a[0], a[1])
export const dot = (a: Vec, b: Vec): number => a[0] * b[0] + a[1] * b[1]

export const unit = (a: Vec): Vec => {
  const n = len(a)
  return n < EPS ? [1, 0] : [a[0] / n, a[1] / n]
}

export const rot = (a: Vec, deg: number): Vec => {
  const r = (deg * Math.PI) / 180
  return [a[0] * Math.cos(r) - a[1] * Math.sin(r), a[0] * Math.sin(r) + a[1] * Math.cos(r)]
}

/** 斜面倾角（度）：只有 incline 才有，夹到 (1, 89) —— 0°/90° 画不出斜面 */
export function inclineOf(spec: ForceSpec): number | null {
  if (spec.surface?.type !== 'incline') return null
  const raw = Number(spec.surface.angle ?? 30)
  if (!Number.isFinite(raw)) return 30
  return Math.min(89, Math.max(1, raw))
}

/**
 * 语义锚 → 单位方向（y 轴向上）。
 *
 * 退化规则（水平面 / 悬空）：`normal` → 竖直向上；`alongDown` → 朝右；
 * `alongUp` → 朝左。写在这里而不是散在渲染分支里，prompt 与校验器读同一段。
 */
export function dirOf(dir: ForceDir, inclineDeg: number | null): Vec {
  const t = inclineDeg ?? 0
  const d: Vec = [Math.cos((t * Math.PI) / 180), Math.sin((t * Math.PI) / 180)]
  switch (dir) {
    case 'down':
      return [0, -1]
    case 'up':
      return [0, 1]
    case 'left':
      return [-1, 0]
    case 'right':
    case 'horizontal':
      return [1, 0]
    case 'normal':
      return inclineDeg === null ? [0, 1] : [-d[1], d[0]]
    case 'alongDown':
      return inclineDeg === null ? [1, 0] : [-d[0], -d[1]]
    case 'alongUp':
      return inclineDeg === null ? [-1, 0] : [d[0], d[1]]
    default:
      return [0, -1]
  }
}

/** 一根力的单位方向：`deg` 优先于 `dir`（deg 给的是绝对角度，0=右，逆时针） */
export function forceDir(f: ForceArrowSpec, inclineDeg: number | null): Vec {
  const base = typeof f.deg === 'number' && Number.isFinite(f.deg)
    ? rot([1, 0], f.deg)
    : dirOf(f.dir, inclineDeg)
  return unit(base)
}

/** 一根力的物理矢量（长度 = mag）。校验用这个，画图用归一化后的版本 */
export function forceVector(f: ForceArrowSpec, inclineDeg: number | null): Vec {
  const mag = Number.isFinite(f.mag) && f.mag > 0 ? f.mag : 1
  return mul(forceDir(f, inclineDeg), mag)
}

/** 两矢量夹角（度，0–180） */
export function angleBetween(a: Vec, b: Vec): number {
  const na = len(a)
  const nb = len(b)
  if (na < EPS || nb < EPS) return NaN
  const c = Math.min(1, Math.max(-1, dot(a, b) / (na * nb)))
  return (Math.acos(c) * 180) / Math.PI
}
