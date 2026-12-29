/**
 * 3D 场景的纯几何投影（无 React 依赖）。
 *
 * 从 scene3d.tsx 抽出的原因：verify.ts 需要 projectPoint/SceneView 做线段与
 * 角度的校验，而 scene3d.tsx 又要用 verify.ts 校验结果——两文件互相 import
 * 构成循环依赖。把几何基础放进这里，渲染与校验都只向下依赖它。
 */

export interface SceneView {
  yaw: number
  pitch: number
  zoom: number
}

const rad = (deg: number) => (deg * Math.PI) / 180

/**
 * 世界坐标 → 相机平面（未缩放、未居中）。
 * z 轴向上（数学惯例）：先绕 z 轴转 yaw，再绕 x 轴俯仰 pitch；
 * 屏幕 x = x'，屏幕 y = z''（向上为正，画布层负责翻转）。
 */
export function projectPoint(
  at: [number, number, number],
  view: SceneView,
): { x: number; y: number; depth: number } {
  const cy = Math.cos(rad(view.yaw))
  const sy = Math.sin(rad(view.yaw))
  const cp = Math.cos(rad(view.pitch))
  const sp = Math.sin(rad(view.pitch))
  const [x, y, z] = at
  const x1 = x * cy - y * sy
  const y1 = x * sy + y * cy
  const y2 = y1 * cp - z * sp
  const z2 = y1 * sp + z * cp
  return { x: x1, y: z2, depth: y2 }
}
