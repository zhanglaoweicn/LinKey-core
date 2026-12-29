'use client'
/**
 * DiagramRenderer —— spec → 图的分发入口（T5.3/T5.4）。
 *
 * 非法 spec **不渲染**并返回 null：宁可没有图，不画猜出来的图——
 * 与标注层「错位的圈比没有圈更糟」是同一条原则的图形版。
 * isDiagramSpec 的守卫在 types.ts，传输侧（read/grade 路由）过了
 * assertNoAnswerLeak 之后才可能到达这里。
 */

import { BarDiagram } from './bar'
import { ChartDiagram } from './ChartDiagram'
import { ChemEqDiagram } from './chemeq'
import { CircuitDiagram } from './circuit'
import { ForceDiagram } from './force'
import { FormulaDiagram } from './formula'
import { GeometryDiagram } from './geometry'
import { LabeledDiagram } from './labeled'
import { MermaidDiagram } from './mermaid'
import { NumberLineDiagram } from './numberline'
import { ColumnArithmeticDiagram } from './columnarithmetic'
import { OpticsDiagram } from './optics'
import { ParticleDiagram } from './particle'
import { PedigreeDiagram } from './pedigree'
import { PlotDiagram } from './plot'
import { Scene3DDiagram } from './scene3d'
import { TreeDiagram } from './tree'
import { TableDiagram, VennDiagram } from './venn'
import { isDiagramSpec, type DiagramSpec } from './types'
import type { SceneView, SceneTone } from './scene3d'

export type {
  BarSpec, BarRow, BarBrace, VennSpec, VennRegionKey, TableSpec, PlotSpec, PlotSeries,
  Scene3DSpec, MermaidSpec, CircuitSpec, CircuitPart, OpticsSpec, TreeSpec, TreeBranch,
  ParticleSpec, ParticleAtom, PedigreeSpec, PedigreeIndividual, DiagramSpec,
  LabeledSpec, LabeledPart, ChemEqSpec, NumberLineSpec, NumberLinePoint, FormulaSpec,
  ColumnArithmeticSpec,
} from './types'
export type {
  GeometrySpec, GeoPoint2D, GeoStroke, GeoSegmentSpec, GeoLineSpec, GeoRaySpec,
  GeoCircleSpec, GeoArcSpec, GeoAngleMarkSpec, GeoTickSpec, GeoCheck,
} from './types'
export type {
  ForceSpec, ForceArrowSpec, ForceDir, ForceCheck, ForceDecomposeSpec,
} from './types'
export { Scene3DDiagram } from './scene3d'
export { GeometryDiagram } from './geometry'
export { ForceDiagram } from './force'
export { CircuitDiagram } from './circuit'
export { OpticsDiagram } from './optics'
export { TreeDiagram } from './tree'
export { ParticleDiagram } from './particle'
export { PedigreeDiagram } from './pedigree'
export { LabeledDiagram } from './labeled'
export { ChemEqDiagram } from './chemeq'
export { NumberLineDiagram } from './numberline'
export { ColumnArithmeticDiagram } from './columnarithmetic'
export { FormulaDiagram } from './formula'
export { PlotDiagram } from './plot'
export { MermaidDiagram } from './mermaid'
export { isDiagramSpec } from './types'
export { projectPoint as project3DPoint, type SceneView } from './scene3d'
export {
  verifyScene3D, verifyGeometry, verifyForce,
  type VerifyReport, type GeoVerifyReport, type ForceVerifyReport,
} from './verify'

export function DiagramRenderer({
  spec,
  viewSignal,
  activeStep,
  variant,
  tone,
}: {
  spec: DiagramSpec
  /** scene3d：相机飞行信号（点击右侧步骤时传） */
  viewSignal?: { view: SceneView; nonce: number }
  /** scene3d：当前步骤序号（分步聚焦） */
  activeStep?: number
  /** scene3d：default 图卡 / stage 讲解页大图舞台 */
  variant?: 'default' | 'stage'
  /** scene3d：舞台底色（随页面主题） */
  tone?: SceneTone
}) {
  if (!isDiagramSpec(spec)) return null
  if (spec.kind === 'bar') return <BarDiagram spec={spec} />
  if (spec.kind === 'venn') return <VennDiagram spec={spec} />
  if (spec.kind === 'scene3d') {
    return <Scene3DDiagram spec={spec} viewSignal={viewSignal} activeStep={activeStep} variant={variant} tone={tone} />
  }
  if (spec.kind === 'chartjs') return <ChartDiagram spec={spec} />
  if (spec.kind === 'plot') return <PlotDiagram spec={spec} />
  if (spec.kind === 'mermaid') return <MermaidDiagram spec={spec} />
  if (spec.kind === 'geometry') return <GeometryDiagram spec={spec} />
  if (spec.kind === 'force') return <ForceDiagram spec={spec} />
  if (spec.kind === 'circuit') return <CircuitDiagram spec={spec} />
  if (spec.kind === 'optics') return <OpticsDiagram spec={spec} />
  if (spec.kind === 'tree') return <TreeDiagram spec={spec} />
  if (spec.kind === 'particle') return <ParticleDiagram spec={spec} />
  if (spec.kind === 'pedigree') return <PedigreeDiagram spec={spec} />
  if (spec.kind === 'labeled') return <LabeledDiagram spec={spec} />
  if (spec.kind === 'chem-eq') return <ChemEqDiagram spec={spec} />
  if (spec.kind === 'number-line') return <NumberLineDiagram spec={spec} />
  if (spec.kind === 'column-arithmetic') return <ColumnArithmeticDiagram spec={spec} />
  if (spec.kind === 'formula') return <FormulaDiagram spec={spec} />
  return <TableDiagram spec={spec} />
}
