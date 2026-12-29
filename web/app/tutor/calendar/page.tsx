'use client'
import { ReviewButtons } from '@/components/tutor/ReviewTools'
import { Daily } from '@/components/tutor/StudyEvidence'
import { CoachPreferences } from '@/components/tutor/CoachPreferences'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { Suspense, useEffect, useState } from 'react'
import { useTutorProfile } from '@/components/tutor/TutorProfileProvider'
import { notesFor, type Note } from '@/components/tutor/NotebookCapture'
import { Origin, noteHref } from '@/components/tutor/StudyLinks'
import { getPlan } from '@/lib/tutor-study-api'
import { useFeatureFlags } from '@/hooks/useFeatureFlags'

const pad = (n: number) => String(n).padStart(2, '0')
function day(d: Date) {
  return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate())
}
export default function Calendar() {
  const { activeProfile, loading } = useTutorProfile()
  return loading ? null : (
    <Suspense>
      <Month key={activeProfile.id} profile={activeProfile.id} />
    </Suspense>
  )
}
function Month({ profile }: { profile: string }) {
  const [date, pick] = useState('')
  const [notes, set] = useState<Note[]>([])
  const [error, warn] = useState('')
  const [status, update] = useState<Record<string, string>>({})
  const { tutorLearningPlan } = useFeatureFlags()
  const params = useSearchParams()
  const panel = params.get('panel')
  const q = params.get('date') || ''
  useEffect(() => {
    pick(/^\d{4}-\d\d-\d\d$/.test(q) && day(new Date(q + 'T12:00:00')) === q ? q : day(new Date()))
  }, [q])
  useEffect(() => {
    function refresh() {
      try {
        set(notesFor(profile).read())
        warn('')
      } catch {
        warn('无法读取本机笔记')
      }
    }
    refresh()
    window.addEventListener('storage', refresh)
    return () => window.removeEventListener('storage', refresh)
  }, [profile])
  const month = date.slice(0, 7)
  const historyRows = notes.flatMap(n =>
    (n.reviews || []).map((r, i) => ({
      ...n,
      id: n.id + '-' + i,
      original: n.id,
      due: r.date,
      done: true,
    }))
  )
  const entries = [...notes, ...historyRows].filter(n => n.due && n.due.startsWith(month + '-'))
  const ids = JSON.stringify(
    Array.from(new Set(entries.flatMap(n => (n.goal ? [n.goal.plan] : [])))).sort()
  )
  useEffect(() => {
    if (!tutorLearningPlan) return
    let live = true
    for (const id of JSON.parse(ids) as string[]) {
      getPlan(id, profile)
        .then(({ plan }) => {
          if (live)
            update(prev => ({
              ...prev,
              [id]: '目标已移除',
              ...Object.fromEntries(
                plan.objectives.map(o => [
                  id + '/' + o.id,
                  o.status === 'mastered'
                    ? '已掌握'
                    : o.status === 'skipped'
                      ? '已跳过'
                      : o.status === 'learning'
                        ? '学习中'
                        : '待学习',
                ])
              ),
            }))
        })
        .catch(() => {
          if (live) update(prev => ({ ...prev, [id]: '计划不可用' }))
        })
    }
    return () => {
      live = false
    }
  }, [ids, profile, tutorLearningPlan])
  if (!date) return null
  const [y, m] = date.split('-').map(Number)
  const offset = (new Date(y, m - 1, 1).getDay() + 6) % 7
  const count = new Date(y, m, 0).getDate()
  const agenda = entries.filter(n => n.due === date)
  const today = day(new Date())
  const overdue = notes
    .filter(n => n.due && n.due < today && !n.done)
    .sort((a, b) => a.due.localeCompare(b.due))
  return (
    <div className="h-full overflow-auto">
      <div className="lk-calendar lk-study mx-auto max-w-4xl space-y-4 p-5 pb-20">
        <header className="flex flex-wrap items-center gap-3">
          <h1 className="mr-auto text-2xl font-bold">学习日历</h1>
          <Link className="lt-btn lt-btn-soft" href="/tutor/notebook">
            笔记本
          </Link>
          <Link className="lt-btn lt-btn-primary" href={'/tutor/notebook?date=' + date}>
            ＋ 安排复习
          </Link>
        </header>
        <CoachPreferences profile={profile} expanded={panel === 'coach'} />
        <Daily profile={profile} expanded={panel === 'daily'} />
        <section className="lt-card space-y-3 p-4">
          <div className="flex flex-wrap items-center gap-3">
            <button
              aria-label="上个月"
              className="lt-btn lt-btn-soft"
              onClick={() => pick(day(new Date(y, m - 2, 1)))}
            >
              ‹
            </button>
            <strong>
              {y} 年 {m} 月
            </strong>
            <button
              aria-label="下个月"
              className="lt-btn lt-btn-soft"
              onClick={() => pick(day(new Date(y, m, 1)))}
            >
              ›
            </button>
            <button onClick={() => pick(today)}>今天</button>
            <span className="ml-auto text-sm">
              本月已复习 {entries.filter(n => n.done).length} / {entries.length}
            </span>
          </div>
          <div className="grid grid-cols-7 gap-1 text-center text-sm">
            {Array.from('一二三四五六日', v => (
              <span key={v}>{v}</span>
            ))}
            {Array.from({ length: count }, (_, i) => {
              const key = month + '-' + pad(i + 1)
              const items = entries.filter(n => n.due === key)
              const left = items.filter(n => !n.done).length
              return (
                <button
                  style={i === 0 ? { gridColumnStart: offset + 1 } : undefined}
                  aria-label={key}
                  aria-pressed={key === date}
                  key={key}
                  onClick={() => pick(key)}
                  className={
                    'min-h-16 rounded-xl border p-1 ' +
                    (date === key ? 'border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]' : 'border-slate-200')
                  }
                >
                  <span className={key === today ? 'font-bold underline' : ''}>{i + 1}</span>
                  {items.length > 0 && (
                    <small className="block">{left ? left + ' 待复习' : '✓ 已复习'}</small>
                  )}
                </button>
              )
            })}
          </div>
        </section>
        {overdue.length > 0 && (
          <button className="text-sm text-orange-700" onClick={() => pick(overdue[0].due)}>
            逾期 {overdue.length} 条 · 查看最早一日 →
          </button>
        )}
        <h2 className="font-bold">
          {date} · {agenda.length} 条复习
        </h2>
        {error && <p role="alert">{error}</p>}
        {!agenda.length && <p>这一天还没安排复习。点「安排复习」，写下想记住的内容，再确认复习日期。</p>}
        {agenda.map(n =>
          'original' in n ? (
            <Link key={n.id} className="lt-card block p-4" href={noteHref(String(n.original))}>
              ✓ 已练 · {n.body || n.quote} · 查看下次安排
            </Link>
          ) : (
            <article key={n.id} className="lt-card space-y-3 break-words p-4">
              <div className="flex flex-wrap gap-3 text-sm">
                <strong>{n.subject}</strong>
                <Origin note={n} />
                {n.goal && tutorLearningPlan && (
                  <span>
                    {status[n.goal.plan + '/' + n.goal.id] || status[n.goal.plan] || '正在读取目标'}
                  </span>
                )}
              </div>
              <p className="line-clamp-3 whitespace-pre-wrap">{n.body || n.quote}</p>
              <div className="flex gap-3">
                <Link className="lt-btn lt-btn-soft" href={noteHref(n.id)}>
                  查看笔记与改期
                </Link>
                <ReviewButtons
                  profile={profile}
                  note={n}
                  save={next => {
                    try {
                      set(notesFor(profile).save(next, n))
                      warn(next.due !== n.due ? '已更新排期 · ' + next.due : '')
                    } catch {
                      warn('未能保存，请刷新后重试。')
                    }
                  }}
                />
              </div>
            </article>
          )
        )}
      </div>
    </div>
  )
}
