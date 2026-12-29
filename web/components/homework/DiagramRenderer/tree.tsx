'use client'
/**
 * TreeDiagram（动画线，2026-11-24）。
 *
 * 概率/计数题的树状图：模型只报"每一层有哪些分支、概率/结果是多少"，
 * 布局、连线、叶节点对齐全部由渲染器算——分支再多也不会画出交叉线。
 * 叶子按行等距排布，父节点落在子节点纵向中点，是教科书树状图的标准版式。
 */

import type { TreeBranch, TreeSpec } from './types'

const ROW = 58
const COL = 200
const PAD = 44
const ROOT_GAP = 76

function leafCount(node: TreeBranch): number {
  if (!node.children?.length) return 1
  return node.children.reduce((sum, child) => sum + leafCount(child), 0)
}

function maxDepth(nodes: TreeBranch[], depth = 1): number {
  let best = depth
  for (const node of nodes) {
    if (node.children?.length) best = Math.max(best, maxDepth(node.children, depth + 1))
  }
  return best
}

export function TreeDiagram({ spec }: { spec: TreeSpec }) {
  const totalLeaves = Math.max(
    1,
    spec.branches.reduce((sum, branch) => sum + leafCount(branch), 0),
  )
  const depth = maxDepth(spec.branches)
  const width = PAD * 2 + ROOT_GAP + depth * COL + 150
  const height = PAD * 2 + totalLeaves * ROW
  const positions = new Map<TreeBranch, { x: number; y: number }>()
  let cursor = PAD

  const place = (node: TreeBranch, level: number): number => {
    const x = PAD + ROOT_GAP + level * COL
    if (!node.children?.length) {
      const y = cursor + ROW / 2
      cursor += ROW
      positions.set(node, { x, y })
      return y
    }
    const start = cursor
    const childYs = node.children.map((child) => place(child, level + 1))
    const y = (start + cursor) / 2
    positions.set(node, { x, y })
    return y
  }

  for (const branch of spec.branches) place(branch, 0)

  const edges: Array<{ from: TreeBranch; to: TreeBranch }> = []
  const walk = (node: TreeBranch) => {
    for (const child of node.children ?? []) {
      edges.push({ from: node, to: child })
      walk(child)
    }
  }
  spec.branches.forEach(walk)

  const label = (value: string | number | undefined) =>
    value === undefined || value === null ? '' : String(value)
  const topYs = spec.branches
    .map((branch) => positions.get(branch)?.y)
    .filter((value): value is number => value !== undefined)
  const rootY = topYs.length ? topYs.reduce((sum, value) => sum + value, 0) / topYs.length : PAD

  return (
    <figure
      className="k12-diagram"
      data-diagram="tree"
      role="img"
      aria-label={spec.title || '树状图'}
      style={{ color: 'var(--foreground, #1f2937)' }}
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
        viewBox={`0 0 ${width} ${height}`}
        className="k12-diagram__svg"
        aria-hidden="true"
        style={{ width: '100%', height: 'auto', display: 'block' }}
      >
        {/* 层名 */}
        {(spec.levels ?? []).slice(0, depth).map((level, index) => (
          <text
            key={`level-${index}`}
            x={PAD + ROOT_GAP + index * COL}
            y={22}
            textAnchor="middle"
            fontSize={13}
            fill="var(--muted-foreground, #6b7280)"
          >
            {level}
          </text>
        ))}

        {/* 根节点：所有第一次分支从同一点出发 */}
        <circle cx={PAD} cy={rootY} r={4.2} fill="currentColor" />
        {spec.branches.map((branch, index) => {
          const target = positions.get(branch)
          if (!target) return null
          const text = branch.probability !== undefined ? `${branch.label} ${branch.probability}` : branch.label
          return (
            <g key={`root-${index}`}>
              <line
                x1={PAD + 8}
                y1={rootY}
                x2={target.x - 8}
                y2={target.y}
                stroke="currentColor"
                strokeWidth={1.8}
                strokeLinecap="round"
                opacity={0.72}
              />
              <text
                x={target.x - 12}
                y={target.y + (target.y >= rootY ? 18 : -10)}
                textAnchor="end"
                fontSize={13.5}
                fontWeight={500}
                fill="currentColor"
                stroke="var(--card, #ffffff)"
                strokeWidth={5}
                paintOrder="stroke"
              >
                {text}
              </text>
            </g>
          )
        })}

        {/* 分支线 */}
        {edges.map(({ from, to }, index) => {
          const a = positions.get(from)
          const b = positions.get(to)
          if (!a || !b) return null
          return (
            <line
              key={`edge-${index}`}
              x1={a.x + 8}
              y1={a.y}
              x2={b.x - 8}
              y2={b.y}
              stroke="currentColor"
              strokeWidth={1.8}
              strokeLinecap="round"
              opacity={0.72}
            />
          )
        })}

        {/* 分支标签：靠子节点、向外侧错开，文字带底色描边，避免压线 */}
        {edges.map(({ from, to }, index) => {
          const a = positions.get(from)
          const b = positions.get(to)
          if (!a || !b || !to.label) return null
          const text =
            to.probability !== undefined ? `${to.label} ${label(to.probability)}` : to.label
          return (
            <text
              key={`label-${index}`}
              x={b.x - 12}
              y={b.y + (b.y >= a.y ? 18 : -10)}
              textAnchor="end"
              fontSize={13.5}
              fontWeight={500}
              fill="currentColor"
              stroke="var(--card, #ffffff)"
              strokeWidth={5}
              paintOrder="stroke"
            >
              {text}
            </text>
          )
        })}

        {/* 节点 */}
        {Array.from(positions.entries()).map(([node, pos], index) => (
          <circle
            key={`node-${index}`}
            cx={pos.x}
            cy={pos.y}
            r={4.2}
            fill="currentColor"
          />
        ))}

        {/* 叶结果 */}
        {Array.from(positions.entries()).map(([node, pos], index) =>
          !node.children?.length && node.outcome ? (
            <text
              key={`outcome-${index}`}
              x={pos.x + 18}
              y={pos.y + 5}
              fontSize={14}
              fontWeight={600}
              fill="var(--primary, #b0501e)"
            >
              {node.outcome}
            </text>
          ) : null,
        )}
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
