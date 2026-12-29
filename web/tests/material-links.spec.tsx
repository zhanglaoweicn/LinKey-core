import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
const handoff = vi.hoisted(()=>({send:vi.fn(()=>true),push:vi.fn()}))
vi.mock('next/navigation',()=>({useRouter:()=>({push:handoff.push})}))
vi.mock('@/lib/pending-prompt',()=>({setPendingPromptPayload:handoff.send}))
import Page from '@/app/tutor/material-links/page'
import { apiFetch } from '@/lib/api'

const state = vi.hoisted(() => ({ child: 'a', enabled: true }))
vi.mock('@/lib/api', () => ({ apiFetch: vi.fn(), apiUrl: (x: string) => x }))
vi.mock('@/components/tutor/TutorProfileProvider', () => ({
  useTutorProfile: () => ({ activeProfile: { id: state.child } }),
}))
vi.mock('@/hooks/useFeatureFlags', () => ({
  useFeatureFlags: () => ({ tutorMaterials: state.enabled, tutorPracticeCenter:true }),
}))
vi.mock('@/components/tutor/ShelfTabs', () => ({ default: () => null }))
const report = {
  selected: 'one',
  sources: [
    { id: 'one', name: '数学教材' },
    { id: 'two', name: '学校试卷', archive: true },
  ],
  info: { kind: 'textbook', grade: 7, subject_label: '数学' },
  conflicts: [],
  units: [
    { ordinal: 1, page: 3, label: '第一章', method: '标题匹配', excerpt: '原文片段', ids: ['a'] },
    { ordinal: 2, page: 4, label: '第二章', method: '待确认', excerpt: '未知内容', ids: [] },
  ],
  points: [
    {
      id: 'a',
      title: '绝对值',
      count: 1,
      level: 2,
      mistakes: [{ id: 'm1', text: '错题题干' }],
      explanations: [{ id: 7, question: '历史问题', solution: '历史讲解' }],
      explanation_count: 1,
    },
  ],
}
const ok = (body: object) => ({ ok: true, json: async () => body }) as Response
afterEach(() => {
  cleanup()
  state.enabled = true
  state.child = 'a'
  vi.mocked(apiFetch).mockReset()
})
it('links to the existing point, graph and mistake and shows the previous solution', async () => {
  vi.mocked(apiFetch).mockResolvedValue(ok(report))
  render(<Page />)
  await screen.findByText('原文片段')
  expect(screen.getByText('知识地图').getAttribute('href')).toBe('/tutor/knowledge-map?focus=a')
  expect(screen.getByText('知识卡').getAttribute('href')).toBe('/tutor/kp/a')
  expect(screen.getByText(/复习错题 ·/).getAttribute('href')).toBe('/tutor/mistakes?focus=m1')
  expect(screen.getByText('历史讲解')).toBeTruthy()
  fireEvent.click(screen.getByText('待确认 1'))
  expect(screen.queryByText('原文片段')).toBeNull()
  expect(screen.getByText('未知内容')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('选择学习资料'), { target: { value: 'two' } })
  await waitFor(() => expect(vi.mocked(apiFetch).mock.calls.at(-1)?.[0]).toContain('source=two'))
})
it("clears the previous child's history while switching", async () => {
  vi.mocked(apiFetch)
    .mockResolvedValueOnce(ok(report))
    .mockResolvedValueOnce(ok({ sources: [], points: [], units: [], info: null }))
  const view = render(<Page />)
  await screen.findByText('历史讲解')
  state.child = 'b'
  view.rerender(<Page />)
  expect(screen.queryByText('历史讲解')).toBeNull()
  await screen.findByText('收进教材库')
  expect(vi.mocked(apiFetch).mock.calls.at(-1)?.[0]).toContain('child_id=b')
})
it('recovers after source deletion', async () => {
  vi.mocked(apiFetch)
    .mockResolvedValueOnce({ ok: false, status: 404 } as Response)
    .mockResolvedValueOnce(ok(report))
  render(<Page />)
  await screen.findByRole('alert')
  fireEvent.click(screen.getByText('刷新'))
  await screen.findByText('原文片段')
})
it('respects the materials feature switch', () => {
  state.enabled = false
  render(<Page />)
  expect(apiFetch).not.toHaveBeenCalled()
})

it('indexes all materials on request and refreshes the current report', async () => {
  vi.mocked(apiFetch).mockResolvedValue(ok(report))
  render(<Page />)
  fireEvent.click(await screen.findByText('关联全部资料'))
  await screen.findByText('已分析 2 份资料')
  expect(vi.mocked(apiFetch).mock.calls.map(call => call[0])).toContain(
    '/api/homework/material-links?child_id=a&source=two'
  )
})

it.each([['按资料讲解','deep_solve'],['分步图解','visualize'],['视频讲题','video_lesson'],['我的专属微课','video_lesson']])('routes %s with the active owner and selected source',async(label,capability)=>{
  vi.mocked(apiFetch).mockResolvedValue(ok(report))
  render(<Page/>)
  fireEvent.click(await screen.findByText(label))
  expect(handoff.send).toHaveBeenCalledWith(expect.objectContaining({
    solveOwner:'a',capability,materialLesson:{source:'one',point:'a',micro:label==='我的专属微课'}
  }))
  expect(handoff.push).toHaveBeenCalledWith('/tutor/chat')
  expect(screen.getByText('靶向练习').getAttribute('href')).toBe('/tutor/practice?material=one&point=a')
})

it('keeps conflicting documents readable without launching a lesson', async () => {
  vi.mocked(apiFetch).mockResolvedValue(ok({...report, conflicts:['grade_band']}))
  render(<Page />)
  await screen.findByText('原文片段')
  expect(screen.queryByText('按资料讲解')).toBeNull()
  expect(screen.queryByText('靶向练习')).toBeNull()
})
