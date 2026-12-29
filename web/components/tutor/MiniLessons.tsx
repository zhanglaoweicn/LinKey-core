'use client'

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { getActiveChildId } from '@/lib/tutor-profile-api'
import { activeWorkspaceId } from '@/lib/workspace-scope'

const lessons = [
  {
    id: 'physics-044',
    title: '杠杆为什么能省力？',
    grade: '八下',
    tag: '杠杆',
    cue: '离支点越远，一定越省力吗？',
    idea: '力臂是支点到力的作用线的垂直距离。杠杆平衡时，支点两侧方向相反的力矩大小相等。',
    example:
      '左侧 6 N × 10 cm = 60 N·cm。右侧力臂如果是 30 cm，只需 2 N。算式中两侧长度单位必须一致。',
    task: '保持左侧不变，让右侧的力减半。预测右力臂应如何变化，再动手验证。',
    quiz: [
      [
        '左侧 4 N，力臂 6 cm。右力臂 12 cm，平衡时右力是多少？',
        '2 N',
        '8 N',
        '4 N',
        '左力矩为 24 N·cm。用 24 除以右力臂 12。',
      ],
      [
        '右侧力不变，右力臂缩短一半。要恢复原来的力矩，右力需变为原来的几倍？',
        '2 倍',
        '0.5 倍',
        '4 倍',
        '乘积不变，一个因数减半，另一个要加倍。',
      ],
    ],
  },
  {
    id: 'physics-045',
    title: '滑轮省力也省功吗？',
    grade: '八下',
    tag: '滑轮',
    cue: '为什么拉了很长的绳子，重物只升高一点？',
    idea: '忽略绳重、摩擦与动滑轮重，匀速提升时，先数直接支撑动滑轮的绳段。每段承担相同的拉力。',
    example:
      '两段竖直绳共同托起 40 N 的重物，拉力为 20 N。重物升高 1 m，要拉绳 2 m。两种情况下做功都是 40 J。',
    task: '分别选择定滑轮与动滑轮，保持提升高度相同。比较拉力、拉绳距离和两者的乘积。',
    quiz: [
      [
        '理想动滑轮由两段竖直绳支撑。匀速提起 60 N 的物体，需要多大拉力？',
        '30 N',
        '60 N',
        '120 N',
        '两段一起承担重力，每段承担一半。',
      ],
      [
        '同一装置将物体升高 0.5 m，要拉绳多远？',
        '1 m',
        '0.25 m',
        '0.5 m',
        '两段各缩短 0.5 m，合计 1 m。',
      ],
    ],
  },
  {
    id: 'physics-055',
    title: '一盏灯灭了，另一盏呢？',
    grade: '九上',
    tag: '电路',
    cue: '看见两盏灯，能只凭位置判断串联和并联吗？',
    idea: '从电源一端出发，沿导线追踪到另一端。串联只有一条电流路径，并联有不同支路。判断时要看连接方式。',
    example:
      '在理想并联电路里，干路接通时，断开甲灯所在的支路，乙灯仍有完整通路。断开干路则两盏灯都熄灭。',
    task: '只在屏幕模型里操作。先断开一条支路，再切换为串联，比较两盏灯的状态。',
    quiz: [
      ['两灯串联，电路中一处断开。还有几盏灯亮？', '0 盏', '1 盏', '2 盏', '唯一的路径被切断了。'],
      [
        '两灯并联，电源和干路正常。只断开一盏灯的支路，几盏灯仍亮？',
        '1 盏',
        '0 盏',
        '2 盏',
        '另一条支路仍然构成完整通路。',
      ],
    ],
  },
]
type Lesson = (typeof lessons)[number]
const scope = () => JSON.stringify([activeWorkspaceId(), getActiveChildId()])
type Progress = { step: number; passed: number; saved: boolean }
const blank = (): Progress => ({ step: 0, passed: 0, saved: false })
const steps = ['想一想', '看例子', '做实验', '独立检测', '换题复测']

