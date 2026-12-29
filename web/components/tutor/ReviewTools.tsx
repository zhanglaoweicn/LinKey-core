'use client'
import { useEffect, useState } from 'react'
import { reviewOrder } from './learningPath'
import { usePrefs } from '@/components/tutor/CoachPreferences'
import Link from 'next/link'
import { useTutorProfile } from './TutorProfileProvider'
import { useLinkedNotes, noteHref } from './StudyLinks'
import { localDay, review } from './reviewSchedule'
import type { Note } from './NotebookCapture'
import { fetchTutorProfile } from '@/lib/tutor-study-api'

export function ReviewButtons({
  note: n,
  profile,
  save,
  disabled,
}: {
  note: Note
  profile: string
  save: (n: Note) => void
  disabled?: boolean
}) {
  const [busy, set] = useState(false)
  const [msg, say] = useState('')
  const last = n.reviews?.at(-1)
  async function rate(r: 'again' | 'ok' | 'easy') {
    if (busy) return
    set(true)
    try {
      const data = await fetchTutorProfile(profile).catch(() => null)
      const next = review(n, r, data?.weak_knowledge_points || [])
      save(next)
      say(data ? '' : '暂时按常规间隔安排复习。')
    } finally {
      set(false)
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {!n.repeat || n.done ? (
        <button
          className="lt-btn lt-btn-soft"
          disabled={disabled}
          onClick={() =>
            save({ ...n, done: !n.done, completedOn: n.done ? undefined : localDay() })
          }
        >
          {n.done ? '撤销复习' : '完成复习'}
        </button>
      ) : (
        <>
          <span>
            {n.reason || '首次学习'} · 已练 {n.reviews?.length || 0} 次
          </span>
          {(['again', 'ok', 'easy'] as const).map((r, i) => (
            <button
              key={r}
              className="lt-btn lt-btn-soft"
              disabled={busy || disabled}
              onClick={() => void rate(r)}
            >
              {['再练', '记住了', '很熟练'][i]}
            </button>
          ))}
          {last && !last.quiz && (
            <button
              disabled={busy || disabled}
              onClick={() => {
                say('')
                save({
                  ...n,
                  step: last.step,
                  due: last.due,
                  reason: last.reason,
                  reviews: n.reviews?.slice(0, -1),
                })
              }}
            >
              撤销上次
            </button>
          )}
          {last && n.due && <Link className="lt-link" href={'/tutor/calendar?date=' + n.due}>
            下次复习 {n.due} · 去日历查看
          </Link>}
          <span role="status">{busy ? '读取学情…' : msg}</span>
        </>
      )}
    </div>
  )
}
export function useTodayReviews() {
  const { activeProfile, loading } = useTutorProfile()
  const notes = useLinkedNotes(activeProfile.id)
  const prefs = usePrefs(activeProfile.id)
  const missed = (note: Note) => Number(!!prefs.remember && note.tests?.at(-1)?.correct === false)
  const [day, set] = useState('')
  useEffect(() => {
    set(localDay())
    const id = setInterval(() => set(localDay()), 60000)
    return () => clearInterval(id)
  }, [])
  const pending = notes
    .filter(n => n.due && n.due <= day && !n.done)
    .sort((a, b) => reviewOrder(b, !!prefs.remember) - reviewOrder(a, !!prefs.remember) || a.due.localeCompare(b.due))
  const finished = notes.filter(
    n => n.reviews?.some(r => r.date === day) || (n.done && (n.completedOn || n.due) === day)
  ).length
  return { pending, finished, day, prefs, missed, loading }
}

export function TodayReviews({ compact = false }: { compact?: boolean }) {
  const { pending, finished, day, prefs, missed, loading } = useTodayReviews()
  if (loading || !day || (!pending.length && !finished)) return null
  const first = pending[0]
  return (
    <section className="lt-card my-3 p-3 text-sm">
      <Link className="font-bold" href={'/tutor/calendar?date=' + (first?.due || day)}>
        笔记待复习 {pending.length} · 今日已练 {finished} →
      </Link>
      {pending.slice(0, compact ? 1 : 3).map(n => (
        <Link key={n.id} className="mt-2 block truncate" href={noteHref(n.id)}>
          {n.due < day ? '逾期' : '今天'} · {(n.body || n.quote).slice(0, 60)}
        </Link>
      ))}
      {compact && (
        <p className="mt-2">
          {prefs.target && <strong className="block break-all">目标 · {prefs.target}</strong>}
          {first && missed(first) ? '上次这条答错了，先来巩固。' : ''}
          {first
            ? prefs.style === '先做题'
              ? '先做一道智能自测，再看解析。'
              : prefs.style === '先看例子'
                ? '先看教材例题，再独立做一遍。'
                : '先合上资料，试着用自己的话讲一遍，再对照笔记。'
            : '今天没有待复习的笔记。'}
          <Link className="block underline" href="/tutor/calendar?panel=coach">
            伙伴记忆与提醒
          </Link>
        </p>
      )}
    </section>
  )
}
