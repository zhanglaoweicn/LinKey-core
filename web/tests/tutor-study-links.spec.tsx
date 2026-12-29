import React from 'react'
import { it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { StartNote } from '@/components/tutor/StudyLinks'
import { notesFor } from '@/components/tutor/NotebookCapture'
import Notebook from '@/app/tutor/notebook/page'
import Calendar from '@/app/tutor/calendar/page'
vi.mock('next/navigation', () => ({
  useSearchParams:()=>new URLSearchParams(location.search),
  useRouter: () => ({ push: (url: string) => history.pushState({}, '', url) }),
}))
vi.mock('@/components/tutor/TutorProfileProvider', () => ({
  useTutorProfile: () => ({ activeProfile: { id: 'ada', name: 'Ada' }, loading: false }),
}))
vi.mock('@/hooks/useFeatureFlags', () => ({
  useFeatureFlags: () => ({ tutorLearningPlan: true, tutorMaterials: true }),
}))
vi.mock('@/lib/api', () => ({ apiUrl: (s: string) => s }))
vi.mock('@/lib/tutor-study-api', () => ({
  listPlans: async () => ({ plans: [{ id: 'p', title: '几何' }] }),
  getPlan: async () => ({
    plan: { id: 'p', objectives: [{ id: 'o', title: '三角形', status: 'learning' }] },
  }),
}))
it('links a file and plan objective to a leap-day review and preserves the source after completion', async () => {
  const shelf = render(
    <StartNote
      profile="ada"
      label="写笔记"
      seed={{
        material: { id: '42', name: '例题.pdf' },
        quote: '例题.pdf',
        source: '/tutor/materials',
      }}
    />
  )
  fireEvent.click(screen.getByText('写笔记'))
  shelf.unmount()
  const book = render(<Notebook />)
  await screen.findByText('几何')
  fireEvent.change(screen.getByLabelText('学习计划'), { target: { value: 'p' } })
  await screen.findByText('三角形')
  fireEvent.change(screen.getByLabelText('目标'), { target: { value: 'o' } })
  fireEvent.change(screen.getAllByLabelText('复习日')[1], { target: { value: '2028-02-29' } })
  fireEvent.click(screen.getByText('保存'))
  history.pushState({}, '', screen.getByText('查看当天').getAttribute('href')!)
  book.unmount()
  const calendar = render(<Calendar />)
  await screen.findByText('学习中')
  expect(screen.getByText('学习目标 · 三角形').getAttribute('href')).toBe(
    '/tutor/plan?plan=p#goal-o'
  )
  expect(screen.getByText('打开资料 · 例题.pdf').getAttribute('href')).toContain('materials%2F42')
  fireEvent.click(screen.getByText('完成复习'))
  expect(notesFor('ada').read()[0]).toMatchObject({
    done: true,
    goal: { plan: 'p', id: 'o' },
    material: { id: '42' },
  })
  fireEvent.click(screen.getByLabelText('下个月'))
  expect(screen.queryByText('撤销复习')).toBeNull()
  calendar.unmount()
  history.replaceState({}, '', '/tutor/notebook')
  render(<Notebook />)
  expect(await screen.findByText('撤销复习')).toBeTruthy()
})

it('opens a weak topic as an editable draft and only schedules it after saving', async () => {
  const before = notesFor('ada').read().length
  const home = render(
    <StartNote profile="ada" label="记下这个难点，安排复习"
      seed={{ quote: '相似三角形', source: '/tutor/mistakes', due: '2028-03-02', repeat: true }} />
  )
  fireEvent.click(screen.getByText('记下这个难点，安排复习'))
  home.unmount()
  const book = render(<Notebook />)
  await screen.findByText('相似三角形')
  expect(notesFor('ada').read().length).toBe(before)
  fireEvent.click(screen.getByText('保存'))
  expect(notesFor('ada').read().find(n => n.quote === '相似三角形')).toMatchObject({
    source: '/tutor/mistakes', repeat: true, due: '2028-03-02',
  })
  book.unmount()
})
