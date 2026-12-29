/**
 * DiagramRenderer spec 契约（T5.3/T5.4）。
 *
 * 铁律（PLAN v2.0 WP5）：**图由参数化 SVG 规则渲染，LLM 只出 spec JSON，绝不自由作画**。
 * spec 里的一切都是"结构 + 数字 + 短标签"，几何与布局全部由渲染器决定——
 * 这让图可以快照测试、可以让机器守卫扫描，也让"图错了"变成"spec 错了"这种可定位的错。
 *
 * 反抄答案纪律在 spec 层同样成立（详见 docs/k12/diagram-spec.md）：
 * 所有 label/caption 字段不得包含最终答案或答案的中间结果——生成侧由 prompt 约束，
 * 传输侧由 assertNoAnswerLeak 把关；渲染器不做语义判断，但机器守卫扫描 label 字段。
 *
 * @see docs/k12/diagram-spec.md
 */

import type { Scene3DParam } from '@/lib/scene3d-param'

/** 线段图的一行（一个量）。 */
export interface BarRow {
  /** 行名："小明" / "原计划" / "去程" */
  label: string
  /**
   * 分段。每段三选一：
   *  - `count`：n 个基准块（倍数题："3 份"）；
   *  - `weight`：相对长度（行程题按距离画比例，无基准块概念）；
   *  两者都给时 count 优先（count === weight 的糖衣写法）。
   */
  segments: Array<{
    count?: number
    weight?: number
    /** 段上短标签（"去程 240 米"），≤10 字 */
    label?: string
    /** 未知段：斜纹填充 + "?"，是"要求的量" */
    unknown?: boolean
  }>
  /** 行尾合计标签（"共 ? 元"），可空 */
  total?: string
  /** 行程题的站点名：n 段 → n+1 个刻度标签，从左到右 */
  ticks?: string[]
}

/** 行间大括号（倍数/和差关系）："小明是小刚的 3 倍" 标在小刚行 → 小明行。 */
export interface BarBrace {
  /** 起点行 index（被比较的量） */
  from: number
  /** 终点行 index（要求的量） */
  to: number
  /** 关系短标签（"3 倍" / "多 2 个"），≤8 字，不得含答案数值 */
  label: string
}

export interface BarSpec {
  kind: 'bar'
  title?: string
  rows: BarRow[]
  braces?: BarBrace[]
  /** 图下一句引导语，可空 */
  caption?: string
}

/** 韦恩图区域键：2 圈 = a/b/ab；3 圈再叠加 c/ab/ac/bc/abc。 */
export type VennRegionKey =
  | 'a'
  | 'b'
  | 'c'
  | 'ab'
  | 'ac'
  | 'bc'
  | 'abc'

export interface VennSpec {
  kind: 'venn'
  title?: string
  /** 圈名（2 或 3 个） */
  circles: string[]
  /** 区域内容：键缺失 = 该区域留空 */
  regions: Partial<Record<VennRegionKey, string>>
  caption?: string
}

export interface TableSpec {
  kind: 'table'
  title?: string
  headers: string[]
  rows: string[][]
  /** 高亮列（条件列/问题列），0-based */
  highlightCol?: number
  caption?: string
}

/**
 * 3D 场景 spec（figure 契约 §6.1 的 space:"3d" 扩展域，v0）。
 *
 * 立体几何 / 空间向量的线框场景：点 + 棱 + 标签 + 视角。隐藏棱用
 * `style:"dashed"` **由 spec 声明**（试卷图怎么标虚线，spec 就怎么写）——
 * 渲染器不做遮挡判定（线框阶段不引入画家算法），保持"spec 声明事实、
 * 渲染器只管画"的同源原则。约束式（AB⊥CD 等）进 constraints，是后续
 * "程序化验证约束是否满足"的挂载点（渲染器 v0 不消费）。
 */
