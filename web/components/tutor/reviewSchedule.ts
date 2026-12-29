import type { Note } from './NotebookCapture'
import type { WeakKnowledgePoint } from '@/lib/tutor-study-api'
export function shift(date: string, days: number) {
  const d = new Date(date + 'T12:00:00')
  d.setDate(d.getDate() + days)
  return localDay(d)
}
export function localDay(d = new Date()) {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-')
}
export function review(
  n: Note,
  rating: 'again' | 'ok' | 'easy',
  weak: WeakKnowledgePoint[],
  today = localDay()
): Note {
  const log = n.reviews || []
  const step = n.step || 0
  const match = weak.find(
    w =>
      w.title.trim().length >= 2 &&
      [n.goal?.title, n.body, n.quote].some(s => s?.includes(w.title.trim())) &&
      (!w.subject || !n.goal?.subject || w.subject === n.goal.subject)
  )
  const hard = !!match && (match.mistake_count > 0 || match.mastery_level < 2)
  const interval = [1, 3, 7, 14, 30][Math.min(step, 4)]
  const days =
    rating === 'again'
      ? 1
      : hard
        ? Math.max(1, Math.floor(interval / 2))
        : rating === 'easy'
          ? interval * 2
          : interval
  const base = n.due > today ? n.due : today
  return {
    ...n,
    done: false,
    due: shift(base, days),
    step: rating === 'again' ? 0 : Math.min(4, step + 1),
    reason:
      rating === 'again'
        ? '需要再练'
        : hard
          ? '薄弱点 · ' + match.title
          : rating === 'easy'
            ? '熟练巩固'
            : '间隔复习',
    reviews: [...log, { date: today, due: n.due, step, reason: n.reason, rating }],
  }
}
