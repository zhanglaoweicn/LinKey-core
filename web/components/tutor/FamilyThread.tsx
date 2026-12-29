'use client'
import { useRef, useState } from 'react'
import { addReadingAnnotation, type ReadingDetail } from '@/lib/tutor-study-api'
export type Mark = ReadingDetail['annotations'][number]
export type Box = number[]
export const isAsk = (a: Mark) =>
  !a.source_anchor?.startsWith('personal:') &&
  !isEvent(a) &&
  (a.note === '问家长' || a.note?.startsWith('问家长 · '))
export const isEvent = (a: Mark) => a.source_anchor?.startsWith('family:event:')
export function boxOf(a: Pick<Mark, 'source_anchor'>) {
  if (!a?.source_anchor?.startsWith('family:box:')) return
  const b = a.source_anchor.slice(11).split(',').map(Number)
  if (b.length === 4 && b.every(x => x >= 0 && x <= 1)) return b
}
export function eventsFor(a: Mark, all: Mark[]) {
  return all
    .filter(x => x.source_anchor?.startsWith('family:event:' + a.annotation_id + ':'))
    .sort((l, r) => l.created_at - r.created_at)
}
const lastAction = (events: Mark[]) => events[events.length - 1]?.source_anchor?.split(':').pop()
export function needsAction(events: Mark[], parent: boolean) {
  const action = lastAction(events)
  return parent ? !action || action === 'again' : action === 'reply' || action === 'done'
}
export function stateOf(events: Mark[]) {
  switch (lastAction(events)) {
    case 'again':
      return '还没听懂 · 等家长回复'
    case 'done':
      return '家长已标记解决 · 等孩子确认'
    case 'yes':
      return '孩子已听懂'
    case 'reply':
      return '家长已回复'
    default:
      return '等家长回复'
  }
}
export function Area({ box }: { box?: Box }) {
  if (!box) return null
  return (
    <span
      aria-label="圈选的题目"
      className="absolute pointer-events-none rounded-lg border-[3px] border-orange-600 bg-orange-300/15"
      style={{
        left: box[0] * 100 + '%',
        top: box[1] * 100 + '%',
        width: box[2] * 100 + '%',
        height: box[3] * 100 + '%',
      }}
    />
  )
}
export function Picker({
  src,
  alt,
  zoom,
  active,
  box,
  change,
}: {
  src: string
  alt: string
  zoom: boolean
  active: boolean
  box?: Box
  change: (b?: Box) => void
}) {
  const start = useRef<number[] | null>(null)
  const [tmp, set] = useState<Box>()
  function point(e: React.PointerEvent<HTMLDivElement>) {
    const r = e.currentTarget.getBoundingClientRect()
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map(x =>
      Math.min(1, Math.max(0, x))
    )
  }
  function rect(e: React.PointerEvent<HTMLDivElement>) {
    const [x, y] = point(e),
      [a, b] = start.current!
    return [Math.min(x, a), Math.min(y, b), Math.abs(x - a), Math.abs(y - b)].map(
      n => +n.toFixed(5)
    )
  }
  return (
    <div
      className={'relative ' + (zoom ? 'w-[175%]' : 'w-full')}
      style={active ? { touchAction: 'none', cursor: 'crosshair' } : {}}
      onPointerDown={e => {
        if (!active || e.button !== 0) return
        e.currentTarget.setPointerCapture(e.pointerId)
        start.current = point(e)
      }}
      onPointerMove={e => {
        if (start.current) set(rect(e))
      }}
      onPointerCancel={() => {
        start.current = null
        set(undefined)
      }}
      onPointerUp={e => {
        if (!start.current) return
        const b = rect(e)
        start.current = null
        set(undefined)
        if (b[2] > 0.01 && b[3] > 0.008) change(b)
      }}
    >
      <img src={src} alt={alt} draggable={false} className="block w-full select-none" />
      <Area box={tmp || box} />
    </div>
  )
}
export function Conversation({
  owner,
  id,
  ask,
  events,
  parent,
  update,
}: {
  owner: string
  id: string
  ask: Mark
  events: Mark[]
  parent: boolean
  update: (e: Mark) => void
}) {
  const [busy, wait] = useState(false),
    [error, fail] = useState(''),
    [draft, edit] = useState('')
  const lock = useRef(false)
  const action = lastAction(events)
  async function send(kind: string, note: string) {
    if (lock.current || !note.trim()) return
    lock.current = true
    wait(true)
    fail('')
    try {
      const { annotation } = await addReadingAnnotation(id, {
        child_id: owner,
        locator: ask.locator,
        source_anchor: 'family:event:' + ask.annotation_id + ':' + kind,
        note: note.trim(),
      })
      update(annotation)
      edit('')
    } catch {
      fail('没有保存成功，请再点一次。')
    } finally {
      lock.current = false
      wait(false)
    }
  }
  return (
    <section className="rounded-xl border border-blue-200 bg-white p-3 text-sm leading-6">
      <strong role="status" className="text-blue-900">
        {stateOf(events)}
      </strong>
      <div
        className="max-h-32 overflow-y-auto break-words"
        ref={node => {
          if (node) node.scrollTop = node.scrollHeight
        }}
      >
        {events.map(e => (
          <p key={e.annotation_id}>
            {['yes', 'again'].includes(e.source_anchor!.split(':').pop()!) ? '孩子' : '家长'} ·{' '}
            {e.note}
          </p>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
      <fieldset disabled={busy} className="flex flex-wrap gap-2 mt-2">
        {parent
          ? action !== 'yes' && (
              <>
                {['一起读题，找出要算什么', '试着画张图', '我们一起讲一遍'].map(t => (
                  <button
                    className="lt-btn lt-btn-soft"
                    key={t}
                    disabled={!!draft.trim()}
                    onClick={() => send('reply', t)}
                  >
                    {t}
                  </button>
                ))}
                <details className="w-full">
                  <summary className="cursor-pointer">自己写回复</summary>
                  <textarea
                    aria-label="给孩子的回复"
                    maxLength={500}
                    className="lt-input w-full"
                    value={draft}
                    onChange={e => edit(e.target.value)}
                  />
                  <button
                    disabled={!draft.trim()}
                    className="lt-btn lt-btn-primary"
                    onClick={() => send('reply', draft)}
                  >
                    发送回复
                  </button>
                </details>
                {action !== 'done' && (
                  <button
                    className="lt-btn lt-btn-primary"
                    disabled={!!draft.trim()}
                    onClick={() => send('done', '已讲解，请确认听懂了吗？')}
                  >
                    标记已解决
                  </button>
                )}
              </>
            )
          : action &&
            action !== 'again' && (
              <>
                {action !== 'yes' && (
                  <button className="lt-btn lt-btn-primary" onClick={() => send('yes', '我听懂了')}>
                    我听懂了
                  </button>
                )}
                <button
                  className="lt-btn lt-btn-soft"
                  onClick={() => send('again', '还没听懂，请再讲一次')}
                >
                  {action === 'yes' ? '再问一次' : '还没听懂，继续问'}
                </button>
              </>
            )}
      </fieldset>
    </section>
  )
}