export interface Scene3DPoint {
  /** 点标识。LLM 实际输出常用 name（真机 2026-11-02）——两者至少有一个，
   *  渲染/验证按 id||name 归一；edges/checks 引用哪个就用哪个。 */
  id?: string
  /** 世界坐标 [x, y, z]，z 轴向上（数学惯例） */
  at: [number, number, number]
  label?: string
  /** 标签相对投影像素的偏移（默认 (6, -8)） */
  labelDx?: number
  labelDy?: number
  /** LLM 常用 name 代替 id（真机 2026-11-02）：渲染/验证按 id||name 归一 */
  name?: string
}

export interface Scene3DEdge {
  from: string
  to: string
  style?: 'solid' | 'dashed'
  /** 棱标签（"AC′"），放在棱中点 */
  label?: string
}

export interface Scene3DSpec {
  kind: 'scene3d'
  title?: string
  points: Scene3DPoint[]
  edges: Scene3DEdge[]
  /** 初始视角（度）：yaw 绕 z 轴，pitch 俯仰。缺省 (-32, 18)，即教科书视角 */
  view?: { yaw?: number; pitch?: number; zoom?: number }
  /** 人读的约束式（"OM = 2MA"），展示用 */
  constraints?: string[]
  /**
   * 实体面（GeoGebra 观感的关键）：半透明填充让"体"读作体而不是线框。
   * ids 顺序即面的顶点环绕序；缺省透明度见渲染器。透明面同时是
   * 画家算法排序的输入——没有面的 scene3d 退化为纯线框。
   */
  faces?: Array<{ ids: string[]; opacity?: number }>
  /** 坐标轴（向量/坐标系题）：GeoGebra 惯例 x 红 / y 绿 / z 蓝，带刻度 */
  axes?: { origin: string; length: number; ticks?: number }
  /**
   * 所求目标线段（2026-11-10，上游解题标注图对齐）：渲染成金色虚线并
   * 自动标 "XX = ?"（label 可覆盖）。端点必须是 spec 里存在的点 id；
   * 这是"图回答题目在问什么"的关键一层——条件图只画条件，目标线段
   * 让孩子一眼看见这道题要求的是哪条线。
   */
  targets?: Array<{ from: string; to: string; label?: string }>
  /** 步骤即镜头（T5.7 深化）：每个解题步骤一个观察角，步骤树点击/推进时相机飞行 */
  steps?: Array<{
    claim: string
    view: { yaw: number; pitch: number; zoom?: number }
    /** 本步聚焦的点/棱端点名（anatomy 式分步消隐；缺省 = 全部等权展示） */
    focus?: string[]
  }>
  /**
   * 机器可验的几何事实（T5.3 图可信闸门）：渲染前/后程序化验证，
   * 不过关 = spec 坐标不满足题意 = 图不可信。与批改的算术沙箱复核同构。
   */
  checks?: Scene3DCheck[]
  caption?: string
  /** 可选：一个点沿线段移动（拖动一个变量看整张图变化）；默认位置必须满足 checks */
  param?: Scene3DParam
  /** 可选：1–3 个独立滑杆组成的小控制台（优先于 param） */
  params?: Scene3DParam[]
  /** 可选截面：过三个点 id 的平面与棱框求交，渲染截面多边形 */
  crossSection?: { plane: [string, string, string]; label?: string }
}

/** 机器可验约束（数值空间，v1 七种；长度/比值/点积 2% 或 0.05，角度 1°） */
export type Scene3DCheck =
  | { kind: 'length'; edge: [string, string]; equals: number; tol?: number }
  /** |path| / |of| = ratio（题4 的 OM:MA=2 用 length+ratio 皆可，ratio 更贴题意） */
  | { kind: 'ratio'; path: [string, string]; of: [string, string]; ratio: number; tol?: number }
  | { kind: 'angle'; vertex: string; from: string; to: string; deg: number; tol?: number }
  /** 向量 a·b = equals（垂直即 equals:0） */
  | { kind: 'dot'; a: [string, string]; b: [string, string]; equals: number; tol?: number }
  /** 两线段平行（夹角 0° 或 180°，tol 为角度容差，默认 1°） */
  | { kind: 'parallel'; a: [string, string]; b: [string, string]; tol?: number }
  /** 两线段垂直（夹角 90°，tol 为角度容差，默认 1°） */
  | { kind: 'perpendicular'; a: [string, string]; b: [string, string]; tol?: number }
  /** 四点共面（tol 为相对点距容差，默认 2%） */
  | { kind: 'coplanar'; points: [string, string, string, string]; tol?: number }
  /** M 是线段 AB 的中点（tol 为绝对距离容差，默认 max(0.05, 2%|AB|)） */
  | { kind: 'midpoint'; point: string; edge: [string, string]; tol?: number }
  /** M 在线段 AB 上且 |AM| / |AB| = ratio（0..1，默认容差同上） */
  | { kind: 'on_segment'; point: string; edge: [string, string]; ratio: number; tol?: number }

