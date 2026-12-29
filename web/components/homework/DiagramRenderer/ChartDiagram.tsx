'use client'
/**
 * ChartDiagram —— Chart.js 图表（可视化循环 chartjs 产物，2026-11-10 接入）。
 *
 * 上游 visualize 循环产出标准 Chart.js 配置 JSON（chartjs 校验器已把关：
 * 无函数/无注释/无单引号/无尾逗号），这里 chart.js/auto 动态导入渲染——
 * 容错解析（单引号/尾逗号/裸键名）与上游桌面 ChartJsRenderer 同款。
 * 图表本体是白底画布：宿主容器负责底色（暗舞台给白卡）。
 */

import { useEffect, useRef, useState } from 'react'
import ChartGuide from '@/components/visualize/ChartGuide'
import type { Chart as GuideChart } from 'chart.js'
import type { ChartSpec } from './types'

function stripCodeFence(source: string): string {
  const trimmed = source.trim()
  const fenced = trimmed.match(/^```(?:json|javascript|js)?\s*([\s\S]*?)\s*```$/i)
  return fenced ? fenced[1].trim() : trimmed
}

function parseChartConfig(source: string): unknown {
  const raw = stripCodeFence(source)
  try {
    return JSON.parse(raw)
  } catch {
    const jsonish = raw
      .replace(/([{,]\s*)([A-Za-z_$][\w$]*)\s*:/g, '$1"$2":')
      .replace(/'([^'\\]*(?:\\.[^'\\]*)*)'/g, (_m, value: string) =>
        JSON.stringify(value.replace(/\\'/g, "'")),
      )
      .replace(/,\s*([}\]])/g, '$1')
    return JSON.parse(jsonish)
  }
}

export function ChartDiagram({ spec }: { spec: ChartSpec }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const chartRef = useRef<{ destroy: () => void } | null>(null)
  const [guide, setGuide] = useState<GuideChart | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false

    async function render() {
      if (!canvasRef.current) return
      try {
        const ChartModule = await import('chart.js/auto')
        const Chart = ChartModule.default
        if (chartRef.current) {
          chartRef.current.destroy()
          chartRef.current = null
        }
        const parsedConfig = parseChartConfig(
          typeof spec.config === 'string' ? spec.config : JSON.stringify(spec.config),
        ) as import("chart.js").ChartConfiguration
        if (cancelled) return
        const instance = new Chart(canvasRef.current, parsedConfig)
        chartRef.current = instance
        setGuide(instance)
      } catch (e) {
        if (!cancelled) setError(String((e as Error).message || e).slice(0, 160))
      }
    }
    void render()
    return () => {
      cancelled = true
      if (chartRef.current) {
        chartRef.current.destroy()
        chartRef.current = null
      }
    }
  }, [spec])

  return (
    <figure className="k12-diagram" data-diagram="chartjs" role="group" aria-label={spec.title || '数据图表'}>
      {spec.title ? <figcaption className="k12-diagram__title">{spec.title}</figcaption> : null}
      {error ? (
        <p className="k12-tutor__processempty" style={{ color: 'var(--k12-danger)' }}>图表渲染失败：{error}</p>
      ) : (
        <div style={{ position: "relative" }}><canvas ref={canvasRef} className="k12-diagram__canvas" style={{ width: '100%', display: 'block' }} /></div>
      )}
      {!error && guide && <ChartGuide key={guide.id} chart={guide}/>}
      {spec.caption ? <figcaption className="k12-diagram__caption">{spec.caption}</figcaption> : null}
    </figure>
  )
}
