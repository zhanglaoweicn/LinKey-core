import React from 'react'
import { expect, it, vi } from 'vitest'
import { render, fireEvent, screen, waitFor } from '@testing-library/react'
import TextbookPlan from '@/components/tutor/TextbookPlan'
import Notebook from '@/app/tutor/notebook/page'
import { notesFor } from '@/components/tutor/NotebookCapture'
import { TodayReviews } from '@/components/tutor/ReviewTools'
const { push, create } = vi.hoisted(() => ({
  push: vi.fn(),
  create: vi.fn(async () => ({
    plan: {
      id: 'p1',
      objectives: [
        { id: 'o1', title: '角度' },
        { id: 'o2', title: '边长' },
      ],
    },
  })),
}))
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }))
vi.mock('@/components/tutor/TutorProfileProvider', () => ({
  useTutorProfile: () => ({ activeProfile: { id: 'student', name: '小林' }, loading: false }),
}))
vi.mock('@/hooks/useFeatureFlags', () => ({
  useFeatureFlags: () => ({ tutorLearningPlan: true, tutorMaterials: true }),
}))
vi.mock('@/lib/api', () => ({ apiUrl: (s: string) => s }))
vi.mock('@/lib/tutor-study-api', () => ({
  previewTextbook: async () => ({ objectives: ['角度', '边长'] }),
  createTextbookPlan: create,
  fetchTutorProfile: async () => ({ weak_knowledge_points: [] }),
}))
it('previews without writing, then schedules goals and updates the coach after rating and undo', async () => {
  const view = render(<TextbookPlan profile="student" id="file" name="几何.pdf" />)
  const dialog = document.querySelector('dialog')!
  dialog.showModal = () => dialog.setAttribute('open', '')
  dialog.close = () => dialog.removeAttribute('open')
  fireEvent.click(screen.getByText('教材计划'))
  fireEvent.click(screen.getByText('用 AI 生成草稿'))
  await waitFor(() => expect(screen.getByRole('textbox')).toHaveProperty('value', '角度\n边长'))
  expect(create).not.toHaveBeenCalled()
  fireEvent.change(screen.getByLabelText('开始日期'), { target: { value: '2020-01-01' } })
  fireEvent.click(screen.getByText('创建计划并排期'))
  await waitFor(() => expect(push).toHaveBeenCalledWith('/tutor/plan?plan=p1'))
  view.unmount()
  expect(
    notesFor('student')
      .read()
      .map(n => n.due)
  ).toEqual(['2020-01-01', '2020-01-02'])
  render(
    <>
      <TodayReviews compact />
      <Notebook />
    </>
  )
  await screen.findByText(/待复习 2 · 今日已练 0/)
  fireEvent.click(screen.getAllByText('记住了')[0])
  await screen.findByText(/待复习 1 · 今日已练 1/)
  fireEvent.click(screen.getByText('撤销上次'))
  await screen.findByText(/待复习 2 · 今日已练 0/)
  expect(notesFor('student').read()[0].due).toBe('2020-01-01')
})
