import { notesFor, type Note } from '@/components/tutor/NotebookCapture'

const key = 'linkey.note-question.v1'

export function noteQuestion(n: Note) {
  return ['请围绕以下笔记逐题提问，等我回答再讲解。', n.quote, n.body].filter(Boolean).join('\n')
}

// Store only a one-time reference. No note content in URLs or clipboard.
export function prepareNoteQuestion(owner: string, id: string) {
  const token = crypto.randomUUID()
  sessionStorage.setItem(key, JSON.stringify({ token, owner, id, at: Date.now() }))
  return '/tutor/chat?noteBridge=' + token
}

export function takeNoteQuestion(owner: string, token: string) {
  try {
    const ref = JSON.parse(sessionStorage.getItem(key) || 'null')
    if (!token || ref?.token !== token) return null
    sessionStorage.removeItem(key)
    const age = Date.now() - ref.at
    if (!owner || owner !== ref.owner || !Number.isSafeInteger(ref.at) || age < 0 || age > 120000) return null
    const note = notesFor(owner).read().find(n => n.id === ref.id)
    return note ? { owner, text: noteQuestion(note), href: '/tutor/notebook#note-' + encodeURIComponent(note.id) } : null
  } catch {
    return null
  }
}
