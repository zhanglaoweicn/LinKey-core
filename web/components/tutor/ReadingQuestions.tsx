'use client'

import { useEffect, useRef, useState } from 'react'
import { familyMode } from './FamilyPreference'
import { useTutorProfile } from './TutorProfileProvider'
import { useFeatureFlags } from '@/hooks/useFeatureFlags'
import { readingFamilyInbox, readReadingUnit, type ReadingDetail } from '@/lib/tutor-study-api'

import {
  needsAction,
  Area,
  isAsk,
  Conversation,
  boxOf,
  eventsFor,
  stateOf,
  type Mark,
} from './FamilyThread'
type Question = ReadingDetail['annotations'][number] & {
  id: string
  title: string
  location: string
  events: Mark[]
  ordinal: number
}

function Original({
  owner,
  question: q,
  parent,
  update,
  close,
  home,
}: {
  owner: string
  question: Question
  parent: boolean
  update: (e: Mark) => void
  close: () => void
  home: boolean
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [unit, setUnit] = useState<Awaited<ReturnType<typeof readReadingUnit>>>()
  const [failed, setFailed] = useState(false)
  const [zoom, setZoom] = useState(false)
  const page = useRef<HTMLImageElement>(null)
  const anchor = q.source_anchor
  useEffect(() => {
    const img = page.current,
      b = boxOf({ source_anchor: anchor })
    if (!img || !b) return
    const panel = img.parentElement!.parentElement!
    panel.scrollTop = img.height * b[1] - 40
    panel.scrollLeft = img.width * b[0] - 40
  }, [zoom, anchor])
  useEffect(() => {
    dialog.current?.showModal()
    let live = true
    readReadingUnit(q.id, q.locator, owner)
      .then(result => {
        if (live && result.locator === q.locator) setUnit(result)
        else if (live) setFailed(true)
      })
      .catch(() => {
        if (live) setFailed(true)
      })
    return () => {
      live = false
    }
  }, [owner, q])
  return (
    <dialog
      ref={dialog}
      onClose={close}
      aria-label="孩子标记的原文"
      className="m-auto w-[920px] max-w-[94vw] rounded-2xl p-0 backdrop:bg-black/40"
    >
      <header className="p-4 bg-blue-50">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <strong className="break-all">
            {q.title} · {q.location} · 第 {q.ordinal} 个问题
          </strong>
          <button className="lt-btn lt-btn-primary" onClick={() => dialog.current?.close()}>
            {home ? '返回首页' : '返回问题列表'}
          </button>
        </div>
        <p className="mt-2 text-blue-900 break-words">
          孩子标记了这{q.location.slice(-1)} · {q.note}
        </p>
        {q.quote && (
          <blockquote className="max-h-24 overflow-auto break-words">
            <mark>{q.quote}</mark>
          </blockquote>
        )}
        {unit?.page_image && (
          <button className="lt-btn lt-btn-soft" onClick={() => setZoom(!zoom)}>
            {zoom ? '适应宽度' : '放大原页'}
          </button>
        )}
      </header>
      <div className="max-h-[43vh] overflow-auto p-3" tabIndex={0}>
        {failed ? (
          '原文暂时打不开，请返回刷新问题列表。'
        ) : !unit ? (
          '正在打开原文…'
        ) : unit.page_image ? (
          <div className={'relative ' + (zoom ? 'w-[175%]' : 'w-full')}>
            <img
              ref={page}
              onLoad={e => {
                const b = boxOf(q)
                if (b) {
                  const panel = e.currentTarget.parentElement!.parentElement!
                  panel.scrollTop = e.currentTarget.height * b[1] - 40
                  panel.scrollLeft = e.currentTarget.width * b[0] - 40
                }
              }}
              src={unit.page_image}
              alt={q.location + '原文'}
              className="block w-full"
            />
            <Area box={boxOf(q)} />
          </div>
        ) : (
          <div className="whitespace-pre-wrap break-words text-base leading-8">
            {unit.text || '本页没有可显示的文字。'}
            {unit.truncated && '（仅显示部分原文）'}
          </div>
        )}
      </div>
      <Conversation
        owner={owner}
        id={q.id}
        ask={q}
        events={q.events}
        parent={parent}
        update={update}
      />
    </dialog>
  )
}

export default function ReadingQuestions(props: {
  owner: string
  name: string
  parent?: boolean
  home?: boolean
}) {
  const { activeProfile, loading } = useTutorProfile()
  if (loading || activeProfile.id !== props.owner || familyMode(activeProfile) === 'hidden')
    return null
  return <Inbox key={props.owner} {...props} />
}

function Inbox({
  owner,
  name,
  parent = true,
  home = false,
}: {
  owner: string
  name: string
  parent?: boolean
  home?: boolean
}) {
  const { tutorReadingCenter: enabled } = useFeatureFlags()
  const [rows, setRows] = useState<Question[]>([])
  const [selected, select] = useState<Question>()
  const [status, setStatus] = useState('')
  const [hidden, hide] = useState('')
  const key = 'family-notice:' + owner
  useEffect(() => {
    try {
      hide(localStorage.getItem(key) || '')
    } catch {}
    const refresh = () => reload(n => n + 1)
    window.addEventListener('focus', refresh)
    return () => window.removeEventListener('focus', refresh)
  }, [key])
  const [revision, reload] = useState(0)
  useEffect(() => {
    if (!enabled) return
    let live = true
    setStatus('正在查看孩子的标记…')
    void (async () => {
      const { books, incomplete } = await readingFamilyInbox(owner)
      const items: Question[] = []
      for (const material of books) {
        const numbers = new Map<number, number>()
        for (const a of material.annotations) {
          if (!isAsk(a)) continue
          const ordinal = (numbers.get(a.locator) || 0) + 1
          numbers.set(a.locator, ordinal)
          items.push({
            ordinal,
            ...a,
            events: eventsFor(a, material.annotations),
            id: material.material_id,
            title: material.filename,
            location:
              '第 ' +
              a.locator +
              ' ' +
              (material.unit === 'page' ? '页' : material.unit === 'chapter' ? '章' : '节'),
          })
        }
      }
      if (live) {
        const latest = (q: Question) => q.events[q.events.length - 1]?.created_at ?? q.created_at
        setRows(items.sort((a, b) => latest(b) - latest(a)))
        setStatus(incomplete ? '部分资料暂时打不开，请刷新。' : '')
      }
    })().catch(() => {
      if (live) setStatus('问题暂时打不开，请刷新。')
    })
    return () => {
      live = false
    }
  }, [enabled, owner, revision])
  const pending = rows.filter(q => needsAction(q.events, parent))
  const signature = pending
    .map(q => q.events[q.events.length - 1]?.annotation_id || q.annotation_id)
    .sort()
    .join(',')
  if (
    !enabled ||

    (home && !selected && (!pending.length || signature === hidden))
  )
    return null
  const desktopRows = home
    ? pending
    : [...pending, ...rows.filter(q => !needsAction(q.events, parent))]
  return (
    <section
      aria-label={home ? '家长回复提醒' : '阅读提问'}
      className={
        home
          ? 'rounded-2xl border-2 border-blue-300 bg-blue-50 p-3'
          : 'mt-4 rounded-xl border border-blue-200 bg-blue-50 p-4'
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold" role="status">
          {home
            ? '家长回复了你 · ' + pending.length + ' 个问题'
            : parent
              ? name + '的阅读提问（' + rows.length + '）'
              : '我的提问和家长回复（' + rows.length + '）'}
        </h2>
        {home ? (
          <button
            className="lt-btn lt-btn-soft"
            onClick={() => {
              hide(signature)
              try {
                localStorage.setItem(key, signature)
              } catch {}
            }}
          >
            稍后去阅读中心看
          </button>
        ) : (
          <button className="lt-btn lt-btn-soft" onClick={() => reload(n => n + 1)}>
            刷新问题
          </button>
        )}
      </div>
      {parent && pending.length > 0 && (
        <button
          className="my-2 w-full rounded-xl bg-orange-700 p-3 text-left text-base font-bold text-white"
          onClick={() => select(pending[0])}
        >
          {pending.length} 个问题等你回复 · 查看最近的提问 →
        </button>
      )}
      {!home && (
        <p role="status">
          {status || (!rows.length && (parent?'孩子读书时点「问家长」，这里就能看到原文。':'还没有提问。需要帮助时可以在原文里点「问家长」。'))}
        </p>
      )}
      <div
        className={home ? 'grid gap-2 max-h-36 overflow-auto' : 'grid gap-2 max-h-64 overflow-auto'}
      >
        {desktopRows.map(q => (
          <button
            key={q.id + q.annotation_id}
            onClick={() => select(q)}
            className={
              'flex flex-wrap justify-between gap-2 rounded-xl bg-white p-3 text-left hover:bg-blue-100 ' +
              (parent && needsAction(q.events, true) ? 'border-l-4 border-orange-600' : '')
            }
          >
            <span className="break-all">
              {q.title} · {q.location} · 第 {q.ordinal} 个问题　{q.note}{' '}
              {boxOf(q) ? '（已圈题）' : ''}
            </span>
            <strong className="text-blue-800">
              {home ? '看原题和回复 →' : stateOf(q.events) + ' · 看原题和对话 →'}
            </strong>
          </button>
        ))}
      </div>
      {selected && (
        <Original
          home={home}
          parent={parent}
          update={e => {
            const next = { ...selected, events: [...selected.events, e] }
            select(next)
            setRows(prev => prev.map(q => (q.annotation_id === selected.annotation_id ? next : q)))
          }}
          owner={owner}
          question={selected}
          close={() => select(undefined)}
        />
      )}
    </section>
  )
}
