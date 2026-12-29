'use client'
import { useState, useEffect, type ReactNode } from 'react'
import { reviewCache } from '@/lib/tutor-study-api'
import { notesFor } from './NotebookCapture'
import { localDay } from './reviewSchedule'
import { useLinkedNotes } from './StudyLinks'
type Prefs = { time?: string; sent?: string; style?: string; target?: string; remember?: boolean }
const key = (profile: string) => 'lt.coach.' + profile
function prefs(p: string): Prefs {
  return JSON.parse(localStorage.getItem(key(p)) || '{}')
}
function change(p: string, v: Prefs) {
  localStorage.setItem(key(p), JSON.stringify({ ...prefs(p), ...v }))
  window.dispatchEvent(new Event('lt-prefs'))
}
export function usePrefs(profile: string) {
  const [value, set] = useState<Prefs>({})
  useEffect(() => {
    function load() {
      set(prefs(profile))
    }
    load()
    window.addEventListener('lt-prefs', load)
    return () => window.removeEventListener('lt-prefs', load)
  }, [profile])
  return value
}
export function ReviewCache({ profile, children }: { profile: string; children: ReactNode }) {
  const [ready, set] = useState(false),
    [error, warn] = useState('')
  useEffect(() => {
    let live = true,
      version = 0,
      blocked = false
    const pending = 'lt.pending.' + profile
    const snapshot = () => ({ notes: notesFor(profile).read(), prefs: prefs(profile) })
    function fail() {
      blocked = true
      if (live) warn('学习记录未同步到本机数据库，请保留当前窗口并检查服务或其他窗口的修改。')
    }
    // Keep all unacknowledged attempts for the same base revision. A previous
    // document's keepalive may reach SQLite even after this page has loaded.
    let writing = false,
      dirty = false,
      attempts: string[] = []
    const equal = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
    const journal = () => JSON.stringify({ version, attempts })
    async function flush() {
      if (blocked || writing) return
      writing = true
      try {
        while (dirty && !blocked) {
          dirty = false
          const data = snapshot()
          const writeId = crypto.randomUUID()
          attempts.push(writeId)
          const token = journal()
          localStorage.setItem(pending, token)
          let r
          try {
            r = await reviewCache(profile, version, { ...data, writeId })
          } catch {
            // An interrupted response doesn't tell us whether the write committed.
            r = { conflict: true, version }
          }
          if (r.conflict) {
            const current = await reviewCache(profile)
            if (current.version === version && live && attempts.length < 3) {
              dirty = true
              continue
            }
            if (current.version !== version + 1 || !current.data) return fail()
            const { writeId: committed, notes, prefs } = current.data
            if (!equal({ notes, prefs }, data)) {
              if (!committed || !attempts.includes(committed)) return fail()
              dirty = true
            }
            r = current
          }
          if (r.version !== version + 1) return fail()
          version = r.version
          attempts = []
          if (localStorage.getItem(pending) !== token) return
          if (!dirty && equal(snapshot(), data)) localStorage.removeItem(pending)
          else if (dirty) localStorage.setItem(pending, journal())
        }
      } catch {
        fail()
      } finally {
        writing = false
      }
    }
    function save() {
      if (blocked) return
      dirty = true
      return flush()
    }
    async function init() {
      const r = await reviewCache(profile)
      if (!live) return
      if (!Number.isInteger(r.version)) throw Error()
      version = r.version
      const old = snapshot()
      const raw = localStorage.getItem(pending)
      const checkpoint = raw ? JSON.parse(raw) : null
      const ids: string[] =
        checkpoint?.attempts || (checkpoint?.inFlight ? [checkpoint.inFlight] : [])
      // Even an undo back to the persisted value must advance the revision:
      // otherwise a delayed write could undo the undo.
      if (raw && checkpoint?.version === version) {
        attempts = ids
        await save()
      } else if (r.data && equal(old, { notes: r.data.notes, prefs: r.data.prefs })) {
        localStorage.removeItem(pending)
      } else if (raw && version !== 0) {
        if (
          checkpoint?.version + 1 !== version ||
          !r.data?.writeId ||
          !ids.includes(r.data.writeId)
        )
          return fail()
        await save()
      } else if (r.data) {
        localStorage.setItem('linktutor.notes.v1:' + profile, JSON.stringify(r.data.notes))
        localStorage.setItem(key(profile), JSON.stringify(r.data.prefs))
        localStorage.removeItem(pending)
      } else if (old.notes.length || Object.keys(old.prefs).length) await save()
      if (!live) return
      window.addEventListener('lt-notes', save)
      window.addEventListener('lt-prefs', save)
    }
    init()
      .catch(fail)
      .finally(() => {
        if (live) set(true)
      })
    return () => {
      live = false
      window.removeEventListener('lt-notes', save)
      window.removeEventListener('lt-prefs', save)
    }
  }, [profile])
  if (!ready) return <div className="lk-sync-loading" role="status">读取学习记录…</div>
  return (
    <div className={error ? 'lk-sync-frame' : 'contents'}>
      {error && (
        <div
          className="lk-sync-alert"
          role="alert"
        >
          {error}
        </div>
      )}
      {children}
    </div>
  )
}
export function CoachPreferences({ profile, expanded }: { profile: string; expanded?: boolean }) {
  const p = usePrefs(profile)
  const [msg, say] = useState('')
  return (
    <details open={expanded} className="lt-card my-2 p-3 text-sm">
      <summary className="cursor-pointer">伙伴记忆与提醒 {p.time ? ' · ' + p.time : ''}</summary>
      <div className="mt-3 grid gap-3">
        <label>
          学习目标{' '}
          <input
            className="max-w-full rounded border p-1"
            maxLength={80}
            defaultValue={p.target}
            key={p.target}
            onBlur={e => change(profile, { target: e.target.value.trim() })}
            placeholder="输入后移开焦点保存"
          />
        </label>
        <label>
          引导方式{' '}
          <select value={p.style || ''} onChange={e => change(profile, { style: e.target.value })}>
            <option value="">先回忆再核对</option>
            <option>先做题</option>
            <option>先看例子</option>
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={!!p.remember}
            onChange={e => change(profile, { remember: e.target.checked })}
          />{' '}
          根据最近答错的内容优先推荐复习
        </label>
        <button
          className="underline"
          onClick={() => change(profile, { style: '', target: '', remember: false })}
        >
          清空伙伴偏好（保留学习记录）
        </button>
        <label>
          每日提醒{' '}
          <input type="time" key={p.time} defaultValue={p.time || '19:00'} id="lt-reminder-time" />
        </label>
        <button
          className="lt-btn lt-btn-soft"
          onClick={async () => {
            const time = (document.getElementById('lt-reminder-time') as HTMLInputElement).value
            if (!time) return say('请选择时间')
            try {
              if (
                !('Notification' in window) ||
                (await Notification.requestPermission()) !== 'granted'
              )
                throw Error()
              new Notification('LinKey', { body: '学习提醒已开启', tag: 'lt-test' }).close()
              change(profile, { time })
              say('已开启，每天有到期任务时提醒一次。')
            } catch {
              say('系统通知不可用，请检查通知权限。')
            }
          }}
        >
          开启或更新时间
        </button>
        {p.time && (
          <button
            onClick={() => {
              change(profile, { time: '' })
              say('已关闭')
            }}
          >
            关闭提醒
          </button>
        )}
        <p>仅在应用运行且当前学习档案打开时提醒。{msg}</p>
      </div>
    </details>
  )
}
export function Reminder({ profile }: { profile: string }) {
  const { time } = usePrefs(profile)
  const notes = useLinkedNotes(profile)
  useEffect(() => {
    if (!time) return
    function check() {
      const now = new Date(),
        day = localDay(now)
      const count = notes.filter(n => n.due && n.due <= day && !n.done).length
      if (!count || now.toTimeString().slice(0, 5) < time! || prefs(profile).sent === day) return
      try {
        const notice = new Notification('LinKey', {
          body: '今天还有 ' + count + ' 条待复习',
          tag: 'lt-due',
        })
        notice.onclick = () => {
          window.focus()
          notice.close()
        }
        change(profile, { sent: day })
      } catch {}
    }
    check()
    const id = setInterval(check, 30000)
    window.addEventListener('focus', check)
    return () => {
      clearInterval(id)
      window.removeEventListener('focus', check)
    }
  }, [time, notes, profile])
  return null
}
