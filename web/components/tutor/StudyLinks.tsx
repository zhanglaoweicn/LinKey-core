'use client'
import { useEffect, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { listPlans, getPlan, type StudyPlan } from '@/lib/tutor-study-api'
import { apiUrl } from '@/lib/api'
import { useFeatureFlags } from '@/hooks/useFeatureFlags'
import { notesFor, type Note } from './NotebookCapture'

export function noteHref(id: string) {
  return '/tutor/notebook#note-' + encodeURIComponent(id)
}
export function StartNote({
  profile,
  seed,
  label,
}: {
  profile: string
  seed: Partial<Note>
  label: string
}) {
  const router = useRouter()
  const [failed, fail] = useState(false)
  return (
    <button
      type="button"
      className="lt-btn lt-btn-soft lt-btn-sm"
      onClick={() => {
        try {
          const token = crypto.randomUUID()
          sessionStorage.setItem(
            'lt.draft.' + profile + '.' + token,
            JSON.stringify({ ...seed, id: token })
          )
          router.push('/tutor/notebook?draft=' + token)
        } catch {
          fail(true)
        }
      }}
    >
      {failed ? '无法打开草稿' : label}
    </button>
  )
}
export function takeDraft(profile: string, token: string) {
  const key = 'lt.draft.' + profile + '.' + token
  const raw = sessionStorage.getItem(key)
  if (!raw) return
  const note: Note = {
    body: '',
    quote: '',
    subject: '未分类',
    source: '',
    due: '',
    done: false,
    ...JSON.parse(raw),
  }
  sessionStorage.removeItem(key)
  return note
}
function viewerPath(id: string) {
  const url = new URL(apiUrl('/api/materials/' + encodeURIComponent(id)), window.location.href)
  url.searchParams.set('inline', '1')
  return url.pathname + url.search
}
export function Origin({ note }: { note: Note }) {
  const flags = useFeatureFlags()
  const { material, goal } = note
  return (
    <>
      {material && flags.tutorMaterials && (
        <Link
          className="underline break-all"
          href={
            '/viewer?' +
            new URLSearchParams({
              url: viewerPath(material.id),
              title: material.name,
            })
          }
        >
          打开资料 · {material.name}
        </Link>
      )}
      {goal && flags.tutorLearningPlan && (
        <Link
          className="underline"
          href={
            '/tutor/plan?plan=' +
            encodeURIComponent(goal.plan) +
            '#goal-' +
            encodeURIComponent(goal.id)
          }
        >
          学习目标 · {goal.title}
        </Link>
      )}
    </>
  )
}
export function GoalPicker({
  profile,
  note,
  change,
}: {
  profile: string
  note: Note
  change: (n: Note) => void
}) {
  const { tutorLearningPlan } = useFeatureFlags()
  const [plans, set] = useState<StudyPlan[]>([])
  const [id, select] = useState(note.goal?.plan || '')
  const [detail, load] = useState<StudyPlan>()
  const [error, warn] = useState('')
  useEffect(() => {
    if (!tutorLearningPlan) return
    let live = true
    listPlans(profile)
      .then(r => {
        if (live) set(r.plans)
      })
      .catch(() => {
        if (live) warn('计划暂时不可用')
      })
    return () => {
      live = false
    }
  }, [profile, tutorLearningPlan])
  useEffect(() => {
    if (!id || !tutorLearningPlan) return
    let live = true
    getPlan(id, profile)
      .then(r => {
        if (live) load(r.plan)
      })
      .catch(() => {
        if (live) warn('目标无法读取，请检查计划是否存在')
      })
    return () => {
      live = false
    }
  }, [profile, id, tutorLearningPlan])
  if (!tutorLearningPlan) return null
  return (
    <div className="flex flex-wrap gap-2 text-sm items-center">
      <label>
        学习计划{' '}
        <select
          className="max-w-52 rounded-lg border p-2"
          value={id}
          onChange={e => {
            select(e.target.value)
            warn('')
            load(undefined)
            change({ ...note, goal: undefined })
          }}
        >
          <option value="">不关联</option>
          {plans.map(p => (
            <option key={p.id} value={p.id}>
              {p.title}
            </option>
          ))}
        </select>
      </label>
      {id && (
        <label>
          目标{' '}
          <select
            required
            className="max-w-60 rounded-lg border p-2"
            value={note.goal?.id || ''}
            onChange={e => {
              const o = detail?.objectives.find(o => o.id === e.target.value)
              change({
                ...note,
                goal: o ? { plan: id, id: o.id, title: o.title, subject: o.subject } : undefined,
              })
            }}
          >
            <option value="">选择目标</option>
            {detail?.objectives?.map(o => (
              <option key={o.id} value={o.id}>
                {o.title}
              </option>
            ))}
          </select>
        </label>
      )}
      {note.goal && (
        <button
          type="button"
          onClick={() => {
            select('')
            change({ ...note, goal: undefined })
          }}
        >
          解除关联
        </button>
      )}
      {error ||
        (!plans.length && (
          <Link href="/tutor/plan" className="underline">
            查看或创建计划
          </Link>
        ))}
    </div>
  )
}
export function useLinkedNotes(profile: string) {
  const [data, set] = useState<{ profile: string; notes: Note[] }>()
  useEffect(() => {
    function refresh() {
      try {
        set({ profile, notes: notesFor(profile).read() })
      } catch {
        set(undefined)
      }
    }
    refresh()
    window.addEventListener('storage', refresh)
    window.addEventListener('lt-notes', refresh)
    return () => {
      window.removeEventListener('storage', refresh)
      window.removeEventListener('lt-notes', refresh)
    }
  }, [profile])
  return data?.profile === profile ? data.notes : []
}
