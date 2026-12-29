'use client'
import { useEffect, useRef, useState } from 'react'
import { readingConsent } from '@/lib/tutor-profile-api'
import { useTutorProfile } from './TutorProfileProvider'

export function StudentPad({
  approve,
  close,
}: {
  approve: boolean
  close: (message?: string) => void
}) {
  const { activeProfile: p, refresh } = useTutorProfile()
  const [digits, set] = useState('')
  const [first, remember] = useState('')
  const [busy, wait] = useState(false)
  const [error, say] = useState('')
  const modal = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    modal.current?.showModal()
  }, [])
  async function confirm() {
    if (busy || digits.length !== 6) return
    if (!approve && !first) {
      remember(digits)
      set('')
      say('')
      return
    }
    if (!approve && digits !== first) {
      remember('')
      set('')
      say('两次不一样，请重新设置。')
      return
    }
    wait(true)
    try {
      const res = await readingConsent(p.id, approve ? 'approve' : 'lock', digits)
      set('')
      remember('')
      if (!res.ok) {
        say(res.error || '请稍后重试。')
        return
      }
      await refresh()
      close(approve ? '已同意，阅读求助改为需要时展开。' : '已上锁。家长不能单独打开。')
    } catch {
      say('请刷新后确认是否保存。')
    } finally {
      wait(false)
    }
  }
  return (
    <dialog
      ref={modal}
      onCancel={e => {
        e.preventDefault()
        if (!busy) close()
      }}
      aria-label="学生隐私口令"
      className="m-auto w-[410px] max-w-[95vw] max-h-[94vh] overflow-auto rounded-2xl p-5 backdrop:bg-slate-950/50"
    >
      <h2 className="text-lg font-bold">
        {p.name} ·{' '}
        {approve ? '同意恢复阅读求助？' : first ? '再点一次刚才的口令' : '设置学生隐私锁'}
      </h2>
      <p className="mt-2 text-sm leading-6">
        {approve
          ? '同意后，家长可以重新看到以前的提问、原页和回复。以后需要时再展开求助。'
          : '自己选 6 位数字，别让别人看到。确认后隐藏提问和旧对话。请牢记，忘记后家长也不能重置。'}
      </p>
      <div
        aria-live="polite"
        aria-label={'已输入' + digits.length + '位'}
        className="text-center text-xl my-2 tracking-[.35em]"
      >
        {'●'.repeat(digits.length)}
        {'○'.repeat(6 - digits.length)}
      </div>
      {error && (
        <p role="alert" className="text-red-700 text-sm">
          {error}
        </p>
      )}
      <fieldset disabled={busy} className="grid grid-cols-3 gap-2 my-3">
        {[1, 2, 3, 4, 5, 6, 7, 8, 9].map(i => (
          <button
            key={i}
            className="rounded-xl bg-slate-100 hover:bg-blue-100 h-11 text-lg font-semibold"
            onClick={() => set((digits + i).slice(0, 6))}
          >
            {i}
          </button>
        ))}
        <button onClick={() => set('')}>清空</button>
        <button
          className="rounded-xl bg-slate-100 h-11 text-lg font-semibold"
          onClick={() => set((digits + '0').slice(0, 6))}
        >
          0
        </button>
        <button onClick={() => set(digits.slice(0, -1))}>退一位</button>
      </fieldset>
      <div className="flex justify-between gap-2">
        <button className="lt-btn lt-btn-soft" disabled={busy} onClick={() => close()}>
          {approve ? '继续隐藏' : '取消'}
        </button>
        <button
          className="lt-btn lt-btn-primary"
          disabled={digits.length !== 6 || busy}
          onClick={confirm}
        >
          {approve ? '我同意恢复并分享历史' : first ? '确认隐藏并上锁' : '下一步'}
        </button>
      </div>
    </dialog>
  )
}

export function LockedPreference({ parent, open }: { parent: boolean; open: () => void }) {
  const { activeProfile: p, refresh } = useTutorProfile()
  const [busy, wait] = useState(false)
  const [message, say] = useState('')
  async function change() {
    wait(true)
    try {
      const res = await readingConsent(p.id, parent ? 'request' : 'decline')
      if (!res.ok) {
        say(res.error || '请稍后重试。')
        return
      }
      await refresh()
      say(parent ? '已发送。请让学生自己决定。' : '已拒绝，继续隐藏。')
    } catch {
      say('请刷新后重试。')
    } finally {
      wait(false)
    }
  }
  return (
    <div className="rounded-xl bg-slate-100 p-4 text-sm leading-6">
      <strong>学生隐私锁已开启</strong>
      <p>
        {parent
          ? '只有学生本人同意后，才能恢复阅读求助和历史对话。请尊重孩子的选择。'
          : p.consent_requested
            ? '家长希望恢复阅读求助。你可以拒绝或以后再决定。'
            : '以前的对话仍保留。只有你同意后，家长才可以再看到。'}
      </p>
      <div className="flex gap-2 flex-wrap mt-2">
        {parent ? (
          p.consent_requested ? (
            <span>已请求，等待学生决定</span>
          ) : (
            <button disabled={busy} className="lt-btn lt-btn-soft" onClick={change}>
              请求学生同意
            </button>
          )
        ) : (
          <>
            {p.consent_requested && (
              <button disabled={busy} className="lt-btn lt-btn-primary" onClick={change}>
                拒绝并继续隐藏
              </button>
            )}
            <button disabled={busy} className="lt-btn lt-btn-soft" onClick={open}>
              查看恢复选项
            </button>
          </>
        )}
      </div>
      <p role="status">{message}</p>
    </div>
  )
}
