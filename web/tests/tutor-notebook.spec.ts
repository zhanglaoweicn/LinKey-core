import { beforeEach, expect, it } from 'vitest'
import { notesFor } from '@/components/tutor/NotebookCapture'
const note = {
  id: '1',
  body: '复习',
  subject: '数学',
  quote: '',
  source: '',
  due: '2026-12-27',
  done: false,
}
beforeEach(() => localStorage.clear())
it('isolates profiles and persists completion', () => {
  const a = notesFor('a')
  a.save(note)
  expect(notesFor('b').read()).toEqual([])
  a.save({ ...note, done: true }, note)
  expect(notesFor('a').read()[0].done).toBe(true)
})
it('preserves later captures and rejects stale edits', () => {
  const a = notesFor('a')
  a.save(note)
  a.save({ ...note, id: '2' })
  a.save({ ...note, done: true }, note)
  expect(() => a.save(note, note)).toThrow('changed')
  expect(a.read()).toHaveLength(2)
})
it('does not overwrite malformed storage', () => {
  const key = 'linktutor.notes.v1:a'
  localStorage.setItem(key, '[null]')
  expect(() => notesFor('a').save(note)).toThrow()
  expect(localStorage.getItem(key)).toBe('[null]')
})