/**
 * 函数/关系绘图（智能几何槽位 v1）：LLM 出采样点列而不是表达式字符串——
 * 前端不做表达式求值（安全边界），数值采样由模型完成，绘制确定性。
 */
export interface PlotSeries {
  expression?: string
  /** 图例名（≤12 字） */
  label: string
  /** 采样点列（≥2 个，按 x 升序）；LLM 按表达式在 xRange 内均匀采样 */
  points: Array<[number, number]>
  color?: string
  dashed?: boolean
}

/**
 * Chart.js 图表（可视化循环 chartjs 产物，2026-11-10 接入）：
 * config 是**标准 Chart.js 配置 JSON**（type/data/options），由上游校验器
 * （chartjs validator）把关；kid 端 chart.js/auto 渲染，零二次解析纪律外的处理。
 */
export interface ChartSpec {
  kind: 'chartjs'
  title?: string
  /** 标准 Chart.js 配置（type/data/options），原样透传给 chart.js/auto */
  config: Record<string, unknown>
  caption?: string
}

export interface PlotSpec {
  kind: 'plot'
  title?: string
  /** x 轴范围 */
  xRange: [number, number]
  /** y 轴范围；缺省由数据自适应 */
  yRange?: [number, number]
  xLabel?: string
  yLabel?: string
  series: PlotSeries[]
  crossings?: Array<[number, number]>
  chordLineIndex?: number
  caption?: string
}

/**
 * Mermaid 图（文科导图：历史时间轴/思维导图/关系图）。
 * source 是 mermaid 语法文本——strict 安全级别渲染，XSS 由 mermaid 防护；
 * 渲染失败显示错误框而不是空图（宁缺毋滥）。
 */
export interface MermaidSpec {
  kind: 'mermaid'
  title?: string
  source: string
  caption?: string
}

/**
 * 平面几何 spec（2026-11-03，替代 GeoGebra 槽位）。
 *
 * 为什么自建而不是嵌 GeoGebra：①GeoGebra 官方许可明确"商用需单独授权"，
 * 本产品是商业软件，出处即违规；②其运行时靠 geogebra.org CDN 拉
 * deployggb.js，纯桌面工位断网即白屏；③母公司破产重整，长期不可依赖。
 * 自建则合规、离线、可快照测试，且与其余 spec 共用同一条"图可信"纪律。
 *
 * 铁律同 scene3d：**LLM 只报点坐标与关系，渲染器决定像素**，`checks` 里
 * 逐条写可验证的几何事实（长度/比值/角/垂直/平行/共线/点在圆上），
 * 由 verifyGeometry 算数值——"看起来像直角"不算数。
 *
 * 坐标约定：`at: [x, y]`，**y 轴向上**（数学惯例，不是屏幕坐标）；渲染器
 * 负责翻转与等比缩放（等比是硬要求：非等比会把直角画成钝角）。
 */
export interface GeoPoint2D {
  /** 点标识（"A" / "O" / "P1"）；segments/circles/checks 全按此引用 */
  id: string
  /** 平面坐标 [x, y]，y 轴向上 */
  at: [number, number]
  /** 显示名，缺省用 id */
  label?: string
  /** 标签相对点的像素偏移（缺省由渲染器按点所在方位挑一个不压线的方向） */
  labelDx?: number
  labelDy?: number
  /** 隐藏点：只作作图锚点，不画点、不画标签（如圆上取点的辅助点） */
  hidden?: boolean
}

/** 线型：solid 实体 / dashed 虚线（隐藏线、延长线）/ aux 辅助线（浅色细虚线） */
export type GeoStroke = 'solid' | 'dashed' | 'aux'

