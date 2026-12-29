'use client'

import Link from 'next/link'
import { useFeatureFlags } from '@/hooks/useFeatureFlags'
import { useState } from 'react'
import { useTutorProfile } from './TutorProfileProvider'
import { notesFor, type Note } from './NotebookCapture'
import { localDay, review, shift } from './reviewSchedule'
import { noteHref, useLinkedNotes } from './StudyLinks'
import { Quiz } from './StudyEvidence'

type Lesson = {
  id: string
  question: string
  task?: string
  checked?: boolean
  reply: string
}

export function LessonPractice(props: Lesson) {
  const { activeProfile, loading } = useTutorProfile()
  if (loading) return null
  return <Practice key={activeProfile.id} {...props} profile={activeProfile.id} />
}

function Practice({ profile, id, question, task, checked, reply }: Lesson & { profile: string }) {
  const { tutorPracticeCenter } = useFeatureFlags()
  const saved = useLinkedNotes(profile).find(n => n.id === id)
  const [error, setError] = useState('')
  function commit(note: Note) {
    try {
      notesFor(profile).save(note, saved)
      setError('')
      return true
    } catch {
      setError('笔记未保存，请检查本机空间或重新打开笔记核对。')
      return false
    }
  }

  function schedule() {
    const date = localDay()
    const note: Note = {
      id, subject: '未分类', source: '/tutor/chat', quote: question.slice(0, 1200),
      body: task ? '再算一遍：' + task : reply,
      due: shift(date, 1), done: false, repeat: true,
    }
    if (!task || checked === undefined) return commit(note)
    const next = review({ ...note, due: date }, checked ? 'ok' : 'again', [], date)
    const event = next.reviews?.at(-1)
    if (event) event.quiz = true
    return commit({ ...next, tests: [{ date, correct: checked, id }] })
  }

  if (!saved && (task ? checked === undefined : !reply)) return null
  return (
    <div className="mt-3 space-y-2 border-t pt-3">
      {saved ? (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <Link className="lt-link" href={noteHref(id)}>查看这道题的笔记</Link>
            {saved.due && !saved.done && <Link className="lt-link" href={'/tutor/calendar?date=' + saved.due}>
              下次复习 · {saved.due} →
            </Link>}
          </div>
          <Quiz profile={profile} note={saved} save={commit} inline />
        </>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="lt-btn lt-btn-primary lt-btn-sm" onClick={schedule}>
            {task ? '记录这次练习，安排复习' : '记下思路，明天复习'}
          </button>
          <span className="text-xs text-[var(--lt-muted)]">
            {task ? '只记录这次核对的结果。' : '复述不计分。'}{tutorPracticeCenter ? '保存后可在这里练一道题。' : '保存后可在日历查看。'}
          </span>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
