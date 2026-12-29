import React from 'react'
import { it, expect, vi, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react'
import { Quiz, mastery, Daily, MasteryMap } from '@/components/tutor/StudyEvidence'
import { Reminder, ReviewCache, CoachPreferences } from '@/components/tutor/CoachPreferences'
import { notesFor, type Note } from '@/components/tutor/NotebookCapture'
import { localDay, shift } from '@/components/tutor/reviewSchedule'
const { cache, grade } = vi.hoisted(() => ({ cache: vi.fn(), grade: vi.fn() }))
vi.mock('@/hooks/useFeatureFlags', () => ({
  useFeatureFlags: () => ({ tutorPracticeCenter: true }),
}))
vi.mock('@/lib/tutor-study-api', () => ({
  reviewCache: cache,
  answerPracticeQuestion: grade,
  generatePracticeQuestions: async () => ({
    entries: [{ id: 'q', question: '题目', options: { A: '甲', B: '乙' }, correct_answer: 'B' }],
  }),
}))
const n: Note = {
  body: '几何',
  subject: '数学',
  id: 'n',
  quote: '',
  source: '',
  due: '2020-01-01',
  done: false,
}
afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.unstubAllGlobals()
})
it('uses graded evidence for the map, report and tomorrow schedule', async () => {
  grade.mockResolvedValueOnce({ correct: false })
  const save = vi.fn((note: Note) => {
    notesFor('a').insert([note])
    return true
  })
  render(
    <>
      <Quiz profile="a" note={n} save={save} />
      <Daily profile="a" />
      <MasteryMap profile="a" />
    </>
  )
  fireEvent.click(screen.getByText('出一道题'))
  fireEvent.click(await screen.findByText('A · 甲'))
  fireEvent.click(screen.getByText('提交批改'))
  await screen.findByText(/笔记自测 1 题，答对 0/)
  expect(save.mock.calls[0][0].due).toBe(shift(localDay(), 1))
  expect(screen.getByText(/需巩固 0\/1/)).toBeTruthy()
})
it('does not label self-assessment or ungraded work as a measured result', async () => {
  grade.mockResolvedValueOnce({ ungraded: true, correct: false })
  const save = vi.fn()
  render(<Quiz profile="a" note={n} save={save} />)
  fireEvent.click(screen.getByText('出一道题'))
  fireEvent.click(await screen.findByText('A · 甲'))
  fireEvent.click(screen.getByText('提交批改'))
  await screen.findByText(/人工核对/)
  expect(save).not.toHaveBeenCalled()
  expect(mastery({ ...n, step: 4 }).label).toBe('未测')
})
it('hydrates a new browser origin then writes versioned preferences', async () => {
  cache
    .mockResolvedValueOnce({ version: 4, data: { notes: [n], prefs: { target: '几何' } } })
    .mockResolvedValue({ version: 5 })
  render(
    <ReviewCache profile="a">
      <CoachPreferences profile="a" />
    </ReviewCache>
  )
  expect(await screen.findByDisplayValue('几何')).toBeTruthy()
  expect(notesFor('a').read()).toEqual([n])
  fireEvent.click(screen.getByText(/清空伙伴偏好/))
  await waitFor(() =>
    expect(cache).toHaveBeenCalledWith('a', 4, expect.objectContaining({ notes: [n] }))
  )
})
it('reminds only once per profile per day and omits private content', async () => {
  const notify = vi.fn()
  vi.stubGlobal(
    'Notification',
    class {
      constructor(...args: unknown[]) {
        notify(...args)
      }
    }
  )
  localStorage.setItem('lt.coach.a', JSON.stringify({ time: '00:00' }))
  notesFor('a').insert([n])
  render(<Reminder profile="a" />)
  await waitFor(() => expect(notify).toHaveBeenCalledTimes(1))
  window.dispatchEvent(new Event('focus'))
  expect(notify).toHaveBeenCalledTimes(1)
  expect(JSON.stringify(notify.mock.calls)).not.toContain('几何')
})
it('replays the newest local edit after reload even if the previous request wins the race', async () => {
  cache.mockReset()
  notesFor('r').insert([n])
  localStorage.setItem('lt.pending.r', JSON.stringify({ version: 4, inFlight: 'old-write' }))
  cache
    .mockResolvedValueOnce({ version: 4, data: { notes: [], prefs: {} } })
    .mockResolvedValueOnce({ conflict: true })
    .mockResolvedValueOnce({ version: 5, data: { notes: [], prefs: {}, writeId: 'old-write' } })
    .mockResolvedValueOnce({ version: 6 })
  render(<ReviewCache profile="r">ready</ReviewCache>)
  await screen.findByText('ready')
  await waitFor(() => expect(localStorage.getItem('lt.pending.r')).toBeNull())
  expect(cache).toHaveBeenLastCalledWith('r', 5, expect.objectContaining({ notes: [n] }))
})
it('does not overwrite an unrelated newer database revision', async () => {
  cache.mockReset()
  notesFor('r').insert([n])
  localStorage.setItem('lt.pending.r', JSON.stringify({ version: 4, inFlight: 'old-write' }))
  cache.mockResolvedValueOnce({
    version: 5,
    data: { notes: [], prefs: {}, writeId: 'other-window' },
  })
  render(<ReviewCache profile="r">ready</ReviewCache>)
  await screen.findByRole('alert')
  expect(cache).toHaveBeenCalledTimes(1)
  expect(notesFor('r').read()).toEqual([n])
})
it('acknowledges an already persisted snapshot without duplicate writes', async () => {
  cache.mockReset()
  notesFor('r').insert([n])
  localStorage.setItem('lt.pending.r', '1')
  cache.mockResolvedValueOnce({ version: 2, data: { notes: [n], prefs: {}, writeId: 'sent' } })
  render(<ReviewCache profile="r">ready</ReviewCache>)
  await screen.findByText('ready')
  expect(cache).toHaveBeenCalledTimes(1)
  expect(localStorage.getItem('lt.pending.r')).toBeNull()
})
it('fences an older in-flight edit even when undo matches the stored state', async () => {
  cache.mockReset()
  notesFor('undo').insert([n])
  localStorage.setItem('lt.pending.undo', JSON.stringify({ version: 7, attempts: ['slow'] }))
  cache
    .mockResolvedValueOnce({ version: 7, data: { notes: [n], prefs: {} } })
    .mockResolvedValueOnce({ version: 8 })
  render(<ReviewCache profile="undo">ready</ReviewCache>)
  await screen.findByText('ready')
  expect(cache).toHaveBeenCalledWith('undo', 7, expect.objectContaining({ notes: [n] }))
  expect(localStorage.getItem('lt.pending.undo')).toBeNull()
})
it('recovers after two interrupted reloads when the first attempt commits', async () => {
  cache.mockReset()
  notesFor('multi').insert([n])
  localStorage.setItem(
    'lt.pending.multi',
    JSON.stringify({ version: 8, attempts: ['first', 'second'] })
  )
  cache
    .mockResolvedValueOnce({ version: 9, data: { notes: [], prefs: {}, writeId: 'first' } })
    .mockResolvedValueOnce({ version: 10 })
  render(<ReviewCache profile="multi">ready</ReviewCache>)
  await screen.findByText('ready')
  expect(cache).toHaveBeenCalledWith('multi', 9, expect.objectContaining({ notes: [n] }))
  expect(localStorage.getItem('lt.pending.multi')).toBeNull()
})
