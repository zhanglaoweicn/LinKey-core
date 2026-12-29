'use client'

import React, { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  executeGeoGebraCommands,
  type GeoGebraCommandAPI,
  type GeoGebraCommandFailure,
} from '@/lib/geogebra-commands'

interface GeogebraProps {
  script?: string
  /** A board the learner works on: GeoGebra's toolbar and input bar shown,
   *  labels draggable. Off for figures the tutor drew to be looked at. */
  editable?: boolean
  payload?: GeogebraPayload
  title?: string
  className?: string
  width?: number
  height?: number
  perspective?: string
  /** 命令执行失败后，把失败命令 + 用户补充的错误文本交回上层重跑。 */
  onRetry?: (errorText: string) => void
}

export interface GeogebraPayload {
  app_name?: 'geometry' | 'graphing' | '3d' | 'classic' | string
  commands: string[]
  show_axes?: boolean
  show_grid?: boolean
  view?: {
    x_min: number
    x_max: number
    y_min: number
    y_max: number
  }
}

declare global {
  interface Window {
    GGBApplet?: new (
      params: Record<string, unknown>,
      html5: boolean
    ) => {
      inject: (containerId: string) => void
    }
  }
}

const GGB_SCRIPT_SRC = 'https://www.geogebra.org/apps/deployggb.js'

// Single in-flight loader shared by every Geogebra instance on the page.
// deployggb.js is ~MB and lives on geogebra.org's CDN; fetching it once and
// reusing window.GGBApplet keeps subsequent applets snappy.
let ggbLoader: Promise<void> | null = null

function loadGgbScript(): Promise<void> {
  if (typeof window === 'undefined') {
    return Promise.reject(new Error('window unavailable'))
  }
  if (window.GGBApplet) return Promise.resolve()
  if (ggbLoader) return ggbLoader

  ggbLoader = new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(`script[src="${GGB_SCRIPT_SRC}"]`)
    if (existing) {
      if (window.GGBApplet) {
        resolve()
        return
      }
      existing.addEventListener('load', () => resolve())
      existing.addEventListener('error', () => {
        ggbLoader = null
        reject(new Error('GeoGebra script failed to load'))
      })
      return
    }
    const script = document.createElement('script')
    script.src = GGB_SCRIPT_SRC
    script.async = true
    script.onload = () => resolve()
    script.onerror = () => {
      ggbLoader = null
      reject(new Error('GeoGebra script failed to load'))
    }
    document.head.appendChild(script)
  })

  return ggbLoader
}

// The agent emits one command per line and prefixes human-readable
// descriptions with `#`. evalCommand only takes one command at a time, so we
// strip comments + empty lines and feed the rest sequentially.
function parseGgbCommands(raw: string): string[] {
  return raw
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(line => line.length > 0 && !line.startsWith('#'))
}

let containerCounter = 0

