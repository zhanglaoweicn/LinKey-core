'use client'
import { StudentPad, LockedPreference } from './StudentConsent'
import { useState } from 'react'
import type { TutorProfile } from '@/lib/tutor-profile-api'
import { useTutorProfile } from './TutorProfileProvider'

type Mode = NonNullable<TutorProfile['family_mode']>
const options = [
  ['direct', '直接显示', '阅读时可以直接点“问家长”。'],
  ['optional', '需要时展开', '先自己试一试，想求助时再展开。'],
  ['hidden', '完全隐藏', '不显示求助、对话和提醒。仍能自己做批注。'],
] as const

export function familyMode(p?: TutorProfile) {
  if (!p || p.student_locked) return 'hidden'
  if (p.family_mode && p.family_mode !== 'auto') return p.family_mode
  return ['primary_low', 'primary_high', 'primary'].includes(p.grade_band) ? 'direct' : 'optional'
}

export default function FamilyPreference({ parent = false }: { parent?: boolean }) {
  const { activeProfile: p, update, loading } = useTutorProfile()
  const [pad, show] = useState<'lock' | 'approve' | null>(null)
  const [saving, setSaving] = useState(false)
  const [message, say] = useState('')
  const mode = familyMode(p)
  const automatic = !p.family_mode || p.family_mode === 'auto'
  async function save(value: Mode) {
    if (saving) return
    if (value === 'hidden' && !parent) {
      say('')
      show('lock')
      return
    }
    setSaving(true)
    try {
      const saved = await update(p.id, { family_mode: value })
      say(
        saved?.family_mode === value ? '已保存，只对「' + p.name + '」生效。' : '未保存，请重试。'
      )
    } finally {
      setSaving(false)
    }
  }
  if (loading) return null
  return (
    <details open={!parent && !!p.consent_requested} className="lk-fold mt-3">
      <summary className="cursor-pointer">
        {parent ? '阅读求助设置' : '我的阅读偏好'} · {options.find(o => o[0] === mode)?.[1]}
        {automatic ? '（随学段）' : ''}
        {p.student_locked ? ' · 已上锁' : ''}
        {!parent && p.consent_requested ? ' · 有请求待你决定' : ''}
      </summary>
      {pad && (
        <StudentPad
          approve={pad === 'approve'}
          close={msg => {
            show(null)
            say(msg || '')
          }}
        />
      )}
      {p.student_locked ? (
        <LockedPreference parent={parent} open={() => show('approve')} />
      ) : (
        <>
          <div className="py-3">
            <p className="text-sm font-semibold">
              {parent ? '和孩子一起选，尊重孩子的决定。' : '由你决定要不要请家长帮忙。'} 只设置「
              {p.name}」。
            </p>
            <p className="text-sm mt-1">
              {parent
                ? '这里的隐藏是普通设置。学生可以在阅读中心自行上锁，上锁后家长只能请求恢复。'
                : '点“完全隐藏”并设置自己的口令，家长就不能单独开启。旧记录会保留。'}
            </p>
            <div className="grid sm:grid-cols-3 gap-2 my-3">
              {options.map(([value, title, info]) => (
                <button
                  type="button"
                  aria-label={title}
                  key={value}
                  disabled={saving}
                  aria-pressed={value === mode}
                  onClick={() => save(value)}
                  className={
                    'rounded-xl border p-3 text-left ' +
                    (value === mode
                      ? 'bg-blue-50 text-blue-900 border-blue-500'
                      : 'bg-white hover:bg-slate-50')
                  }
                >
                  <strong className="block">
                    {value === mode ? '✓ ' : ''}
                    {title}
                  </strong>
                  <span className="text-sm">{info}</span>
                </button>
              ))}
            </div>
            {!automatic && (
              <button className="lt-btn lt-btn-soft" disabled={saving} onClick={() => save('auto')}>
                恢复随学段调整
              </button>
            )}
            <span role="status" className="text-sm">
              {' '}
              {saving ? '正在保存…' : message}
            </span>
          </div>
        </>
      )}
    </details>
  )
}
