'use client'
/**
 * LinkTutor 入口门（2026-11-17）。
 *
 * 与 LinkKey 的 /lock 分离：LinkTutor 自己的品牌与门禁。
 * 孩子门零输入进入；家长门首启设置 PIN + 学段，之后验 PIN。
 * 数据仍在本机（同一套 K12 档案 API）。
 */

import { useCallback, useEffect, useRef, useState, useTransition } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { ArrowRight, KeyRound, Loader2, ShieldCheck } from 'lucide-react'
import { fetchProfiles } from '@/lib/tutor-profile-api'
import { useTutorProfile } from '@/components/tutor/TutorProfileProvider'

import styles from './gate.module.css'

interface Profile {
  has_pin: boolean
  grade_band: string
}

const BANDS: Array<[string, string]> = [
  ['primary_low', '小学低年级'],
  ['primary_high', '小学中高年级'],
  ['junior', '初中'],
  ['senior_high', '高中'],
]

export default function TutorLockPage() {
  const router = useRouter()
  const { refresh: refreshProfiles, profiles } = useTutorProfile()
  const [entering, startEntering] = useTransition()
  useEffect(() => {
    document.documentElement.removeAttribute('data-lk-start')
    router.prefetch(profiles.length > 1 ? '/tutor/profiles' : '/tutor')
  }, [router, profiles.length])
  const [loading, setLoading] = useState(true)
  const [profile, setProfile] = useState<Profile>({ has_pin: false, grade_band: 'junior' })
  const dialog = useRef<HTMLDialogElement>(null)
  const [pin, setPin] = useState('')
  const [pin2, setPin2] = useState('')
  const [band, setBand] = useState('junior')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  /** 首次外发/新电脑：没有模型 Key 时讲题和读题都会失败，门口先提示。 */
  const [llmReady, setLlmReady] = useState<boolean | null>(null)
  const [profileError, setProfileError] = useState('')
  const [profileReload, setProfileReload] = useState(0)

  useEffect(() => {
    let alive = true
    fetch('/api/parent/profile')
      .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`)
        return r.json()
      })
      .then(p => {
        if (!alive) return
        setProfile({ has_pin: !!p?.has_pin, grade_band: p?.grade_band || 'junior' })
        setBand(p?.grade_band || 'junior')
        setProfileError('')
      })
      .catch(() => {
        if (alive) setProfileError('家长门状态读取失败，本机服务可能还没就绪。')
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    fetch('/api/settings')
      .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`)
        return r.json()
      })
      .then(d => {
        const llm = d?.catalog?.services?.llm
        setLlmReady(Boolean(llm?.active_profile_id))
      })
      .catch(() => setLlmReady(null))
    return () => {
      alive = false
    }
  }, [profileReload])

  const enterStudent = async () => {
    sessionStorage.setItem('linkey-role', 'student')
    try {
      const { profiles } = await fetchProfiles()
      if (profiles.length > 1) {
        router.push('/tutor/profiles')
        return
      }
    } catch {
      /* 档案接口不可用则按单档案进入 */
    }
    router.push('/tutor')
  }

  const enterParent = useCallback(
    async (code: string) => {
      setBusy(true)
      setErr('')
      try {
        const r = await fetch('/api/parent/pin/verify', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ pin: code }),
        })
        if (!r.ok) throw new Error(`HTTP ${r.status}`)
        const res = await r.json()
        if (res?.ok) {
          sessionStorage.setItem('linkey-role', 'parent')
          router.push('/tutor/parent')
        } else {
          setErr('PIN 不对，再试一次')
          setPin('')
        }
      } catch {
        setErr('验证失败，请重试')
      } finally {
        setBusy(false)
      }
    },
    [router]
  )

  // 不在第 4 位自动提交：PIN 允许 4–8 位，输入 5–8 位时会在第 4 位被错误
  // 截断并报“PIN 不对”。由下面的「解锁家长视图」按钮显式提交。

  const setupParent = async () => {
    if (pin.length < 4) {
      setErr('PIN 至少 4 位')
      return
    }
    if (pin !== pin2) {
      setErr('两次输入的 PIN 不一致')
      return
    }
    setBusy(true)
    setErr('')
    try {
      const pinR = await fetch('/api/parent/pin/set', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ new_pin: pin }),
      })
      if (!pinR.ok) throw new Error(`HTTP ${pinR.status}`)
      const setRes = await pinR.json()
      if (!setRes?.ok) {
        setErr(setRes?.message || '保存 PIN 失败')
        return
      }
      const bandR = await fetch('/api/parent/grade-band', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ band }),
      })
      if (!bandR.ok) throw new Error(`HTTP ${bandR.status}`)
      const bandRes = await bandR.json().catch(() => null)
      if (bandRes?.ok === false) {
        setErr(bandRes?.message || '保存学段失败，请重试')
        return
      }
      await refreshProfiles()
      sessionStorage.setItem('linkey-role', 'parent')
      router.push('/tutor/parent')
    } catch {
      setErr('保存失败，请重试')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div data-lk-gate="" className={`lt-app ${styles.gate}`}>
      <svg
        aria-hidden="true"
        className={styles.sky}
        viewBox="0 0 1280 800"
        preserveAspectRatio="xMidYMid slice"
        fill="none"
      >
        <ellipse
          cx="640"
          cy="400"
          rx="735"
          ry="310"
          transform="rotate(-18 640 400)"
          stroke="#79b2de"
          opacity=".35"
        />
        <g strokeWidth="2.2" strokeLinejoin="round" opacity=".4">
          <path
            stroke="#179482"
            transform="translate(90 210) rotate(-12)"
            d="M-40 28L9 -39L45 26Z M9 -39V26H17V18H9 M-26 27Q-26 18 -32 16"
          />
          <path
            stroke="#e17c47"
            transform="translate(1160 530) rotate(9)"
            d="M-53 0H52L45 -5M0 38V-42L-5 -35M-39 -36Q0 95 40 -36"
          />
        </g>
        <g fontFamily="Georgia,serif" fontStyle="italic" fontSize="30" opacity=".38">
          <text fill="#4884bb" transform="translate(980 130) rotate(9)">
            E = mc²
          </text>
          <text fill="#188d87" transform="translate(140 650) rotate(-9)">
            √(x+y)
          </text>
        </g>
        {Array.from({ length: 42 }, (_, i) => (
          <circle
            key={i}
            cx={(i * 307 + 31) % 1280}
            cy={(i * i * 71 + 149) % 800}
            r={1 + (i % 4)}
            fill={['#5aa1eb', '#f79453', '#22a89e'][i % 3]}
            opacity=".34"
          />
        ))}
      </svg>
      <div className={styles.night} aria-hidden="true">
        <i />
        <i />
        <i />
      </div>
      <div className={styles.brand}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/linkey-gate.png" alt="" width="192" height="192" fetchPriority="high" />
        <h1>LinKey</h1>
        <p>
          解锁思路，<b>点亮未来</b>
        </p>
      </div>
      <div className={styles.content}>
        <h2>今天谁在使用？</h2>
        <div className={styles.cards}>
          <button type="button" disabled={entering} aria-busy={entering} onClick={() => startEntering(enterStudent)}>
            <svg aria-hidden="true" viewBox="0 0 200 110">
              <ellipse cx="99" cy="94" rx="70" ry="8" fill="#d7e8ff" />
              <circle cx="95" cy="53" r="53" fill="#e6f1ff" />
              <path
                fill="#1761d7"
                d="M30 48Q68 42 97 56Q131 40 166 48L172 90Q136 84 99 100Q68 85 25 90Z"
              />
              <path
                fill="#fff"
                stroke="#88b8f7"
                strokeWidth="2"
                d="M38 37Q69 34 98 50L99 93Q70 78 34 81ZM98 50Q128 32 157 37L162 81Q129 79 99 93Z"
              />
              <path
                fill="none"
                stroke="#97bff3"
                strokeWidth="3"
                d="M50 51L81 58M49 62L75 68M115 62L144 53M115 73L134 67"
              />
              <path fill="#ff985e" d="M128 79L139 77V98L133 93L128 99Z" />
              <path
                fill="none"
                stroke="#3484f3"
                strokeDasharray="3 5"
                strokeWidth="2"
                d="M62 32C47 -2 102 8 87 21S78 4 125 19"
              />
              <path fill="#3185ff" d="M115 15L167 0L147 38L135 23Z" />
              <path fill="#1652bb" d="M135 23L167 0L131 31Z" />
              <path fill="#ffae4a" d="M30 10L33 19L42 22L33 25L30 34L27 25L18 22L27 19Z" />
            </svg>
            <strong>我要学习</strong>
            <small>做练习 · 记笔记 · 问问题</small>
            <span>{entering ? '正在进入学习空间…' : '进入学习空间　→'}</span>
          </button>
          <button
            type="button"
            disabled={loading || !!profileError}
            aria-haspopup="dialog"
            onClick={() => {
              setErr('')
              setPin('')
              setPin2('')
              dialog.current?.showModal()
            }}
          >
            <svg aria-hidden="true" viewBox="0 0 200 110">
              <ellipse cx="100" cy="95" rx="66" ry="8" fill="#cfede8" />
              <circle cx="99" cy="54" r="52" fill="#ddf6ee" />
              <g transform="rotate(-6 98 54)">
                <rect x="51" y="14" width="94" height="81" rx="11" fill="#119c89" />
                <rect
                  x="48"
                  y="10"
                  width="93"
                  height="80"
                  rx="11"
                  fill="white"
                  stroke="#72cbbc"
                  strokeWidth="2"
                />
                <rect x="75" y="4" width="38" height="13" rx="6" fill="#189c89" />
                <path
                  fill="none"
                  stroke="#ace6d6"
                  strokeWidth="11"
                  d="M68 73V65M91 73V56M114 73V47"
                />
                <path
                  fill="none"
                  stroke="#119c89"
                  strokeWidth="4"
                  d="M62 52L82 39L94 44L121 24M108 25L121 24L120 37"
                />
              </g>
              <path fill="#42c697" d="M146 74Q138 36 179 36Q178 70 146 74Z" />
              <path fill="#159e88" d="M145 78Q116 78 115 52Q145 50 145 78Z" />
              <path
                fill="none"
                stroke="#128471"
                strokeWidth="3"
                d="M146 88Q143 67 164 51M145 79L128 64"
              />
              <path fill="#ff975b" d="M130 78H160L155 97H135Z" />
              <path fill="#ffb04c" d="M34 19L37 28L46 31L37 34L34 43L31 34L22 31L31 28Z" />
            </svg>
            <strong>家长空间</strong>
            <small>管理孩子档案 · 看周报</small>
            <span>
              {loading
                ? '正在读取档案…'
                : profileError
                  ? '档案暂不可用'
                  : profile.has_pin
                    ? '验证 PIN 进入　→'
                    : '设置 PIN 进入　→'}
            </span>
          </button>
        </div>
        <div className={styles.notes}>
          {/* 未接模型：先把后果说清楚，别等第一道题才报错。 */}
          {llmReady === false ? (
            <Link
              href="/tutor/settings"
              prefetch={false}
              className="flex w-full max-w-[430px] items-center gap-3 rounded-2xl border border-[rgba(178,120,20,0.35)] bg-[rgba(255,248,232,0.9)] px-4 py-2 text-left transition-colors hover:border-[rgba(178,120,20,0.65)]"
            >
              <span className="grid h-9 w-9 flex-none place-items-center rounded-xl bg-[rgba(178,120,20,0.12)] text-[#9a6a13]">
                <KeyRound size={16} strokeWidth={1.9} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[12.5px] font-semibold text-[#6f4a0d]">
                  配置在线模型
                </span>
                <span className="mt-0.5 block text-[11.5px] leading-relaxed text-[#8a6727]">
                  请家长配置。先做本机练习、记笔记可以跳过。
                </span>
              </span>
              <ArrowRight size={15} className="flex-none text-[#9a6a13]" />
            </Link>
          ) : null}

          {profileError ? (
            <div className="flex w-full max-w-[430px] items-center justify-between gap-3 rounded-xl border border-[rgba(225,91,56,0.25)] bg-[rgba(225,91,56,0.07)] px-3.5 py-2.5 text-[12px] text-[#8a3a2a]">
              <span>{profileError}</span>
              <button
                type="button"
                className="shrink-0 underline"
                onClick={() => {
                  setLoading(true)
                  setProfileError('')
                  setProfileReload(n => n + 1)
                }}
              >
                重试
              </button>
            </div>
          ) : null}

          <p>
            <ShieldCheck size={14} /> 学习记录保存在本机。使用在线模型时，题目或图片会发送给服务商。
          </p>
        </div>
      </div>
      <dialog
        ref={dialog}
        className={styles.pin}
        aria-label="家长空间"
        onCancel={e => {
          if (busy) e.preventDefault()
        }}
        onClose={() => {
          setPin('')
          setPin2('')
          setErr('')
        }}
      >
        <button
          type="button"
          disabled={busy}
          className={styles.close}
          aria-label="关闭"
          onClick={() => dialog.current?.close()}
        >
          ×
        </button>
        <form
          onSubmit={e => {
            e.preventDefault()
            if (!busy) void (profile.has_pin ? enterParent(pin) : setupParent())
          }}
        >
          <div className="flex items-center gap-2 text-[12.5px] font-semibold text-[var(--lt-teal)]">
            <ShieldCheck size={14} />
            {profile.has_pin ? '输入家长 PIN' : '首次使用：设置家长 PIN'}
          </div>

          {!profile.has_pin && <p className="mt-2 text-sm leading-relaxed">请家长设置 4 到 8 位数字密码，用于进入家长空间。再选孩子目前的学段，方便按学习进度讲题。</p>}
          <input
            type="password"
            inputMode="numeric"
            autoFocus
            aria-label="家长 PIN"
            placeholder="PIN（4–8 位数字）"
            value={pin}
            onChange={e => setPin(e.target.value.replace(/\D/g, '').slice(0, 8))}
            className="mt-3 w-full rounded-xl border border-[var(--lt-line)] bg-white px-3 py-2.5 text-[14px] tracking-widest outline-none focus:border-[var(--lt-coral)]"
          />
          {!profile.has_pin ? (
            <>
              <input
                type="password"
                inputMode="numeric"
                aria-label="确认家长 PIN"
                placeholder="再输入一次相同的数字密码"
                value={pin2}
                onChange={e => setPin2(e.target.value.replace(/\D/g, '').slice(0, 8))}
                className="mt-2 w-full rounded-xl border border-[var(--lt-line)] bg-white px-3 py-2.5 text-[14px] tracking-widest outline-none focus:border-[var(--lt-coral)]"
              />
              <div className="mt-2.5 text-[12px] font-medium text-[var(--lt-muted)]">孩子学段</div>
              <div className="mt-1.5 grid grid-cols-2 gap-1.5">
                {BANDS.map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setBand(key)}
                    className={`min-h-9 rounded-xl border px-2 py-2 text-[12px] transition-colors ${
                      band === key
                        ? 'border-[var(--lt-coral)] bg-[rgba(225,91,56,0.08)] font-semibold text-[var(--lt-coral)]'
                        : 'border-[var(--lt-line)] text-[var(--lt-muted)] hover:border-[rgba(225,91,56,0.35)]'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </>
          ) : null}

          <button
            type="submit"
            disabled={busy}
            className="lt-btn lt-btn-primary mt-3 !h-10 w-full disabled:opacity-40"
          >
            {busy ? <Loader2 size={15} className="animate-spin" /> : null}
            {profile.has_pin ? '解锁家长视图' : '保存并进入家长视图'}
          </button>
          {err ? (
            <p className="mt-2 text-[12px] text-[#b23a2c]" role="alert">
              {err}
            </p>
          ) : null}
        </form>
      </dialog>
    </div>
  )
}