export default function MiniLessons({ onLab }: { onLab: (id: string) => void }) {
  const [owner, setOwner] = useState('')
  useEffect(() => {
    setOwner(scope())
    const timer = setInterval(() => setOwner(scope()), 250)
    return () => clearInterval(timer)
  }, [])
  return owner ? <Study key={owner} owner={owner} onLab={onLab} /> : null
}

function Study({ owner, onLab }: { owner: string; onLab: (id: string) => void }) {
  const [selected, select] = useState(0)
  const [onlySaved, filter] = useState(false)
  const [query, search] = useState('')
  const [answer, pick] = useState<number | null>(null)
  const [accepted, consent] = useState(false)
  const [warning, warn] = useState('')
  const [state, update] = useState<Record<string, Progress>>({})
  const [ready, load] = useState(false)
  const key = 'linkey.physics.v1.' + owner
  const lesson = lessons[selected]
  const progress = state[lesson.id] || blank()
  const { step, passed } = progress
  const voice = useRef<SpeechSynthesisUtterance | null>(null)
  const stop = () => {
    if (voice.current) {
      window.speechSynthesis?.cancel()
      voice.current = null
    }
  }
  useEffect(() => {
    try {
      const raw = localStorage.getItem(key)
      if (raw) {
        const parsed = JSON.parse(raw)
        const valid: Record<string, Progress> = {}
        for (const item of lessons) {
          const p = parsed?.[item.id]
          if (
            p &&
            [0, 1, 2, 3, 4].includes(p.step) &&
            [0, 1, 2].includes(p.passed) &&
            typeof p.saved === 'boolean'
          )
            valid[item.id] = p
        }
        update(valid)
        consent(true)
      }
    } catch {
      warn('无法读取本机进度，本次仍可试学。')
    }
    load(true)
    return stop
  }, [key])
  useEffect(() => {
    if (!ready || owner !== scope()) return
    try {
      if (accepted) localStorage.setItem(key, JSON.stringify(state))
      else localStorage.removeItem(key)
    } catch {
      warn('本机存储不可用，进度变更可能无法保存。')
    }
  }, [state, accepted, key, ready, owner])
  function change(p: Partial<Progress>) {
    if (owner !== scope()) return
    update({ ...state, [lesson.id]: { ...progress, ...p } })
  }
  function go(next: number) {
    stop()
    pick(null)
    change({ step: next })
  }
  function speak() {
    stop()
    const v = window.speechSynthesis
    const local = v?.getVoices().find(x => x.localService && x.lang.startsWith('zh'))
    if (!local) {
      warn('未找到本机中文语音，可直接阅读文字讲解。')
      return
    }
    const u = new SpeechSynthesisUtterance([lesson.cue, lesson.idea, lesson.example].join(' '))
    voice.current = u
    u.voice = local
    u.lang = local.lang
    u.onerror = () => {
      if (voice.current === u) warn('朗读暂不可用，请阅读文字讲解。')
    }
    v.speak(u)
  }
  const matches = (item: Lesson) =>
    [item.title, item.grade, item.tag].join('').includes(query.trim()) &&
    (!onlySaved || state[item.id]?.saved)
  const quiz = lesson.quiz[step - 3]
  const choices = quiz ? [1, 2, 3].map(i => 1 + ((i + selected + step) % 3)) : []
  if (!ready) return <p role="status">正在读取本机进度…</p>
  return (
    <section aria-label="物理微课" className="lt-card my-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-bold">物理微课 · 试学</h2>
        <label className="text-sm">
          <input
            type="checkbox"
            checked={accepted}
            onChange={e => {
              if (
                !e.target.checked &&
                !window.confirm('停止保存并移除当前档案的本机微课进度和收藏？')
              )
                return
              consent(e.target.checked)
            }}
          />{' '}
          在本机记住进度和收藏
        </label>
      </div>
      <div className="my-3 flex flex-wrap items-center gap-2">
        <input
          type="search"
          aria-label="筛选微课"
          className="min-w-0 max-w-full rounded-lg border px-3 py-2"
          placeholder="搜索杠杆、滑轮或电路"
          value={query}
          onChange={e => search(e.target.value)}
        />
        <button
          className="lt-btn lt-btn-soft"
          aria-pressed={onlySaved}
          onClick={() => filter(!onlySaved)}
        >
          {onlySaved ? '查看全部' : '只看收藏'}
        </button>
      </div>
      <div className="grid gap-2 sm:grid-cols-3">
        {lessons.map(
          (item, i) =>
            matches(item) && (
              <button
                key={item.id}
                aria-pressed={i === selected}
                className={
                  'rounded-xl border p-3 text-left ' +
                  (selected === i ? 'border-teal-700 bg-teal-50 text-teal-950' : 'border-slate-300')
                }
                onClick={() => {
                  stop()
                  pick(null)
                  select(i)
                }}
              >
                <span className="block text-xs">
                  {item.grade} · {item.tag} ·{' '}
                  {state[item.id]?.passed === 2
                    ? '已复测'
                    : state[item.id]?.step
                      ? '继续学习'
                      : '开始学习'}{' '}
                  {state[item.id]?.saved ? '★' : ''}
                </span>
                <strong className="mt-1 block">{item.title}</strong>
              </button>
            )
        )}
      </div>
      {!lessons.some(matches) && (
        <p role="status" className="mt-2">
          没有匹配项。请更换关键词或查看全部。
        </p>
      )}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">
          {lesson.tag} · {step + 1}/5　{steps[step]}
        </h3>
        <button
          className="lt-link"
          aria-pressed={progress.saved}
          onClick={() => change({ saved: !progress.saved })}
        >
          {progress.saved ? '取消收藏' : '收藏微课'}
        </button>
      </div>
      <progress
        className="my-2 w-full accent-teal-700"
        value={step + 1}
        max={5}
        aria-label="微课步骤"
      />
      <div className="min-h-28 py-2 leading-7">
        {step === 0 && (
          <>
            <strong>{lesson.cue}</strong>
            <p>{lesson.idea}</p>
          </>
        )}
        {step === 1 && (
          <>
            <p>{lesson.example}</p>
            <button className="lt-link mr-4" onClick={speak}>
              朗读讲解
            </button>
            <button className="lt-link" onClick={stop}>
              停止朗读
            </button>
          </>
        )}
        {step === 2 && (
          <>
            <p>{lesson.task}</p>
            <button className="lt-btn lt-btn-soft mt-2" onClick={() => onLab(lesson.id)}>
              打开对应实验
            </button>
            <p className="text-sm">观察后回到上方，继续检测。切换实验会重置当前读数。</p>
          </>
        )}
        {quiz && (
          <>
            <p>{quiz[0]}</p>
            <div className="my-3 flex flex-wrap gap-2">
              {choices.map(i => (
                <button
                  key={i}
                  className="lt-btn lt-btn-soft"
                  aria-pressed={answer === i}
                  disabled={answer === 1}
                  onClick={() => {
                    pick(i)
                    if (i === 1) change({ passed: Math.max(passed, step - 2) })
                  }}
                >
                  {quiz[i]}
                </button>
              ))}
            </div>
            <p role="status">
              {answer === null
                ? '请先独立选择答案。'
                : answer === 1
                  ? '正确！' + quiz[4]
                  : '再想一想。' + lesson.idea}
            </p>
          </>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {step > 0 && (
          <button className="lt-link" onClick={() => go(step - 1)}>
            上一步
          </button>
        )}
        {step < 4 ? (
          <button
            className="lt-btn lt-btn-primary"
            disabled={step === 3 && answer !== 1}
            onClick={() => go(step + 1)}
          >
            {steps[step + 1]}
          </button>
        ) : (
          <button className="lt-btn lt-btn-soft" onClick={() => go(0)}>
            重新学习
          </button>
        )}
        <Link href={'/tutor/kp/' + lesson.id} className="lt-link">
          查看知识卡
        </Link>
      </div>
      {passed > 0 && (
        <p className="mt-3 text-sm">检测记录 · {passed}/2 题已答对，仅供自查，不计入掌握度。</p>
      )}
      {warning && <p role="alert">{warning}</p>}
    </section>
  )
}
