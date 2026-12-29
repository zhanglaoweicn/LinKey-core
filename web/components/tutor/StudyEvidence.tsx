'use client'
import { useState } from 'react'
import Link from 'next/link'
import { learningStep, originalSession } from './learningPath'
import { scopedUrl } from '@/lib/workspace-scope'
import { useFeatureFlags } from '@/hooks/useFeatureFlags'
import {
  answerPracticeQuestion,
  generatePracticeQuestions,
  type BankEntry,
} from '@/lib/tutor-study-api'
import { localDay, review, shift } from './reviewSchedule'
import { useLinkedNotes, noteHref } from './StudyLinks'
import type { Note } from './NotebookCapture'
export function NextPractice({ note }: { note: Note }) {
  const flags = useFeatureFlags()
  if (note.done) return null
  const step = learningStep(note)
  if (step === 'start' || step === 'recall') return null
  const session = originalSession(note)
  return (
    <aside className="my-2 rounded-xl bg-[var(--lt-surface-2)] p-3 text-sm leading-relaxed">
      {step === 'relearn' ? (
        <>
          <strong>先停下来，回看关键一步。</strong> 连续两次没答对，找一找从哪里开始不确定。
          {session ? <Link className="lt-link ml-2" href={scopedUrl('/tutor/chat/' + session)}>回看原讲解 →</Link>
            : note.source === '/tutor/mistakes' && note.quote ? (
              <Link className="lt-link ml-2" href={'/tutor/boost?kp=' + encodeURIComponent(note.quote)}>回看同类错题 →</Link>
            ) : flags.knowledgeMicroLessons ? <Link className="lt-link ml-2" href="/tutor/knowledge-lessons">找一节微课 →</Link>
            : <Link className="lt-link ml-2" href="/tutor/knowledge-map">查看知识地图 →</Link>}
        </>
      ) : step === 'retry' ? '先检查条件和第一步，试着自己改一次。'
        : step === 'recovered' ? '这次改对了！说说是哪一步发生了变化，下次再独立做一遍。'
        : '最近三次都答对了。换一个条件，想想原来的方法还适用吗？'}
    </aside>
  )
}

