import React from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import Report from '@/app/tutor/report/page'

const session = vi.hoisted(() => ({
  role: 'parent',
  replace: vi.fn(),
  overview: vi.fn(),
  profile: vi.fn(),
}))
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: session.replace }) }))
vi.mock('@/lib/session-role', () => ({ useSessionRole: () => session.role }))
vi.mock('@/lib/api', () => ({ apiUrl: (url: string) => url, apiFetch: session.overview }))
vi.mock('@/lib/tutor-study-api', () => ({ fetchTutorProfile: session.profile }))
vi.mock('@/lib/seed-log', () => ({ logSeedEvent: vi.fn() }))
vi.mock('@/components/tutor/TutorProfileProvider', () => ({
  useTutorProfile: () => ({ activeProfile: { id: 'child-1', name: '小明' } }),
}))

afterEach(() => {
  cleanup()
  session.role = 'parent'
  vi.clearAllMocks()
})

it('renders the weekly report after the loading screen', async () => {
  session.overview.mockResolvedValueOnce({ ok: true, json: async () => ({ ok: true, week: {} }) })
  session.profile.mockResolvedValueOnce({})
  render(<Report />)
  expect(await screen.findByRole('heading', { name: '小明的本周报告' })).toBeTruthy()
  await waitFor(() => expect(session.profile).toHaveBeenCalledWith('child-1'))
})

it('redirects students before requesting any parent report data', () => {
  session.role = 'student'
  render(<Report />)
  expect(session.replace).toHaveBeenCalledWith('/tutor/parent')
  expect(session.overview).not.toHaveBeenCalled()
  expect(session.profile).not.toHaveBeenCalled()
})

it('does not infer learning quality from an empty week', async () => {
  session.overview.mockResolvedValueOnce({ ok: true, json: async () => ({ ok: true, week: {} }) })
  session.profile.mockResolvedValueOnce({})
  render(<Report />)
  expect(await screen.findByText(/本周还没有做题或复习记录/)).toBeTruthy()
  expect(screen.queryByText(/这周节奏正常/)).toBeNull()
})

it('shows recorded work and one family action before the details', async () => {
  session.overview.mockResolvedValueOnce({ ok: true, json: async () => ({
    ok: true, week: { problems_done: 3 }, mistakes: { due: 2 },
  }) })
  session.profile.mockResolvedValueOnce({})
  render(<Report />)
  expect(await screen.findByText(/完成了 3 道题/)).toBeTruthy()
  expect(screen.getByText(/有 2 道错题到了复习时间/)).toBeTruthy()
  expect(document.querySelector('details')?.open).toBe(false)
})

it('limits practice feedback to the active child and the last seven local dates', async () => {
  const { notesFor } = await import('@/components/tutor/NotebookCapture')
  const { localDay, shift } = await import('@/components/tutor/reviewSchedule')
  const today = localDay()
  const sample = {
    id: 'lesson-1', quote: '原始练习题面', body: '孩子写的推理', due: today,
    done: false, source: '/tutor/chat', subject: '数学',
    tests: [
      { date: shift(today, -7), correct: true, id: 'old' },
      { date: shift(today, -6), correct: true, id: 'first' },
      { date: today, correct: false, id: 'last' },
    ],
  }
  try {
    notesFor('child-1').insert([sample])
    notesFor('child-2').insert([{ ...sample, body: '其他孩子的思路' }])
    session.overview.mockResolvedValueOnce({ ok: true, json: async () => ({ ok: true, week: {} }) })
    session.profile.mockResolvedValueOnce({})
    render(<Report />)
    expect(await screen.findByText(/核对了 2 次，答对 1 次/)).toBeTruthy()
    expect(screen.getByText(/有 1 条笔记上次没答对/)).toBeTruthy()
    expect(screen.queryByText(/其他孩子的思路/)).toBeNull()
    // 周报只汇总成绩。原有按日展开的学习日报仍可查看当前孩子的笔记。
    const overview = screen.getByRole('region', { name: '本周小结' })
    expect(overview.textContent).not.toMatch(/原始练习题面|孩子写的推理/)
  } finally {
    localStorage.clear()
  }
})
