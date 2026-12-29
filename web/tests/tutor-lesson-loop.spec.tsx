import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, it, expect, vi } from 'vitest'
import SolveTeachingActions from '@/features/chat/messages/SolveTeachingActions'
import { notesFor } from '@/components/tutor/NotebookCapture'
import { localDay, shift } from '@/components/tutor/reviewSchedule'
import { AnswerFeedback } from '@/features/chat/messages/AnswerFeedback'
import { COMPOSER_PREFILL_EVENT } from '@/components/common/AnswerStepRail'

const state = vi.hoisted(() => ({ generate: vi.fn(), grade: vi.fn(), practice: true }))
vi.mock('@/components/homework/TeachingPlanDialog', () => ({ default: () => null }))
vi.mock('@/components/tutor/TutorProfileProvider', () => ({
  useTutorProfile: () => ({ activeProfile: { id: 'one' }, loading: false }),
}))
vi.mock('@/hooks/useFeatureFlags', () => ({
  useFeatureFlags: () => ({ tutorPracticeCenter: state.practice }),
}))
vi.mock('@/lib/homework-api', () => ({ submitAnswerFeedback: async () => ({ ok: true }) }))
vi.mock('@/lib/seed-log', () => ({ logSeedEvent: vi.fn() }))
vi.mock('@/lib/tutor-study-api', () => ({
  generatePracticeQuestions: state.generate,
  answerPracticeQuestion: state.grade,
}))
afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.clearAllMocks()
  state.practice = true
})

function lesson(question: string) {
  const view = render(<SolveTeachingActions question={question} solution="讲解" lessonId="lesson-1" />)
  fireEvent.click(screen.getByText('随堂自测'))
  return view
}
function reply(value: string) {
  fireEvent.change(screen.getByLabelText('我的回答'), { target: { value } })
}
it('keeps the retelling separate from graded practice and schedules the retry', async () => {
  state.generate.mockResolvedValueOnce({ entries: [{ id: 'q', question: '练习', correct_answer: '2' }] })
  state.grade.mockResolvedValueOnce({ correct: false })
  lesson('求 x 的值')
  reply('先移项')
  expect(notesFor('one').read()).toHaveLength(0)
  fireEvent.click(screen.getByText('记下思路，明天复习'))
  expect(notesFor('one').read()[0].tests).toBeUndefined()
  expect(state.generate).not.toHaveBeenCalled()
  fireEvent.click(await screen.findByText('出一道题'))
  fireEvent.change(await screen.findByLabelText('我的答案'), { target: { value: '1' } })
  fireEvent.click(screen.getByText('提交批改'))
  const link = await screen.findByText(/下次先看错在哪一步/)
  const due = shift(localDay(), 1)
  expect(link.getAttribute('href')).toBe('/tutor/calendar?date=' + due)
  expect(notesFor('one').read()).toMatchObject([{ body: '先移项', due, tests: [{ correct: false }] }])
  expect(notesFor('two').read()).toHaveLength(0)
})
it('records one checked result and reopens it without duplicate records', async () => {
  const view = lesson('7+3')
  reply('不是数字')
  fireEvent.click(screen.getByText('核对'))
  expect(screen.queryByText('记录这次练习，安排复习')).toBeNull()
  reply('11')
  fireEvent.click(screen.getByText('核对'))
  fireEvent.click(screen.getByText('记录这次练习，安排复习'))
  view.unmount()
  lesson('7+3')
  await screen.findByText('查看这道题的笔记')
  expect(notesFor('one').read()).toMatchObject([{ tests: [{ correct: true }] }])
  expect(screen.queryByText('记录这次练习，安排复习')).toBeNull()
})
it('keeps review available when generation is disabled', async () => {
  state.practice = false
  lesson('7+3')
  reply('10')
  fireEvent.click(screen.getByText('核对'))
  fireEvent.click(screen.getByText('记录这次练习，安排复习'))
  await screen.findByText(/下次复习 ·/)
  expect(screen.queryByText('出一道题')).toBeNull()
})
it('offers a simpler example only on request', async () => {
  const listener = vi.fn()
  window.addEventListener(COMPOSER_PREFILL_EVENT, listener)
  try {
    render(<AnswerFeedback sessionId="s" messageId="m" question="原题内容" answer="步骤" />)
    fireEvent.click(screen.getByText('没看懂'))
    const action = await screen.findByText(/换个例子讲/)
    expect(listener).not.toHaveBeenCalled()
    fireEvent.click(action)
    await waitFor(() => expect(listener).toHaveBeenCalledTimes(1))
    expect(listener.mock.calls[0][0].detail).toContain('原题内容')
  } finally {
    window.removeEventListener(COMPOSER_PREFILL_EVENT, listener)
  }
})
