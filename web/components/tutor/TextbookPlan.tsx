'use client'
import { useRef, useState } from 'react'
import { useRouter } from 'next/navigation'
import { useFeatureFlags } from '@/hooks/useFeatureFlags'
import { createTextbookPlan, previewTextbook, type StudyPlan } from '@/lib/tutor-study-api'
import { notesFor } from './NotebookCapture'
import { localDay, shift } from './reviewSchedule'

export default function TextbookPlan({
  profile,
  id,
  name,
}: {
  profile: string
  id: string
  name: string
}) {
  const { tutorLearningPlan } = useFeatureFlags()
  const dialog = useRef<HTMLDialogElement>(null)
  const router = useRouter()
  const [text, edit] = useState('')
  const [start, date] = useState('')
  const [busy, set] = useState(false)
  const [error, warn] = useState('')
  const [plan, remember] = useState<StudyPlan>()
  if (!tutorLearningPlan || !/\.(pdf|txt|md)$/i.test(name)) return null
  const goals = Array.from(
    new Set(
      text
        .split('\n')
        .map(x => x.trim())
        .filter(Boolean)
    )
  )
  async function run(create: boolean) {
    set(true)
    warn('')
    try {
      if (!create) {
        const data = await previewTextbook(profile, id)
        edit(data.objectives.join('\n'))
        return
      }
      const store = notesFor(profile)
      store.read()
      const result =
        plan || (await createTextbookPlan(profile, name.slice(0, 75) + ' · 自学', goals)).plan
      remember(result)
      if (!result?.objectives?.length) throw Error('未收到学习目标，请到计划页检查')
      store.insert(
        result.objectives.map((o, i) => ({
          id: crypto.randomUUID(),
          material: { id, name },
          goal: { id: o.id, plan: result.id, title: o.title, subject: o.subject },
          subject: o.subject || '综合',
          body: o.title,
          quote: name,
          source: '/tutor/materials',
          due: shift(start, i),
          done: false,
          repeat: true,
        }))
      )
      dialog.current?.close()
      router.push('/tutor/plan?plan=' + encodeURIComponent(result.id))
    } catch (e) {
      warn(e instanceof Error ? e.message : '操作失败，请重试')
    } finally {
      set(false)
    }
  }
  return (
    <>
      <button
        className="lt-btn lt-btn-soft lt-btn-sm"
        onClick={() => {
          date(localDay())
          dialog.current?.showModal()
        }}
      >
        教材计划
      </button>
      <dialog
        ref={dialog}
        className="m-auto w-[min(92vw,32rem)] rounded-2xl p-5 text-slate-800 backdrop:bg-black/30"
        onCancel={e => {
          if (busy) e.preventDefault()
        }}
      >
        <div className="space-y-4 text-sm">
          <h2 className="text-lg font-bold break-all">{name}</h2>
          <p>
            生成草稿会将最多 12,000 字教材摘录发送给已配置的模型。PDF 抽取最多 12
            页，文本取开头。也可直接手写目标。
          </p>
          <button
            disabled={busy || !!plan}
            className="lt-btn lt-btn-soft"
            onClick={() => void run(false)}
          >
            用 AI 生成草稿
          </button>
          <textarea
            disabled={busy || !!plan}
            value={text}
            onChange={e => edit(e.target.value)}
            rows={7}
            placeholder="每行一个目标，最多 8 个，每项最多 100 字"
            className="w-full rounded-xl border p-3"
          />
          <label>
            开始日期{' '}
            <input type="date" value={start} disabled={busy} onChange={e => date(e.target.value)} />
          </label>
          <p>每天安排一个目标，自动创建关联笔记。每次自评后安排下一轮复习。</p>
          <p role="status">
            {busy ? '处理中…' : error ? (plan ? '计划已创建，排期未完成。' : '') + error : ''}
          </p>
          <button
            className="lt-btn lt-btn-primary"
            disabled={
              busy || !start || !goals.length || goals.length > 8 || goals.some(x => x.length > 100)
            }
            onClick={() => void run(true)}
          >
            {plan ? '重试排期' : '创建计划并排期'}
          </button>
          <button className="ml-3" disabled={busy} onClick={() => dialog.current?.close()}>
            关闭
          </button>
        </div>
      </dialog>
    </>
  )
}
