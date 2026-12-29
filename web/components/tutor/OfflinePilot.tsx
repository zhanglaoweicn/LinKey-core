'use client'

import { useEffect, useState } from 'react'
import MiniLessons from './MiniLessons'
import Link from 'next/link'
import { apiFetch } from '@/shared/api/client'
import { getActiveChildId } from '@/lib/tutor-profile-api'
import { activeWorkspaceId } from '@/lib/workspace-scope'

const owner = () => JSON.stringify([activeWorkspaceId(), getActiveChildId()])
type Pilot = {
  schema: number
  review: string
  sha256: string
  card_id: string
  title: string
  objective: string
  grade: string
  chapter: string
}

export default function OfflinePilot({
  cardId,
  manager = false,
}: {
  cardId?: string
  manager?: boolean
}) {
  type Cache = Record<string, { size: number; valid: boolean }>
  const [cache, update] = useState<Cache>({})
  const [expanded, expand] = useState(false)
  const [busy, lock] = useState(false)
  const [message, notify] = useState('')
  useEffect(() => {
    if (!expanded) return
    const close = (e: KeyboardEvent) => {
      if (e.key === 'Escape') expand(false)
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [expanded])
  async function manage(id: string, action: 'export' | 'clear' | 'import', file?: File) {
    if (busy) return
    lock(true)
    notify('')
    try {
      if (action === 'import' && (!file || file.size > 2097152)) throw Error()
      const exporting = action === 'export'
      const r = await apiFetch(
        '/api/offline-pilot/' + (exporting ? 'package/' : 'cache/') + encodeURIComponent(id),
        exporting
          ? {}
          : file
            ? { method: 'POST', body: file, headers: { 'Content-Type': 'application/zip' } }
            : { method: 'DELETE' }
      )
      if (!r.ok) throw Error()
      if (exporting) {
        const a = document.createElement('a')
        a.href = URL.createObjectURL(await r.blob())
        a.download = id + '.linkey.zip'
        a.click()
        setTimeout(() => URL.revokeObjectURL(a.href), 10000)
        notify('已请求保存离线包')
      } else {
        update((await r.json()).cache)
        notify(file ? '已校验并导入' : '缓存已清除，内置实验仍可使用')
      }
    } catch {
      notify(
        action === 'import'
          ? '导入失败，请选择对应的本版原始离线包（不超过 2 MB）'
          : '操作失败，请检查本地存储'
      )
    } finally {
      lock(false)
    }
  }
  const [phase, phaseTo] = useState<'loading' | 'ready' | 'failed'>('loading')
  const [retry, reload] = useState(0)
  const [items, setItems] = useState<Pilot[]>([])
  const [active, setActive] = useState<{ item: Pilot; scope: string } | null>(null)
  const [html, setHtml] = useState('')
  const [error, setError] = useState(false)
  useEffect(() => {
    const ctrl = new AbortController()
    phaseTo('loading')
    void apiFetch('/api/offline-pilot', { signal: ctrl.signal })
      .then(r => {
        if (r.ok === false) throw Error()
        return r.json()
      })
      .then(data => {
        if (ctrl.signal.aborted) return
        if (!Array.isArray(data?.items)) throw Error()
        phaseTo('ready')
        if (!ctrl.signal.aborted) update(data.cache || {})
        if (!ctrl.signal.aborted && Array.isArray(data.items))
          setItems(
            data.items.filter(
              (x: Pilot) =>
                x?.schema === 2 &&
                ['pilot', 'approved'].includes(x.review) &&
                /^[a-f0-9]{64}$/.test(x.sha256)
            )
          )
      })
      .catch(() => {
        if (!ctrl.signal.aborted) phaseTo('failed')
      })
    return () => ctrl.abort()
  }, [retry])
  useEffect(() => {
    if (!active) return
    const ctrl = new AbortController()
    const timer = setInterval(() => {
      if (owner() !== active.scope) {
        setActive(null)
        setHtml('')
        expand(false)
        notify('')
        reload(i => i + 1)
      }
    }, 250)
    void apiFetch('/api/offline-pilot/' + encodeURIComponent(active.item.card_id), {
      signal: ctrl.signal,
    })
      .then(async r => {
        if (!r.ok) throw Error()
        return r.json()
      })
      .then(data => {
        if (!ctrl.signal.aborted && active.scope === owner()) {
          if (typeof data.html !== 'string' || !data.html) throw Error()
          if (data.sha256 !== active.item.sha256) throw Error()
          setHtml(data.html)
        }
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setError(true)
      })
    return () => {
      ctrl.abort()
      clearInterval(timer)
    }
  }, [active])
  const matches = items.filter(x => cardId === undefined || x.card_id === cardId)
  function open(item: Pilot) {
    setHtml('')
    setError(false)
    setActive({ item, scope: owner() })
  }
  const study = manager ? (
    <MiniLessons
      onLab={id => {
        const item = items.find(x => x.card_id === id)
        if (item) {
          open(item)
          notify('')
        } else notify('对应实验暂不可用，可继续阅读和答题。')
        requestAnimationFrame(() =>
          document.getElementById('pilot-lab')?.scrollIntoView({ block: 'start' })
        )
      }}
    />
  ) : null
  if (!matches.length)
    return (
      <>
        {study}
        {(manager || phase === 'failed') && (
          <div id="pilot-lab" role="status" className="lt-card p-4">
            {phase === 'loading' ? (
              '正在读取内置实验…'
            ) : (
              <>
                实验目录暂不可用。
                <button className="lt-link" onClick={() => reload(i => i + 1)}>
                  重新加载
                </button>
              </>
            )}
          </div>
        )}
      </>
    )
  return (
    <>
      {study}
      <section id={manager ? 'pilot-lab' : undefined} className="lt-card p-4" aria-label="离线探究">
        <p className="lt-eyebrow">离线探究 · 试学版</p>
        <div className="mt-2 flex flex-wrap gap-2">
          {matches.map(item => (
            <button
              key={item.card_id}
              type="button"
              className="lt-btn lt-btn-soft lt-btn-sm"
              aria-pressed={active?.item.card_id === item.card_id}
              onClick={() => open(item)}
            >
              {item.title}
            </button>
          ))}
        </div>
        {manager && (
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer">
              管理离线包 · 已缓存{' '}
              {(Object.values(cache).reduce((a, b) => a + b.size, 0) / 1024).toFixed(1)} KB
            </summary>
            <p className="my-2">内置实验无需密钥。仅支持本版原始离线包，清理缓存会保留学习记录。</p>
            {items.map(x => (
              <div key={x.card_id} className="flex flex-wrap items-center gap-3 border-t py-2">
                <b>{x.title}</b>
                {cache[x.card_id]
                  ? cache[x.card_id].valid
                    ? '已校验'
                    : '损坏，使用内置版'
                  : '内置'}
                <button
                  className="lt-link"
                  disabled={busy}
                  onClick={() => manage(x.card_id, 'export')}
                >
                  导出
                </button>
                <label className="lt-link cursor-pointer focus-within:underline">
                  {cache[x.card_id] ? '重新导入' : '导入'}
                  <input
                    className="sr-only"
                    type="file"
                    disabled={busy}
                    accept=".zip"
                    aria-label={'导入' + x.title}
                    onChange={e => {
                      const f = e.target.files?.[0]
                      e.target.value = ''
                      if (f) void manage(x.card_id, 'import', f)
                    }}
                  />
                </label>
                {cache[x.card_id] && (
                  <button
                    className="lt-link"
                    disabled={busy}
                    onClick={() => manage(x.card_id, 'clear')}
                  >
                    清除缓存
                  </button>
                )}
              </div>
            ))}
          </details>
        )}
        {manager && <p role="status">{busy ? '处理中…' : message}</p>}
        {active && matches.includes(active.item) && (
          <div className={expanded ? 'fixed inset-0 z-[120] bg-white p-3 overflow-auto' : 'mt-3'}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span>
                {active.item.grade} · {active.item.chapter}
              </span>
              {!cardId && (
                <Link href={'/tutor/kp/' + active.item.card_id} className="lt-link">
                  查看知识点
                </Link>
              )}
              <button type="button" className="lt-link" onClick={() => expand(!expanded)}>
                {expanded ? '退出大屏' : '大屏实验'}
              </button>
              <button
                type="button"
                className="lt-link"
                onClick={() => {
                  expand(false)
                  setActive(null)
                }}
              >
                结束试学
              </button>
            </div>
            {error ? (
              <p role="alert">
                本地资源暂不可用，仍可使用其他学习内容。
                <button className="lt-link" onClick={() => open(active.item)}>
                  重试实验
                </button>
              </p>
            ) : html ? (
              <iframe
                className="mt-2 w-full rounded-xl border-0"
                style={{ height: expanded ? 'calc(100dvh - 68px)' : 'min(76vh,860px)' }}
                allowFullScreen
                sandbox="allow-scripts"
                referrerPolicy="no-referrer"
                srcDoc={html}
                title={active.item.title}
              />
            ) : (
              <p role="status">正在打开本地实验…</p>
            )}
            {manager && html && (
              <button
                className="lt-link mt-2"
                onClick={() => {
                  expand(false)
                  document
                    .querySelector('[aria-label="物理微课"]')
                    ?.scrollIntoView({ block: 'start' })
                }}
              >
                返回微课继续检测
              </button>
            )}
          </div>
        )}
      </section>
    </>
  )
}