export interface GeoSegmentSpec {
  from: string
  to: string
  style?: GeoStroke
  /** 边上的短标签（"AB = 5"，≤10 字，不得含答案） */
  label?: string
}

/** 直线：过两点并向两端延伸到视野边界 */
export interface GeoLineSpec {
  through: [string, string]
  style?: GeoStroke
}

/** 射线：从 from 出发，经 through 单向延伸 */
export interface GeoRaySpec {
  from: string
  through: string
  style?: GeoStroke
}

/**
 * 圆：半径二选一——给 `r`（数值），或给 `through`（圆上一点，更好：
 * LLM 不必自己算半径，也不会算错）。
 */
export interface GeoCircleSpec {
  center: string
  r?: number
  through?: string
  style?: GeoStroke
  label?: string
}

/** 圆弧：圆心 + 两端点（画劣弧；优弧用两端点顺序声明，跨 180° 自动判） */
export interface GeoArcSpec {
  center: string
  from: string
  to: string
  style?: GeoStroke
}

/**
 * 角标记：`right: true` 画直角小方块（不许再给 deg），否则画弧 +
 * 可选度数文本。`count` 是弧的条数（教科书中相等角用 1/2/3 条弧区分）。
 */
export interface GeoAngleMarkSpec {
  vertex: string
  from: string
  to: string
  right?: boolean
  /** 度数文本（"60°"）；**不得写答案数值**，只标题给已知角 */
  deg?: number
  label?: string
  /** 弧的条数 1–3，缺省 1 */
  count?: number
}

/** 等长标记（"//" "×"）：画在边中点，count 是笔画数 1–3 */
export interface GeoTickSpec {
  from: string
  to: string
  count?: number
}

/** 平面几何机器可验约束（v1 七种） */
export type GeoCheck =
  | { kind: 'length'; edge: [string, string]; equals: number; tol?: number }
  | { kind: 'ratio'; path: [string, string]; of: [string, string]; ratio: number; tol?: number }
  | { kind: 'angle'; vertex: string; from: string; to: string; deg: number; tol?: number }
  /** 两线段垂直（a、b 各是一对端点） */
  | { kind: 'perpendicular'; a: [string, string]; b: [string, string]; tol?: number }
  | { kind: 'parallel'; a: [string, string]; b: [string, string]; tol?: number }
  | { kind: 'collinear'; points: [string, string, string]; tol?: number }
  /** point 到 center 的距离等于 center→through（即 point 在圆上） */
  | { kind: 'onCircle'; point: string; center: string; through: string; tol?: number }

export interface GeometrySpec {
  kind: 'geometry'
  title?: string
  points: GeoPoint2D[]
  segments?: GeoSegmentSpec[]
  lines?: GeoLineSpec[]
  rays?: GeoRaySpec[]
  circles?: GeoCircleSpec[]
  arcs?: GeoArcSpec[]
  angles?: GeoAngleMarkSpec[]
  ticks?: GeoTickSpec[]
  /** 视窗：缺省按内容包围盒 + 边距自适应；给了就严格照给（用于"只画局部"） */
  view?: { xMin?: number; xMax?: number; yMin?: number; yMax?: number }
  checks?: GeoCheck[]
  caption?: string
}

/** 受力图的方向：语义锚优先于角度。
 *
 *  为什么给语义锚：`normal` / `alongDown` 这类方向依赖斜面倾角，让模型自己把
 *  30° 旋转后写成 "deg: 300"，错一个符号就画成朝上——而图看起来仍然"很像"。
 *  给锚点，方向由渲染器按倾角算，模型只负责"用哪个词"，错不了。
 */
export type ForceDir =
  | 'down'
  | 'up'
  | 'left'
  | 'right'
  | 'normal'
  | 'alongDown'
  | 'alongUp'
  | 'horizontal'

