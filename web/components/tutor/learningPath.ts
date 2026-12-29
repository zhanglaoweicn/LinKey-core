import type { Note } from './NotebookCapture'
import { shift } from './reviewSchedule'

export function learningStep(note: Note) {
  const last = note.tests?.at(-1)?.correct
  const prior = note.tests?.at(-2)?.correct
  if (last === false) return prior === false ? 'relearn' : 'retry'
  if (last === true) {
    if (prior === false) return 'recovered'
    if (note.tests!.length >= 3 && note.tests!.slice(-3).every(t => t.correct)) return 'extend'
    return 'recall'
  }
  return 'start'
}

export function reviewOrder(n: Note, remember: boolean) {
  if (!remember) return 0
  const step = learningStep(n)
  return step === 'relearn' ? 3 : step === 'retry' ? 2 : step === 'recovered' ? 1 : 0
}

export function reviewPrompt(n: Note, remember: boolean, style?: string) {
  const step = remember ? learningStep(n) : 'start'
  if (step === 'relearn') return '这条连续两次没答对。先看例子，找出卡住的第一步。'
  if (step === 'retry') return '上次这条没答对。先说说题目给了哪些条件，再试一次。'
  if (step === 'recovered') return '上次已经改对了。今天合上笔记，试着独立讲一遍。'
  if (step === 'extend') return '最近三次都答对了。试着换个条件，看看方法还适用吗？'
  if (style === '先做题') return '先独立做一道题，再对照思路。'
  if (style === '先看例子') return '先看一个例子，再自己试一次。'
  return '先凭记忆讲出关键一步，再打开笔记核对。'
}

export function daySummary(notes: Note[], day: string) {
  const tomorrow = shift(day, 1)
  const studied = notes.filter(n => n.completedOn === day || n.reviews?.some(r => r.date === day)
    || n.tests?.some(t => t.date === day))
  const graded = studied.flatMap(n => n.tests ?? []).filter(t => t.date === day && typeof t.correct === 'boolean')
  const retry = studied.filter(n => !n.done && n.tests?.at(-1)?.date === day && n.tests.at(-1)?.correct === false)
  const recovered = studied.filter(n => n.tests?.at(-1)?.date === day && learningStep(n) === 'recovered')
  const scheduled = notes.filter(n => !n.done && n.due === tomorrow)
  return { studied: studied.length, attempts: graded.length, right: graded.filter(t => t.correct).length,
    retry, recovered: recovered.length, tomorrow, scheduled: scheduled.length }
}

export function familyAdvice(notes: Note[], today: string, band: string) {
  const start = shift(today, -6)
  const recent = notes.filter(n => {
    const date = n.tests?.at(-1)?.date
    return !n.done && date && date >= start && date <= today
  })
  const younger = band === 'primary_low' || band === 'primary_high'
  if (recent.some(n => learningStep(n) === 'relearn' && (n.tests?.at(-2)?.date ?? '') >= start))
    return younger ? '同一条笔记连续两次没答对。先不加题，和孩子画一画题里的数量关系。'
      : '同一条笔记连续两次没答对。先暂停加题，问问孩子从哪一步开始拿不准，再一起回看例题。'
  const missed = recent.filter(n => n.tests?.at(-1)?.correct === false).length
  if (missed) return '有 ' + missed + ' 条笔记上次没答对。复习时，可以请孩子说说哪一步还不确定。'
  if (recent.some(n => learningStep(n) === 'recovered' && (n.tests?.at(-2)?.date ?? '') >= start))
    return '有题目从答错到答对了。先肯定这次进步，再问孩子这次换了什么办法。'
  return younger ? '让孩子挑一道练过的题，用画图或身边的物品讲给你听。'
    : '请孩子挑一道练过的题，说说换一个条件后，原来的方法还能不能用。'
}

// ChatMessageList stores the session and answer IDs together in a URL-safe note key.
export function originalSession(note: Note) {
  if (note.source !== '/tutor/chat' || !note.id.startsWith('lesson-')) return null
  try {
    const raw = note.id.slice(7).replace(/__|_p/g, part => part === '__' ? '_' : '%')
    const pair = JSON.parse(decodeURIComponent(raw))
    if (!Array.isArray(pair) || pair.length !== 2) return null
    const id = pair[0]
    return typeof id === 'string' && /^[a-zA-Z0-9_-]+$/.test(id) ? id : null
  } catch {
    return null
  }
}
