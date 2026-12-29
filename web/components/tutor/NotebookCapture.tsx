'use client'
import { useEffect, useState } from 'react'
import { usePathname } from 'next/navigation'
import Link from 'next/link'

export type Note = {
  material?: { id: string; name: string }
  tests?: { date: string; correct: boolean; id: string }[]
  repeat?: boolean
  step?: number
  reason?: string
  completedOn?: string
  reviews?: {
    date: string
    due: string
    step: number
    reason?: string
    rating: string
    quiz?: boolean
  }[]
  goal?: { subject?: string; plan: string; id: string; title: string }
  id: string
  subject: string
  body: string
  quote: string
  source: string
  due: string
  done: boolean
}
export function notesFor(profile: string) {
  const key = 'linktutor.notes.v1:' + profile
  function read(): Note[] {
    const data = JSON.parse(localStorage.getItem(key) ?? '[]')
    if (
      !Array.isArray(data) ||
      !data.every(
        n =>
          n &&
          ['id', 'subject', 'body', 'quote', 'source', 'due'].every(
            k => typeof n[k] === 'string'
          ) &&
          typeof n.done === 'boolean'
      )
    )
      throw Error('invalid notes')
    return data
  }
  function save(note: Note, original?: Note) {
    const all = read(),
      current = all.find(n => n.id === note.id)
    if (JSON.stringify(original) !== JSON.stringify(current)) throw Error('changed')
    const next = [note, ...all.filter(n => n.id !== note.id)]
    localStorage.setItem(key, JSON.stringify(next))
    window.dispatchEvent(new Event('lt-notes'))
    return next
  }
  function insert(rows: Note[]) {
    const next = [...rows, ...read()]
    localStorage.setItem(key, JSON.stringify(next))
    window.dispatchEvent(new Event('lt-notes'))
  }
  return { read, save, insert }
}
export function Capture({ profile }: { profile: string }) {
  const path = usePathname()
  const [quote, setQuote] = useState('')
  const [status, setStatus] = useState('')
  useEffect(() => {
    function select() {
      const s = window.getSelection(),
        main = document.getElementById('lk-main')
      setQuote(
        main?.contains(s?.anchorNode ?? null) && main.contains(s?.focusNode ?? null)
          ? (s?.toString().trim() ?? '')
          : ''
      )
      setStatus('')
    }
    document.addEventListener('selectionchange', select)
    return () => document.removeEventListener('selectionchange', select)
  }, [])
  if (
    !quote ||
    ![
      '/tutor/chat',
      '/tutor/materials',
      '/tutor/reading',
      '/tutor/knowledge',
      '/tutor/mistakes',
    ].includes(path)
  )
    return null
  return (
    <div
      className="absolute bottom-5 right-5 z-40 rounded-xl bg-white p-2 text-sm text-slate-800 shadow-lg"
      onMouseDown={e => e.preventDefault()}
    >
      {status === 'ok' ? (
        <Link href="/tutor/notebook">已摘录 · 打开笔记本 →</Link>
      ) : (
        <button
          className="lt-btn lt-btn-soft"
          onClick={() => {
            try {
              notesFor(profile).save({
                id: crypto.randomUUID(),
                subject: '未分类',
                quote,
                body: '',
                source: path,
                due: '',
                done: false,
              })
              setStatus('ok')
            } catch {
              setStatus('保存失败，请检查本机存储')
            }
          }}
        >
          {status || '摘录到笔记本'}
        </button>
      )}
    </div>
  )
}
