import React from 'react'
import { expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import Notebook from '@/app/tutor/notebook/page'
import { Capture, notesFor } from '@/components/tutor/NotebookCapture'
vi.mock('next/navigation', () => ({ usePathname: () => '/tutor/chat' }))
vi.mock('@/components/tutor/TutorProfileProvider', () => ({
  useTutorProfile: () => ({ activeProfile: { id: 'test', name: '小明' }, loading: false }),
}))
it('captures selected text, schedules and completes a review', async () => {
  const view = render(
    <main id="lk-main">
      <p>勾股定理</p>
      <Capture profile="test" />
    </main>
  )
  window.getSelection()!.selectAllChildren(screen.getByText('勾股定理'))
  fireEvent(document, new Event('selectionchange'))
  fireEvent.click(await screen.findByText('摘录到笔记本'))
  view.unmount()
  render(<Notebook />)
  fireEvent.click(await screen.findByText('编辑笔记和复习日期'))
  fireEvent.change(screen.getAllByLabelText('复习日')[1], { target: { value: '2020-01-01' } })
  fireEvent.click(screen.getByText('保存'))
  fireEvent.click(screen.getByText('到期未复习 · 1'))
  fireEvent.click(screen.getByText('完成复习'))
  expect(notesFor('test').read()[0]).toMatchObject({
    done: true,
    quote: '勾股定理',
    source: '/tutor/chat',
  })
})
