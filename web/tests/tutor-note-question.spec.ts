import { it, expect, afterEach, vi } from 'vitest'
import { notesFor } from '@/components/tutor/NotebookCapture'
import { prepareNoteQuestion, takeNoteQuestion } from '@/lib/note-question'

function prepare() {
  notesFor('first').insert([{
    id: 'note-1', subject: '数学', body: '我想知道为什么', quote: '三角形内角和',
    due: '', done: false, source: '/tutor/chat',
  }])
  const path = prepareNoteQuestion('first', 'note-1')
  expect(path).not.toContain('三角形')
  expect(JSON.stringify(sessionStorage)).not.toContain('我想知道为什么')
  return new URL(path, 'https://local.test').searchParams.get('noteBridge')!
}

afterEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  vi.useRealTimers()
})

it('prefills once and points back to the same note', () => {
  const token = prepare()
  const note = takeNoteQuestion('first', token)
  expect(note?.text).toContain('三角形内角和\n我想知道为什么')
  expect(note?.href).toBe('/tutor/notebook#note-note-1')
  expect(takeNoteQuestion('first', token)).toBeNull()
})
it('does not disclose a note after switching profiles', () => {
  expect(takeNoteQuestion('second', prepare())).toBeNull()
})
it('ignores expired transfers', () => {
  vi.useFakeTimers()
  const token = prepare()
  vi.advanceTimersByTime(120001)
  expect(takeNoteQuestion('first', token)).toBeNull()
})