/** 一根力箭头。`mag` 是**物理量**（N 或相对倍数），渲染器统一归一化长度。 */
export interface ForceArrowSpec {
  /** 唯一 id，checks 用它引用（"G" / "N" / "f"） */
  id: string
  /** 图上短标签，≤6 字（"G" / "N" / "f=3N"）。不得含答案数值 */
  label?: string
  dir: ForceDir
  /** 方向精确覆盖（0=右，逆时针为正，单位度）。给了就不用 dir 推算 */
  deg?: number
  /** 力的大小（N / 相对值）。只用于画长度与 checks，不显示成数字 */
  mag: number
  /** 从哪儿画起：center=物体中心，contact=接触点（斜面题画 N 用） */
  origin?: 'center' | 'contact'
  /** 线型：solid=已知力，dashed=分力/未知 */
  style?: 'solid' | 'dashed'
  /** 一个力用两种颜色强调（"这个力是新增的"），缺省不强调 */
  emphasis?: boolean
}

/** 正交分解：把 `of` 这个力按坐标轴拆成两条虚线，画在箭头尖端。 */
export interface ForceDecomposeSpec {
  of: string
  /** 分解轴：'along-perp'（沿面/垂直面）或 'h-v'（水平/竖直） */
  axes: 'along-perp' | 'h-v'
  /** 是否把两个分力也画成虚线箭头（默认 true） */
  showParts?: boolean
}

/** 受力图机器可验约束 */
export type ForceCheck =
  | { kind: 'angle'; a: string; b: string; deg: number; tol?: number }
  | { kind: 'perpendicular'; a: string; b: string; tol?: number }
  | { kind: 'parallel'; a: string; b: string; tol?: number }
  | { kind: 'ratio'; a: string; b: string; ratio: number; tol?: number }
  /** 合力为零（平衡题）：各力矢量和的模 ≈ 0 */
  | { kind: 'equilibrium'; forces?: string[]; tol?: number }

export interface ForceSpec {
  kind: 'force'
  title?: string
  /** 承托面：none=悬空/水平面，incline=斜面（angle 必填） */
  surface?: { type: 'none' | 'horizontal' | 'incline'; angle?: number }
  /** 被研究的物体 */
  body?: { shape?: 'block' | 'ball'; label?: string }
  forces: ForceArrowSpec[]
  decompose?: ForceDecomposeSpec[]
  checks?: ForceCheck[]
  caption?: string
}

/**
 * 电路图（2026-11-24，动画讲解线）。
 *
 * 与视频课件 kit 的 Circuit **同一套符号语义**：模型只报"有哪些元件、
 * 接在哪"，不写路径/不画图。坐标是画布单位（y 向下），渲染器按包围盒
 * 等比缩放；`rot` 取 0/90/180/270，0° = 元件躺在水平导线上。
 */
export type CircuitPart =
  | { kind: 'battery'; x: number; y: number; rot?: number; label?: string }
  | { kind: 'resistor'; x: number; y: number; rot?: number; label?: string }
  | { kind: 'lamp'; x: number; y: number; rot?: number; label?: string }
  | { kind: 'switch'; x: number; y: number; rot?: number; closed?: boolean; label?: string }
  | { kind: 'meter'; x: number; y: number; rot?: number; meter: 'A' | 'V'; label?: string }
  | { kind: 'wire'; points: Array<[number, number]> }

export interface CircuitSpec {
  kind: 'circuit'
  title?: string
  /** 元件与导线；至少含一个元件和一段闭合/开放的导线路径 */
  parts: CircuitPart[]
  caption?: string
}

/**
 * 光路图（2026-11-24，动画讲解线）。
 *
 * 只收"物理事实"（焦距、物距、物高、折射率、入射角），成像位置与三条
 * 特殊光线全部由渲染器按薄透镜公式/反射定律算——模型不给坐标，也就不
 * 可能把像画错位置。三种场景：
 *  - lens：凸/凹透镜成像（u、f、h → v = uf/(u-f)，m = -v/u）
 *  - mirror：平面镜成像（等大、等距、虚像）
 *  - refraction：光的折射（n1·sin i = n2·sin r，含全反射）
 */
