/**
 * scene3d 的可调参数（2026-11-23）。
 *
 * 设计：只允许**一个点沿一条线段移动**（P 在 AB 上、顶点沿高移动等），
 * 其余点/棱/面不动——这样"拖动一个变量，整张图跟着变"的课堂感成立，
 * 又不需要在 spec 里引入表达式求值。几何校验仍按默认位置做（默认位置
 * 必须满足 checks），拖动只是同一构型下的连续变化。
 */

export interface Scene3DParam {
  /** 要移动的点 id（必须存在于 spec.points）。 */
  point: string;
  /** 滑块标题，如「拖动改变 P 的位置」。 */
  label?: string;
  /** 展示用的物理量范围（缺省 0..1，不显示单位）。 */
  min?: number;
  max?: number;
  /** 默认位置对应的物理量；缺省取中点。 */
  value?: number;
  unit?: string;
  /** 端点位置（世界坐标）。t=0 在 from，t=1 在 to。 */
  from: [number, number, number];
  to: [number, number, number];
}

export function paramDefaultT(param?: Scene3DParam | null): number {
  if (!param) return 0.5;
  const lo = param.min ?? 0;
  const hi = param.max ?? 1;
  const v = param.value ?? (lo + hi) / 2;
  if (hi === lo) return 0;
  return Math.max(0, Math.min(1, (v - lo) / (hi - lo)));
}

export function paramDisplay(param: Scene3DParam | null | undefined, t: number): string {
  if (!param) return "";
  const lo = param.min ?? 0;
  const hi = param.max ?? 1;
  const v = lo + (hi - lo) * Math.max(0, Math.min(1, t));
  const rounded = Math.abs(v) >= 10 ? Math.round(v) : Math.round(v * 10) / 10;
  return `${rounded}${param.unit ?? ""}`;
}

/** 返回把目标点移到新位置的副本；未配置参数或点不存在时原样返回。 */
export function applyScene3DParam<P extends { id?: string; name?: string; at: [number, number, number] }>(
  points: P[],
  param: Scene3DParam | null | undefined,
  t: number,
): P[] {
  if (!param) return points;
  const clamped = Math.max(0, Math.min(1, t));
  const [fx, fy, fz] = param.from;
  const [tx, ty, tz] = param.to;
  const at: [number, number, number] = [
    fx + (tx - fx) * clamped,
    fy + (ty - fy) * clamped,
    fz + (tz - fz) * clamped,
  ];
  return points.map((p) => ((p.id ?? p.name) === param.point ? { ...p, at } : p));
}

/* ── 多变量控制台（2026-11-24） ─────────────────────────────────────────
 * 参考 3D 互动课的"实时控制台"：一个 3D 世界可以带 1–3 个独立滑杆，
 * 每个滑杆只让一个点沿自己的一段移动。`param` 继续兼容（等价于单元素
 * `params`），旧 spec 不改一行也能渲染。
 */

export interface Scene3DParamHost {
  param?: Scene3DParam | null;
  params?: Scene3DParam[] | null;
}

/** 归一化成 1–3 个滑杆；`params` 优先，回退旧的 `param`。 */
export function scene3DParams(spec: Scene3DParamHost | null | undefined): Scene3DParam[] {
  if (!spec) return [];
  const list = Array.isArray(spec.params)
    ? spec.params.filter(
        (item): item is Scene3DParam =>
          !!item && typeof item === "object" && typeof item.point === "string" && Array.isArray(item.from) && Array.isArray(item.to),
      )
    : [];
  if (list.length) return list.slice(0, 3);
  return spec.param ? [spec.param] : [];
}

/** 稳定键：滑杆集合或端点变化时重置拖动态。 */
export function scene3DParamsKey(params: Scene3DParam[]): string {
  return params
    .map((p) => `${p.point}|${p.from.join(",")}|${p.to.join(",")}|${p.value ?? ""}`)
    .join("||");
}

export function scene3DParamDefaults(params: Scene3DParam[]): number[] {
  return params.map((param) => paramDefaultT(param));
}

/** 依次应用多个滑杆；后面的滑杆可以覆盖前面已移动的点（由 spec 作者决定，通常不重叠）。 */
export function applyScene3DParams<P extends { id?: string; name?: string; at: [number, number, number] }>(
  points: P[],
  params: Scene3DParam[],
  ts: number[],
): P[] {
  return params.reduce(
    (current, param, index) => applyScene3DParam(current, param, ts[index] ?? paramDefaultT(param)),
    points,
  );
}
