import { it, expect, vi, afterEach } from 'vitest'
import { render, screen, cleanup } from '@testing-library/react'
import { learningStep, familyAdvice, daySummary, originalSession, reviewOrder, reviewPrompt } from '@/components/tutor/learningPath'
import type { Note } from '@/components/tutor/NotebookCapture'
import { NextPractice } from '@/components/tutor/StudyEvidence'

const flags = vi.hoisted(() => ({ knowledgeMicroLessons: false }))
vi.mock('@/hooks/useFeatureFlags', () => ({ useFeatureFlags: () => flags }))
afterEach(() => { cleanup(); flags.knowledgeMicroLessons = false })

const day = '2028-02-28'
function note(...scores: boolean[]): Note {
  return {
    id: 'n', source: '/tutor/chat', subject: '数学', body: '移项', quote: '一次方程',
    done: false, due: '2028-02-29',
    tests: scores.map((correct, i) => ({ date: day, correct, id: String(i) })),
  }
}
it('orders due reviews only when preferences allow it', () => {
  const hard = note(false, false)
  expect(reviewOrder(hard, false)).toBe(0)
  expect(reviewOrder(hard, true)).toBeGreaterThan(reviewOrder(note(false), true))
  expect(reviewPrompt(hard, false, '先看例子')).toContain('先看一个例子')
  expect(reviewPrompt(hard, true)).toContain('连续两次')
})
it('separates improvement from a successful streak', () => {
  expect(learningStep(note(false, true))).toBe('recovered')
  expect(learningStep(note(true, true))).toBe('recall')
  expect(learningStep(note(true, true, true))).toBe('extend')
  expect(learningStep(note())).toBe('start')
})
it('counts each note once, distinguishes self review and skips done items tomorrow', () => {
  const n = { ...note(), completedOn: day, done: true }
  const summary = daySummary([n, note(false, true), note(false, false)], day)
  expect(summary).toMatchObject({ studied: 3, attempts: 4, right: 1, scheduled: 2, tomorrow: '2028-02-29', recovered: 1 })
  expect(summary.retry).toHaveLength(1)
  expect(daySummary([], day).attempts).toBe(0)
})
it('uses age and recent results in family suggestions', () => {
  expect(familyAdvice([note(false, false)], day, 'primary_low')).toContain('画一画')
  expect(familyAdvice([note(false, false)], day, 'junior')).toContain('暂停加题')
  expect(familyAdvice([note(false, true)], day, 'junior')).toContain('进步')
  expect(familyAdvice([note(false, false)], '2028-03-06', 'junior')).not.toContain('连续')
})
it('shows the correct original lesson only after repeated misses', () => {
  const id = 'lesson-' + encodeURIComponent(JSON.stringify(['session_p1', 2])).replaceAll('_','__').replaceAll('%','_p')
  const v = render(<NextPractice note={{...note(false), id}} />)
  expect(screen.queryByRole('link')).toBeNull()
  v.rerender(<NextPractice note={{...note(false, false), id}} />)
  expect(screen.getByRole('link').getAttribute('href')).toContain('/tutor/chat/session_p1')
  expect(originalSession({...note(), id: 'lesson-invalid'})).toBeNull()
})
it('honors the lesson flag and hides actions for a completed note', () => {
  const v = render(<NextPractice note={note(false, false)} />)
  expect(screen.getByRole('link').getAttribute('href')).toBe('/tutor/knowledge-map')
  flags.knowledgeMicroLessons = true
  v.rerender(<NextPractice note={note(false, false)} />)
  expect(screen.getByRole('link').getAttribute('href')).toBe('/tutor/knowledge-lessons')
  v.rerender(<NextPractice note={{...note(false,false),done:true}} />)
  expect(screen.queryByRole('link')).toBeNull()
})