export interface OpticsSpec {
  kind: 'optics'
  scene: 'lens' | 'mirror' | 'refraction' | 'eye' | 'layers' | 'two-lens'
  title?: string
  /** lens 场景：凸透镜（默认）或凹透镜 */
  lens?: 'convex' | 'concave'
  /** mirror 场景：平面镜（默认）、凹面镜或凸面镜 */
  mirror?: 'plane' | 'concave' | 'convex'
  /** eye 场景：正常眼/近视/远视 */
  condition?: 'normal' | 'myopia' | 'hyperopia'
  /** eye 场景：是否画出矫正镜 */
  correction?: boolean
  /** layers 场景：从上到下的折射率（2~4 层） */
  layers?: number[]
  /** two-lens 场景：telescope / microscope */
  mode?: 'telescope' | 'microscope'
  /** two-lens 场景：物镜/目镜焦距 */
  focal1?: number
  focal2?: number
  /** two-lens 场景：两镜间距 */
  separation?: number
  /** 焦距绝对值（>0，单位任意，与物距同单位） */
  focal?: number
  /** 物距（>0，物体在透镜/镜面左侧） */
  objectDistance?: number
  /** 物高（>0，向上） */
  objectHeight?: number
  /** mirror 场景：镜面高度（用于画镜子，缺省按物高 3 倍） */
  mirrorHeight?: number
  /** refraction 场景：入射侧/出射侧折射率 */
  n1?: number
  n2?: number
  /** refraction 场景：入射角（度，0..89，相对法线） */
  incidence?: number
  caption?: string
}

/**
 * 树状图（2026-11-24，动画讲解线）。
 *
 * 概率/计数题的"第一次→第二次→结果"结构：模型只报分支事件与概率，
 * 布局与连线由渲染器算。叶节点按行等距排布，父节点落在子节点纵向中点。
 */
export interface TreeBranch {
  /** 分支事件名（"红球" / "正面"），≤12 字 */
  label: string
  /** 概率/权重，可写 "1/2" 或 0.5；只展示，不参与计算 */
  probability?: string | number
  /** 叶节点结果（"3/8"），仅叶节点使用 */
  outcome?: string
  children?: TreeBranch[]
}

export interface TreeSpec {
  kind: 'tree'
  title?: string
  /** 每一层的标题（["第一次", "第二次"]），可选 */
  levels?: string[]
  branches: TreeBranch[]
  caption?: string
}

/**
 * 微观粒子示意图（2026-11-24，动画讲解线）。
 *
 * 元素符号 + 电荷 + 单/双/三键；颜色由元素决定，模型只给坐标与连接。
 * 用于分子/原子/离子/化学式/化合价这些"看不见"的知识点。
 */
export interface ParticleAtom {
  /** 元素符号（H/O/C/Na/Cl…），或 "e" 表示电子 */
  element: string
  x: number
  y: number
  /** 电荷（"+"/"−"/"2+"），可选 */
  charge?: string
  /** 覆盖显示文字（如 "Na⁺"）；缺省用 element */
  label?: string
}

export interface ParticleBond {
  /** atoms 数组下标 */
  from: number
  to: number
  /** 1 单键 / 2 双键 / 3 三键 */
  order?: 1 | 2 | 3
  dashed?: boolean
}

export interface ParticleSpec {
  kind: 'particle'
  title?: string
  atoms: ParticleAtom[]
  bonds?: ParticleBond[]
  caption?: string
}

/**
 * 遗传系谱图（2026-11-24，动画讲解线）。
 *
 * 模型只报代际、性别、患病/携带、婚配与子代；符号与连线由渲染器画。
 * 方形=男，圆形=女，实心=患病，中心点=携带者，斜线=已故。
 */
export interface PedigreeIndividual {
  id: string
  sex: 'male' | 'female'
  /** 第几代（1 开始） */
  generation: number
  /** 同代内从左到右的列（0 开始） */
  order: number
  affected?: boolean
  carrier?: boolean
  deceased?: boolean
  /** 图上标签（"Ⅰ-1"），缺省用 id */
  label?: string
}

export interface PedigreeUnion {
  parents: [string, string]
  children: string[]
}

export interface PedigreeSpec {
  kind: 'pedigree'
  title?: string
  individuals: PedigreeIndividual[]
  unions?: PedigreeUnion[]
  caption?: string
}

