import { it, expect } from 'vitest'
import { review, shift } from '@/components/tutor/reviewSchedule'
import { notesFor } from '@/components/tutor/NotebookCapture'
const note = {
  id: '1',
  subject: '综合',
  body: '三角函数练习',
  quote: '',
  source: '',
  due: '2028-02-28',
  done: false,
  repeat: true,
}
it('advances across leap day and records the actual review date', () => {
  const n = review(note, 'ok', [], note.due)
  expect(n.due).toBe('2028-02-29')
  expect(review(n, 'ok', [], n.due).due).toBe('2028-03-03')
  expect(n.reviews?.[0].date).toBe(note.due)
  expect(shift('2027-12-31', 1)).toBe('2028-01-01')
})
it('shortens intervals for matching weak points and resets after difficulty', () => {
  const n = { ...note, step: 2 }
  const weak = {
    kp_id: 'k',
    subject: 'math',
    title: '三角函数',
    mistake_count: 2,
    mastery_level: 1,
    error_tags: [],
  }
  expect(review(n, 'ok', [weak], '2028-03-01').due).toBe('2028-03-04')
  expect(review(n, 'ok', [{ ...weak, title: '动量' }], '2028-03-01').due).toBe('2028-03-08')
  expect(review(n, 'again', [], '2028-03-01')).toMatchObject({ step: 0, due: '2028-03-02' })
  expect(review(n, 'easy', [], '2028-03-01').due).toBe('2028-03-15')
})
it('notifies the dashboard for a batch without crossing profiles', () => {
  let calls = 0
  const listener = () => calls++
  window.addEventListener('lt-notes', listener)
  notesFor('batch').insert([note, { ...note, id: '2' }])
  window.removeEventListener('lt-notes', listener)
  expect(calls).toBe(1)
  expect(notesFor('batch').read()).toHaveLength(2)
  expect(notesFor('else').read()).toHaveLength(0)
})
