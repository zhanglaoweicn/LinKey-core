import { useState } from 'react'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import FieldDictation from '@/components/common/FieldDictation'

const state = vi.hoisted(() => ({
  send: (_: string) => {},
  cancel: vi.fn(),
  start: vi.fn(),
  ready: true,
}))
vi.mock('@/lib/stt-readiness', () => ({ useSttReadiness: () => state.ready }))
vi.mock('@/hooks/useVoiceRecorder', () => ({
  useVoiceRecorder: (cb: typeof state.send) => {
    state.send = cb
    return { state: 'idle', start: state.start, cancel: state.cancel, browserSttAvailable: true }
  },
}))
afterEach(() => {
  cleanup()
  state.ready = true
  vi.clearAllMocks()
})
function focus(el: HTMLElement) {
  act(() => el.focus())
}
it('updates controlled text at the selection without submitting', () => {
  const submit = vi.fn()
  function Form() {
    const [value, set] = useState('第一题')
    return (
      <form onSubmit={submit}>
        <textarea value={value} onChange={e => set(e.target.value)} />
        <output>{value}</output>
      </form>
    )
  }
  render(
    <>
      <FieldDictation />
      <Form />
    </>
  )
  const el = screen.getByRole('textbox') as HTMLTextAreaElement
  focus(el)
  el.setSelectionRange(1, 2)
  expect(screen.getByText('语音输入')).toBeTruthy()
  act(() => state.send('二'))
  expect(screen.getByText('第二题', { selector: 'output' })).toBeTruthy()
  expect(el.selectionStart).toBe(2)
  expect(submit).not.toHaveBeenCalled()
})
it('avoids duplicate controls and protected fields', () => {
  const { container } = render(
    <>
      <FieldDictation />
      <input type="password" />
      <input autoComplete="one-time-code" />
      <input placeholder="API Key" />
      <textarea data-voice="off" />
      <input readOnly />
    </>
  )
  container.querySelectorAll<HTMLElement>('input,textarea').forEach(el => {
    focus(el)
    expect(screen.queryByText('语音输入')).toBeNull()
  })
})
it('ignores late results when moving between fields or cancelling', () => {
  const { container } = render(
    <>
      <FieldDictation />
      <input />
      <input type="search" />
    </>
  )
  const [a, b] = container.querySelectorAll('input')
  focus(a)
  const old = state.send
  focus(b)
  act(() => old('旧内容'))
  expect(a.value + b.value).toBe('')
  const late = state.send
  fireEvent.click(screen.getByLabelText('关闭语音输入'))
  expect(state.cancel).toHaveBeenCalled()
  act(() => late('已取消'))
  expect(b.value).toBe('')
  fireEvent.click(b)
  expect(screen.getByText('语音输入')).toBeTruthy()
})
it('preserves existing text if the result exceeds maxLength', () => {
  render(
    <>
      <FieldDictation />
      <input maxLength={2} defaultValue="甲" />
    </>
  )
  const el = screen.getByRole('textbox') as HTMLInputElement
  focus(el)
  act(() => state.send('乙丙'))
  expect(el.value).toBe('甲')
  expect(screen.getByRole('alert').textContent).toContain('字数')
})
it('offers system dictation if server STT is unavailable', () => {
  state.ready = false
  render(
    <>
      <FieldDictation />
      <input />
    </>
  )
  focus(screen.getByRole('textbox'))
  expect(screen.getByText('系统听写')).toBeTruthy()
})