/**
 * 结构标注图（2026-11-24，动画讲解线）。
 *
 * 生物细胞/器官、化学装置：一个主体形状 + 若干"锚点→引线→标签"。
 * 模型只给主体范围和部件位置，标签落点与引线由渲染器排。
 */
export interface LabeledPart {
  /** 锚点（画布单位） */
  at: [number, number]
  label: string
  /** 标签放哪一侧；缺省按锚点相对主体中心自动选 */
  side?: 'left' | 'right'
}

export interface LabeledSpec {
  kind: 'labeled'
  title?: string
  body: {
    shape?: 'ellipse' | 'rect' | 'roundRect'
    x: number
    y: number
    w: number
    h: number
    label?: string
  }
  parts: LabeledPart[]
  caption?: string
}

/**
 * 化学方程式（2026-11-24，动画讲解线）。
 * 模型只写反应物/生成物与条件，下标、箭头、加号由渲染器排。
 */
export interface ChemEqSpec {
  kind: 'chem-eq'
  title?: string
  left: string[]
  right: string[]
  /** 箭头上下条件（"点燃" / "Δ" / "催化剂"） */
  above?: string
  below?: string
  caption?: string
}

/** 数轴（2026-11-24，动画讲解线）。 */
export interface NumberLinePoint {
  value: number
  label?: string
  /** 空心点（不等式端点） */
  open?: boolean
  color?: string
}

export interface NumberLineInterval {
  from: number
  to: number
  label?: string
  /** 画在数轴上方或下方 */
  side?: 'above' | 'below'
}

export interface NumberLineSpec {
  kind: 'number-line'
  title?: string
  min: number
  max: number
  step?: number
  points?: NumberLinePoint[]
  intervals?: NumberLineInterval[]
  caption?: string
}

/** 公式/推导排版（2026-11-24，动画讲解线）。 */
export interface FormulaStepSpec {
  /** KaTeX 源码（不含 $ 定界符） */
  latex: string
  /** 这一步做了什么（去括号/合并同类项/代入…） */
  note?: string
}

export interface FormulaSpec {
  kind: 'formula'
  title?: string
  /** 单个公式；与 steps 二选一 */
  latex?: string
  /** 多步推导；2-8 步，按执行顺序 */
  steps?: FormulaStepSpec[]
  caption?: string
}

/** 小学竖式/数位表（2026-12-22）。进位/借位/部分积由后端 validator 推导。 */
export interface ColumnArithmeticSpec {
  kind: 'column-arithmetic'
  operator: '+' | '-' | '×'
  a: string
  b: string
  result: string
  title?: string
  caption?: string
  /** 加法：每一数位向高位的进位（0/1），个位在 index 0 */
  carries?: number[]
  /** 减法：每一数位是否向高位借位（0/1），个位在 index 0 */
  borrows?: number[]
  /** 乘法：按乘数数位从低到高的部分积 */
  partials?: Array<{ digit: number; place: number; value: string }>
}

export type DiagramSpec =
  | BarSpec
  | VennSpec
  | TableSpec
  | PlotSpec
  | Scene3DSpec
  | MermaidSpec
  | GeometrySpec
  | ForceSpec
  | CircuitSpec
  | OpticsSpec
  | TreeSpec
  | ParticleSpec
  | PedigreeSpec
  | LabeledSpec
  | ChemEqSpec
  | NumberLineSpec
  | FormulaSpec
  | ChartSpec
  | ColumnArithmeticSpec

const DIAGRAM_KINDS = new Set([
  'bar',
  'venn',
  'table',
  'plot',
  'scene3d',
  'mermaid',
  'geometry',
  'force',
  'chartjs',
  'circuit',
  'optics',
  'tree',
  'particle',
  'pedigree',
  'labeled',
  'chem-eq',
  'number-line',
  'formula',
  'column-arithmetic',
])

export function isDiagramSpec(raw: unknown): raw is DiagramSpec {
  if (!raw || typeof raw !== 'object') return false
  const kind = (raw as { kind?: unknown }).kind
  return typeof kind === 'string' && DIAGRAM_KINDS.has(kind)
}
