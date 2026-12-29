'use client'
import { useEffect, useState } from 'react'
import { GoalPicker, Origin, takeDraft } from '@/components/tutor/StudyLinks'
import { ReviewButtons } from '@/components/tutor/ReviewTools'
import { Quiz } from '@/components/tutor/StudyEvidence'
import { prepareNoteQuestion, noteQuestion } from '@/lib/note-question'
import { scopedUrl } from '@/lib/workspace-scope'
import { startAskQuestion } from '@/lib/ask-question'
import Link from 'next/link'
import { useTutorProfile } from '@/components/tutor/TutorProfileProvider'
import { notesFor, type Note } from '@/components/tutor/NotebookCapture'

const sources = new Map([
  ['/tutor/chat', '讲题'],
  ['/tutor/materials', '资料架'],
  ['/tutor/knowledge', '知识库'],
  ['/tutor/reading', '阅读'],
  ['/tutor/mistakes', '错题本'],
])
const field = 'rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800'
export default function Notebook() {
  const { activeProfile, loading } = useTutorProfile()
  return loading ? null : (
    <Desk key={activeProfile.id} profile={activeProfile.id} name={activeProfile.name} />
  )
}
function Desk({ profile, name }: { profile: string; name: string }) {
  const [notes, setNotes] = useState<Note[]>([]),
    [draft, setDraft] = useState<Note | null>(null),
    [msg, message] = useState(''),
    [query, search] = useState(''),
    [subject, filter] = useState(''),
    [date, pick] = useState(''),
    [due, onlyDue] = useState(false)
  useEffect(() => {
    try {
      const rows = notesFor(profile).read()
      setNotes(rows)
      const params = new URLSearchParams(location.search)
      const token = params.get('draft')
      const day = params.get('date')
      if (token) {
        const seed = takeDraft(profile, token)
        if (seed) setDraft(seed)
      } else if (day && /^\d{4}-\d\d-\d\d$/.test(day)) {
        setDraft({
          id: crypto.randomUUID(),
          body: '',
          quote: '',
          source: '',
          subject: '未分类',
          due: day,
          done: false,
        })
      }
      if (token || day) {
        const url = new URL(location.href)
        url.searchParams.delete('draft')
        url.searchParams.delete('date')
        history.replaceState(history.state, '', url)
      }
      if (location.hash.startsWith('#note-'))
        requestAnimationFrame(() =>
          document.getElementById(location.hash.slice(1))?.scrollIntoView?.({ block: 'center' })
        )
    } catch {
      message('读取失败，请检查本机存储。')
    }
  }, [profile])
  const now = new Date()
  const today = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, '0'),
    String(now.getDate()).padStart(2, '0'),
  ].join('-')
  const pending = (n: Note) => !!n.due && !n.done && n.due <= today
  const topics = Array.from(new Set(notes.map(n => n.subject)))
  const visible = notes.filter(
    n =>
      (!subject || subject === n.subject) &&
      (!date || date === n.due) &&
      (!due || pending(n)) &&
      (n.body + ' ' + n.quote).toLowerCase().includes(query.trim().toLowerCase())
  )
  function commit(n: Note) {
    try {
      setNotes(
        notesFor(profile).save(
          n,
          notes.find(x => x.id === n.id)
        )
      )
      setDraft(null)
      message('已保存到本机')
      return true
    } catch {
      message('保存失败。请检查存储空间或其他窗口的修改，先保留草稿。')
      return false
    }
  }
  return (
    <div className="h-full overflow-y-auto">
      <div className="lk-study mx-auto max-w-4xl space-y-4 p-5 pb-24">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="lt-eyebrow">
              {name} · 本机笔记 {notes.length} 篇
            </p>
            <h1 className="text-2xl font-bold">笔记与复习</h1>
            <p className="lt-sub">写下今天弄懂的一件事。想过几天再练，就选好复习日再保存。</p>
            <Link href="/tutor/calendar" className="underline text-sm">
              打开学习日历
            </Link>
          </div>
          <button
            className="lt-btn lt-btn-primary"
            disabled={!!draft}
            onClick={() => {
              message('')
              setDraft({
                id: crypto.randomUUID(),
                body: '',
                subject: subject || '未分类',
                quote: '',
                source: '',
                due: date,
                done: false,
              })
            }}
          >
            ＋ 新建笔记
          </button>
        </header>
        <div className="flex flex-wrap items-center gap-2">
          <input
            className={field}
            placeholder="搜索正文或摘录"
            value={query}
            onChange={e => search(e.target.value)}
          />
          <select
            className={field}
            aria-label="科目筛选"
            value={subject}
            onChange={e => filter(e.target.value)}
          >
            <option value="">全部科目</option>
            {topics.map(t => (
              <option key={t}>{t}</option>
            ))}
          </select>
          <label>
            复习日{' '}
            <input
              className={field}
              type="date"
              value={date}
              onChange={e => {
                pick(e.target.value)
                onlyDue(false)
              }}
            />
          </label>
          <button
            aria-pressed={due}
            className={'lt-btn ' + (due ? 'lt-btn-primary' : 'lt-btn-soft')}
            onClick={() => {
              onlyDue(!due)
              pick('')
              filter('')
              search('')
            }}
          >
            到期未复习 · {notes.filter(pending).length}
          </button>
          <button
            className="text-sm underline"
            onClick={() => {
              onlyDue(false)
              pick('')
              filter('')
              search('')
            }}
          >
            全部
          </button>
        </div>
        <div role="status" className="text-sm">
          {msg}
        </div>
        {draft && (
          <form
            className="lt-card space-y-3 p-4"
            onSubmit={e => {
              e.preventDefault()
              commit({ ...draft, subject: draft.subject.trim() || '未分类' })
              filter('')
              search('')
              pick('')
              onlyDue(false)
            }}
          >
            <div className="flex flex-wrap gap-3">
              <label>
                科目{' '}
                <input
                  list="topics"
                  className={field}
                  value={draft.subject}
                  onChange={e => setDraft({ ...draft, subject: e.target.value })}
                />
              </label>
              <datalist id="topics">
                {topics.map(t => (
                  <option key={t}>{t}</option>
                ))}
              </datalist>
              <label>
                复习日{' '}
                <input
                  type="date"
                  className={field}
                  value={draft.due}
                  onChange={e => setDraft({ ...draft, due: e.target.value, done: false })}
                />
              </label>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={!!draft.repeat}
                onChange={e => setDraft({ ...draft, repeat: e.target.checked, done: false })}
              />
              自动安排下次复习（先选复习日，再根据练习结果调整）
            </label>
            <GoalPicker profile={profile} note={draft} change={setDraft} />
            {draft.quote && (
              <blockquote className="max-h-40 overflow-auto whitespace-pre-wrap break-words border-l-2 pl-3">
                {draft.quote}
              </blockquote>
            )}
            <textarea
              autoFocus
              rows={6}
              className={field + ' w-full'}
              placeholder="写下你的理解，或留一个下次要回答的问题…"
              value={draft.body}
              onChange={e => setDraft({ ...draft, body: e.target.value })}
            />
            <button
              className="lt-btn lt-btn-primary"
              disabled={(!draft.body.trim() && !draft.quote) || (!!draft.repeat && !draft.due)}
              type="submit"
            >
              保存
            </button>
            <button
              type="button"
              className="lt-btn lt-btn-soft ml-2"
              onClick={() => setDraft(null)}
            >
              取消
            </button>
          </form>
        )}
        {!visible.length && !draft && (
          <div className="lt-card p-6">
            {notes.length ? (
              '没找到笔记。试试只搜一个词，或清除筛选条件。'
            ) : (
              <>
                去{' '}
                <Link className="underline" href="/tutor/chat">
                  讲题
                </Link>{' '}
                或{' '}
                <Link className="underline" href="/tutor/materials">
                  资料架
                </Link>{' '}
                选中文字，点击「摘录到笔记本」，再为摘录设置复习日。
              </>
            )}
          </div>
        )}
        {visible.map(n => (
          <article
            id={'note-' + encodeURIComponent(n.id)}
            key={n.id}
            className="lt-card space-y-3 break-words p-5"
          >
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <strong>{n.subject}</strong>
              <Origin note={n} />
              {n.due && (
                <Link className="underline" href={'/tutor/calendar?date=' + n.due}>
                  查看当天
                </Link>
              )}
              {sources.has(n.source) && (
                <Link className="underline" href={n.source}>
                  来源 · {sources.get(n.source)}
                </Link>
              )}
              {n.due && (
                <span className={pending(n) ? 'text-orange-700' : ''}>
                  {n.due} · {n.done ? '已复习' : pending(n) ? '到期' : '待复习'}
                </span>
              )}
            </div>
            {n.quote && (
              <blockquote className="whitespace-pre-wrap border-l-2 border-teal-500 pl-3 text-sm">
                {n.quote}
              </blockquote>
            )}
            <p className="whitespace-pre-wrap">{n.body}</p>
            {!draft && <Quiz note={n} profile={profile} save={commit} />}
            <div className="flex flex-wrap gap-2">
              <button
                disabled={!!draft}
                className="lt-btn lt-btn-soft"
                onClick={() => {
                  message('')
                  setDraft(n)
                }}
              >
                编辑笔记和复习日期
              </button>
              {n.due && (
                <ReviewButtons note={n} profile={profile} disabled={!!draft} save={commit} />
              )}
              <button type="button" disabled={!!draft} className="lt-btn lt-btn-soft" onClick={() => {
                try {
                  const path = prepareNoteQuestion(profile, n.id)
                  startAskQuestion()
                  window.location.assign(scopedUrl(path))
                } catch {
                  message('暂时无法打开讲题。可在更多操作中复制笔记。')
                }
              }}>用这条笔记提问</button>
              <details className="text-sm">
                <summary className="cursor-pointer py-2">更多操作</summary>
                <button type="button" className="lt-btn lt-btn-soft" onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(noteQuestion(n))
                    message('已复制，可以粘贴到对话框。')
                  } catch {
                    message('复制失败，请手动选择笔记内容。')
                  }
                }}>复制提问内容</button>
                <Link className="lt-btn lt-btn-soft" href="/tutor/chat">打开讲题页</Link>
              </details>
            </div>
          </article>
        ))}
      </div>
    </div>
  )
}