const Geogebra: React.FC<GeogebraProps> = ({
  script = '',
  editable = false,
  payload,
  title,
  className = '',
  width = 760,
  height = 480,
  perspective = 'G',
  onRetry,
}) => {
  const { t } = useTranslation()
  const containerRef = useRef<HTMLDivElement | null>(null)
  const containerIdRef = useRef<string>(`ggb-${++containerCounter}-${Date.now().toString(36)}`)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [commandErrors, setCommandErrors] = useState<GeoGebraCommandFailure[]>([])
  const [retryOpen, setRetryOpen] = useState(false)
  const [retryText, setRetryText] = useState('')

  useEffect(() => {
    let cancelled = false
    setRetryOpen(false)
    setRetryText('')
    // Snapshot the ref now so the cleanup closure sees the same node React
    // mounted with, not whatever the ref points at after a later re-render.
    const containerAtMount = containerRef.current
    setLoading(true)
    setError(null)
    setCommandErrors([])

    async function mount() {
      try {
        await loadGgbScript()
        if (cancelled) return
        if (!window.GGBApplet) {
          throw new Error('GGBApplet global missing after script load')
        }

        const commands = payload?.commands?.length
          ? payload.commands.map(String).filter(command => command.trim())
          : parseGgbCommands(script)
        const container = containerRef.current
        if (!container) return
        container.id = containerIdRef.current
        container.innerHTML = ''

        const applet = new window.GGBApplet(
          {
            appName: payload?.app_name || 'geometry',
            width,
            height,
            perspective,
            preventFocus: true,
            // 生成的脚本可能含嵌入式 applet 不支持的命令(evalCommand 返回
            // "Unknown command"),关掉 applet 原生错误弹窗——逐条失败已在
            // appletOnLoad 里收集进 commandErrors,画布继续渲染其余对象。
            errorDialogsActive: false,
            showToolBar: editable,
            showAlgebraInput: editable,
            showMenuBar: false,
            showResetIcon: !editable,
            enableLabelDrags: editable,
            enableShiftDragZoom: true,
            useBrowserForJS: false,
            // The api passed in here lets us drive the applet
            // imperatively without going through a global. We feed each
            // command separately so one bad line doesn't abort the rest.
            appletOnLoad: (
              api: GeoGebraCommandAPI & {
                setAxesVisible?: (x: boolean, y: boolean) => void
                setGridVisible?: (visible: boolean) => void
                setCoordSystem?: (xMin: number, xMax: number, yMin: number, yMax: number) => void
                setPerspective?: (perspective: string) => void
              }
            ) => {
              if (cancelled) return
              // appName geometry ignores the constructor perspective and opens
              // Algebra + Graphics; enforce the requested layout after load so
              // the blank Algebra pane does not shrink the figure.
              if (perspective) api.setPerspective?.(perspective)
              if (payload?.show_axes !== undefined)
                api.setAxesVisible?.(payload.show_axes, payload.show_axes)
              if (payload?.show_grid !== undefined) api.setGridVisible?.(payload.show_grid)
              const view = payload?.view
              if (view && api.setCoordSystem) {
                api.setCoordSystem(view.x_min, view.x_max, view.y_min, view.y_max)
              }
              const failures = executeGeoGebraCommands(api, commands)
              for (const failure of failures) {
                console.warn('[ggb] command not applied', failure)
              }
              setLoading(false)
              if (!cancelled && failures.length > 0) {
                setCommandErrors(failures)
              }
            },
          },
          true
        )

        applet.inject(containerIdRef.current)
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : String(err))
          setLoading(false)
        }
      }
    }

    void mount()

    return () => {
      cancelled = true
      if (containerAtMount) {
        containerAtMount.innerHTML = ''
      }
    }
  }, [script, payload, width, height, editable, perspective])

  const constructionErrors = commandErrors.filter(error => error.kind === 'construction')
  const styleErrors = commandErrors.filter(error => error.kind === 'style')
  const failedCommandsText = commandErrors.map(failure => failure.command).join('\n')

  return (
    <div
      className={`my-4 overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] ${className}`}
    >
      {title ? (
        <div className="border-b border-[var(--border)] px-3 py-2 text-sm font-medium text-[var(--foreground)]">
          {title}
        </div>
      ) : null}
      {error ? (
        <div className="p-4 text-sm text-[var(--destructive,#dc2626)]">
          {t('Failed to load GeoGebra')}: {error}
        </div>
      ) : (
        <>
          {commandErrors.length > 0 ? (
            // 构造命令失败 = 图可能缺对象（例如线段端点当时还没定义），必须
            // 明确告诉学生；样式命令失败不影响图形正确性，折叠起来即可。
            <details
              role="alert"
              className="border-b border-[var(--border)] bg-[var(--destructive,#dc2626)]/5 px-3 py-2 text-[12px] leading-relaxed text-[var(--destructive,#dc2626)]"
            >
              <summary className="cursor-pointer select-none font-medium">
                {constructionErrors.length > 0
                  ? t("The diagram is incomplete; rely on the original figure above.")
                  : t('GeoGebra rejected {{count}} command(s)', {
                      count: styleErrors.length,
                    })}
                <span className="ml-1 font-normal opacity-80">
                  {constructionErrors.length > 0
                    ? `（${constructionErrors.length} 条命令未生效，详见下方）`
                    : '（图形已显示，未生效的样式命令见详情）'}
                </span>
              </summary>
              {constructionErrors.length > 0 ? (
                <div className="mt-1">
                  <p className="font-medium">图形命令</p>
                  <ul className="mt-0.5 list-inside list-disc">
                    {constructionErrors.map((failure, index) => (
                      <li
                        key={`construction-${index}-${failure.command}`}
                        className="truncate font-mono text-[11px]"
                      >
                        {failure.command}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {styleErrors.length > 0 ? (
                <div className="mt-1">
                  <p className="font-medium">样式命令（不影响图形正确性）</p>
                  <ul className="mt-0.5 list-inside list-disc">
                    {styleErrors.map((failure, index) => (
                      <li
                        key={`style-${index}-${failure.command}`}
                        className="truncate font-mono text-[11px]"
                      >
                        {failure.command}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {onRetry ? (
                <div className="mt-2 border-t border-[var(--destructive,#dc2626)]/20 pt-2">
                  {!retryOpen ? (
                    <button
                      type="button"
                      onClick={() => {
                        setRetryText(failedCommandsText)
                        setRetryOpen(true)
                      }}
                      className="rounded-md border border-current px-2 py-1 text-[11px] font-medium hover:bg-[var(--destructive,#dc2626)]/10"
                    >
                      让 AI 修正
                    </button>
                  ) : (
                    <div className="space-y-1.5">
                      <p className="text-[11px] opacity-80">
                        已预填未生效命令；也可以补充 GeoGebra 弹窗里的报错原文，AI 会一并修正。
                      </p>
                      <textarea
                        aria-label="GeoGebra 错误信息"
                        value={retryText}
                        onChange={(event) => setRetryText(event.target.value)}
                        rows={4}
                        className="w-full resize-y rounded-md border border-[var(--border)] bg-[var(--background)] p-2 font-mono text-[11px] text-[var(--foreground)]"
                      />
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          disabled={!retryText.trim()}
                          onClick={() => {
                            const feedback = retryText.trim()
                            setRetryOpen(false)
                            onRetry(feedback)
                          }}
                          className="rounded-md bg-[var(--primary)] px-2.5 py-1 text-[11px] font-medium text-[var(--primary-foreground)] disabled:opacity-50"
                        >
                          开始修正
                        </button>
                        <button
                          type="button"
                          onClick={() => setRetryOpen(false)}
                          className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[11px]"
                        >
                          取消
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              ) : null}
            </details>
          ) : null}
          <div className="relative" style={{ minHeight: height }}>
            {loading ? (
              <div className="absolute inset-0 flex items-center justify-center text-sm text-[var(--muted-foreground)]">
                {t('Loading GeoGebra...')}
              </div>
            ) : null}
            <div ref={containerRef} className="ggb-applet-container" />
          </div>
        </>
      )}
    </div>
  )
}

export default Geogebra