export function Quiz({
  profile,
  note,
  save,
  inline = false,
}: {
  profile: string
  note: Note
  inline?: boolean
  save: (n: Note) => boolean
}) {
  const { tutorPracticeCenter } = useFeatureFlags()
  const [q, set] = useState<BankEntry>(),
    [answer, type] = useState(''),
    [busy, wait] = useState(false),
    [msg, say] = useState(''),
    [graded, finish] = useState(false)
  if (!tutorPracticeCenter) return <NextPractice note={note} />
  const lastTest = note.tests?.at(-1)
  async function run() {
    wait(true)
    say('')
    try {
      if (!q || graded) {
        const result = await generatePracticeQuestions({
          child_id: profile,
          topic: (note.id.startsWith('lesson-') ? note.quote || note.body
            : note.goal?.title || note.body || note.quote).slice(0, 300),
          subject: note.goal?.subject,
          count: 1,
        })
        if (!result.entries?.length) throw Error('没有通过校验的题目，请调整笔记或重试。')
        set(result.entries[0])
        type('')
        finish(false)
        return
      }
      const result = await answerPracticeQuestion(q.id, answer.trim(), { childId: profile })
      finish(true)
      if (result.ungraded || typeof result.correct !== 'boolean') {
        say(result.message || '本题需要人工核对，不计入成绩。')
        return
      }
      const correct = result.correct,
        date = localDay()
      const next = review({ ...note, due: date, repeat: true }, correct ? 'ok' : 'again', [], date)
      const event = next.reviews?.at(-1)
      if (event) event.quiz = true
      const saved = save({
        ...next,
        completedOn: undefined,
        tests: [...(note.tests || []), { date, correct, id: q.id }],
      })
      say(
        (correct ? '回答正确。' : '再想想，参考答案：' + q.correct_answer + '。') +
          (saved ? '下次复习 ' + next.due : '题库已记录，笔记未同步，请刷新核对。') +
          ' ' +
          (q.explanation || '')
      )
    } catch (e) {
      say(e instanceof Error ? e.message : '暂时无法处理，请重试。')
    } finally {
      wait(false)
    }
  }
  return (
    <>
    <NextPractice note={note} />
    <details open={inline || undefined} className="rounded-xl border p-3 text-sm">
      <summary className="cursor-pointer font-medium">{inline ? '换一道题，自己试试' : '做一道自测题'}</summary>
      <p className="my-2">
        出题会将题目、目标或笔记的前 300 字发给配置的模型。批改后自动安排复习。
      </p>
      {q && (
        <div className="my-2 space-y-2 whitespace-pre-wrap">
          <strong>{q.question}</strong>
          {Object.entries(q.options || {}).map(([k, v]) => (
            <button
              disabled={graded || busy}
              key={k}
              aria-pressed={answer === k}
              className={
                'block rounded-lg border p-2 text-left ' +
                (answer === k ? 'bg-teal-100 text-black' : '')
              }
              onClick={() => type(k)}
            >
              {k} · {v}
            </button>
          ))}
          {!Object.keys(q.options || {}).length && (
            <input
              aria-label="我的答案"
              value={answer}
              disabled={graded || busy}
              onChange={e => type(e.target.value)}
              className="block w-full rounded-lg border p-2"
            />
          )}
        </div>
      )}
      <button
        disabled={busy || (!!q && !graded && !answer.trim())}
        className="lt-btn lt-btn-soft"
        onClick={() => void run()}
      >
        {busy ? '处理中…' : !q ? '出一道题' : graded ? '再来一题' : '提交批改'}
      </button>
      <p role="status">{msg}</p>
      {graded && q && lastTest?.id === q.id && !note.done && note.due && (
        <Link className="lt-link mt-2 inline-block" href={'/tutor/calendar?date=' + note.due}>
          {lastTest.correct ? '下次试着独立讲一遍' : '下次先看错在哪一步'} · 查看复习安排 →
        </Link>
      )}
    </details>
    </>
  )
}
export function mastery(n: Note) {
  const recent = n.tests?.slice(-5) || []
  const right = recent.filter(x => x.correct).length
  return {
    right,
    total: recent.length,
    label: !recent.length
      ? '未测'
      : !recent.at(-1)?.correct
        ? '需巩固'
        : recent.length >= 3 && right / recent.length >= 0.8
          ? '较稳定'
          : '练习中',
  }
}
export function MasteryMap({ profile }: { profile: string }) {
  const notes = useLinkedNotes(profile)
  const rows = notes
    .map(n => ({ n, ...mastery(n) }))
    .sort((a, b) => Number(b.label === '需巩固') - Number(a.label === '需巩固'))
  return (
    <details className="my-2 text-sm">
      <summary className="cursor-pointer font-bold">
        笔记掌握度 · {rows.filter(r => r.label === '需巩固').length} 项需巩固
      </summary>
      <p>每条笔记看最近 5 次实测。至少 3 次、正确率达到 80% 且最近答对为较稳定。自评不计分。</p>
      <div className="grid max-h-48 gap-2 overflow-auto py-2 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map(({ n, label, right, total }) => (
          <Link key={n.id} className="rounded-xl border p-2" href={noteHref(n.id)}>
            <div className="truncate">{n.goal?.title || n.body || n.quote}</div>
            <span>
              {label} {total ? right + '/' + total : ''}
            </span>
            <div className="mt-1 h-1 rounded bg-slate-200">
              <div
                className={
                  'h-full rounded ' + (label === '需巩固' ? 'bg-orange-500' : 'bg-teal-600')
                }
                style={{ width: (total ? (100 * right) / total : 0) + '%' }}
              />
            </div>
          </Link>
        ))}
        {!rows.length && <Link href="/tutor/notebook">先创建笔记并完成自测 →</Link>}
      </div>
    </details>
  )
}
export function Daily({ profile, expanded }: { profile: string; expanded?: boolean }) {
  const notes = useLinkedNotes(profile)
  const [date, pick] = useState(() => localDay())
  const tests = notes.flatMap(n => n.tests || []).filter(x => x.date === date)
  const studied = notes.filter(
    n =>
      n.completedOn === date ||
      n.reviews?.some(r => r.date === date) ||
      n.tests?.some(t => t.date === date)
  )
  const wrong = studied.filter(n => n.tests?.some(x => x.date === date && !x.correct))
  const tomorrow = shift(date, 1)
  return (
    <details open={expanded} className="lt-card my-3 p-4 text-sm">
      <summary className="cursor-pointer font-bold">
        笔记复习明细 · {date} · {studied.length} 条
      </summary>
      <div className="my-2 flex items-center gap-2">
        <button onClick={() => pick(shift(date, -1))}>前一天</button>
        <input
          aria-label="日报日期"
          type="date"
          value={date}
          max={localDay()}
          onChange={e => {
            if (e.target.value && e.target.value <= localDay()) pick(e.target.value)
          }}
        />
        <button onClick={() => pick(localDay())}>今天</button>
      </div>
      <p>
        笔记自测 {tests.length} 题，答对 {tests.filter(x => x.correct).length} 题。
        {wrong.length
          ? '建议回顾以下错题对应的笔记。'
          : studied.length
            ? '试着脱离笔记复述今天的内容。'
            : '当天还没有笔记学习记录。'}
      </p>
      {studied.map(n => (
        <Link key={n.id} className="my-1 block truncate underline" href={noteHref(n.id)}>
          {wrong.includes(n) ? '曾答错' : '已练'} · {n.body || n.quote}
        </Link>
      ))}
      <Link className="font-medium" href={'/tutor/calendar?date=' + tomorrow}>
        查看次日安排 →
      </Link>
    </details>
  )
}
