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

  {
    id: 'physics-044-turn',
    tag: '力矩大小',
    grade: '八下',
    title: '杠杆会向哪边转？',
    cue: '两边的力一样大，就一定平衡吗？',
    idea: '水平杠杆从静止释放，两侧竖直向下的力分别乘力臂，乘积较大的一侧先下沉。忽略杠杆自重和摩擦。',
    example: '左边 3 N × 4 cm，右边 2 N × 8 cm。右侧的 16 N·cm 大于左侧的 12 N·cm，右端先下沉。',
    task: '固定左力矩为 12 N·cm，右力为 2 N。找出平衡点，再将右力臂增加 1 cm。',
    quiz: [
      [
        '左力矩为 12 N·cm，右力为 2 N，右力臂为 5 cm。哪端先下沉？',
        '左端',
        '右端',
        '保持平衡',
        '右力矩为 10 N·cm，小于 12 N·cm。',
      ],
      [
        '左力矩为 12 N·cm，右力臂 3 cm。右力至少要达到多少才能阻止左端下沉？',
        '4 N',
        '3 N',
        '2 N',
        '临界条件是两端力矩相等。',
      ],
    ],
  },
  {
    id: 'physics-045-eff',
    tag: '机械效率',
    grade: '八下',
    title: '拉绳做的功去了哪里？',
    cue: '额外功越大，效率会怎样？',
    idea: '匀速提升时，有用功是物重乘上升高度。总功等于有用功与额外功之和，机械效率是有用功与总功的比值。',
    example: '提升重物做有用功 60 J，另做功 15 J，总功 75 J，效率为 60 ÷ 75 = 80%。',
    task: '将 60 N 的物体提高 1 m，比较额外功为 0、15 和 40 J 时的效率。',
    quiz: [
      ['有用功 60 J，总功 100 J，效率是多少？', '60%', '40%', '100%', '60 ÷ 100 = 60%。'],
      [
        '有用功 80 J，效率 80%，额外功是多少？',
        '20 J',
        '16 J',
        '100 J',
        '总功 100 J，减去有用功得到 20 J。',
      ],
    ],
  },
  {
    id: 'physics-055-sum',
    tag: '并联电流',
    grade: '九年级',
    title: '干路电流如何变化？',
    cue: '断开一条支路，另一条支路的电流会变吗？',
    idea: '理想恒压电源下，两条定值电阻支路相互独立。干路电流等于各支路电流之和。',
    example: '两条支路分别为 0.2 A 和 0.3 A，干路为 0.5 A。断开后者后干路为 0.2 A。',
    task: '调节第二支路电流，记录两组数据。将它设为零模拟断路，比较干路与第一支路读数。',
    quiz: [
      [
        '两条并联支路电流分别为 0.4 A、0.5 A，干路是多少？',
        '0.9 A',
        '0.1 A',
        '0.5 A',
        '支路相加得到 0.9 A。',
      ],
      [
        '干路为 0.8 A，第一支路为 0.3 A。只断开第一支路后干路是多少？',
        '0.5 A',
        '0.3 A',
        '0 A',
        '第二支路电流不变，为 0.8 − 0.3 = 0.5 A。',
      ],
    ],
  },
]
type Lesson = (typeof lessons)[number]
const scope = () => JSON.stringify([activeWorkspaceId(), getActiveChildId()])
const review = [
  [
    '左力 8 N，力臂 3 cm。右力为 4 N，平衡时右力臂是多少？',
    '3 cm',
    '6 cm',
    '12 cm',
    '8 × 3 ÷ 4 = 6 cm。',
  ],
  [
    '理想动滑轮由两段竖直绳支撑。匀速提升 80 N 重物 2 m，拉力做功多少？',
    '80 J',
    '320 J',
    '160 J',
    '拉力 40 N，绳端移动 4 m，做功 160 J。',
  ],
  [
    '两个并联灯泡都亮着。只断开干路开关后，还有几盏灯亮？',
    '0 盏',
    '1 盏',
    '2 盏',
    '两条支路都必须经过干路，干路断开后均不能构成通路。',
  ],

  [
    '左侧 2 N × 8 cm，右侧 4 N × 4 cm，水平释放时会怎样？',
    '左端下沉',
    '保持平衡',
    '右端下沉',
    '两侧力矩均为 16 N·cm。',
  ],
  ['有用功不变，减少额外功后效率如何变化？', '提高', '不变', '下降', '分子不变，分母减小。'],
  [
    '两支路并联，干路 1 A，一支路为 0.6 A，另一支路呢？',
    '1.6 A',
    '0.6 A',
    '0.4 A',
    '由干路电流减去已知支路电流。',
  ],
] as const
const correct = [2, 3, 1, 2, 1, 3]
const day = 86400000
type Progress = {
  step: number
  passed: number
  saved: boolean
  observation?: string
  conclusion?: string
  due?: number
  reviewed?: number
}
function restore(p: Progress): Progress {
  const text = (v: unknown) => (typeof v === 'string' ? v.slice(0, 400) : '')
  const stamp = (v: unknown) =>
    typeof v === 'number' && Number.isSafeInteger(v) && v > 0 ? v : undefined
  return {
    step: p.step,
    passed: p.passed,
    saved: p.saved,
    observation: text(p.observation),
    conclusion: text(p.conclusion),
    due: stamp(p.due),
    reviewed: stamp(p.reviewed),
  }
}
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
  const [reviewAnswer, setReviewAnswer] = useState<number | null>(null)
  const [now, tick] = useState(Date.now)
  const [ready, load] = useState(false)
  useEffect(() => {
    const refresh = () => tick(Date.now())
    const handle = setInterval(refresh, 30000)
    window.addEventListener('focus', refresh)
    return () => {
      clearInterval(handle)
      window.removeEventListener('focus', refresh)
    }
  }, [])
  const key = 'linkey.physics.v1.' + owner
  const lesson = lessons[selected]
  const progress = state[lesson.id] || blank()
  const { step, passed } = progress
  const later = review[selected]
  const due = !!progress.due && now >= progress.due && !progress.reviewed
  const seen = useRef(false)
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
            valid[item.id] = restore(p)
        }
        update(valid)
        seen.current = true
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
      if (accepted) {
        localStorage.setItem(key, JSON.stringify(state))
        seen.current = true
      } else if (seen.current) {
        localStorage.removeItem(key)
        seen.current = false
      }
    } catch {
      warn('本机存储不可用，进度变更可能无法保存。')
    }
  }, [state, accepted, key, ready, owner])
  function change(p: Partial<Progress>) {
    if (owner !== scope()) return
    update(prev => ({ ...prev, [lesson.id]: { ...(prev[lesson.id] || blank()), ...p } }))
  }
  function go(next: number) {
    stop()
    pick(null)
    change({ step: next })
  }
  function report() {
    if (owner !== scope()) return
    const text = [
      lesson.title,
      lesson.task,
      '实验观察：' + progress.observation,
      '我的结论：' + progress.conclusion,
      '当次检测：' + passed + '/2',
      '隔日复测：' + (progress.reviewed ? '已答对' : due ? '待完成' : '未完成'),
      '这是个人学习记录，不代表正式掌握度。',
    ].join('\r\n')
    const url = URL.createObjectURL(
      new Blob(['\ufeff' + text], { type: 'text/plain;charset=utf-8' })
    )
    const link = document.createElement('a')
    link.href = url
    link.download = lesson.tag + '实验报告.txt'
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 10000)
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
                !window.confirm(
                  '停止保存并移除当前档案的本机微课进度、收藏和实验报告？已导出的文件不受影响。'
                )
              )
                return
              consent(e.target.checked)
            }}
          />{' '}
          在本机记住进度和收藏
        </label>
      </div>
      <p className="mt-1 text-sm">
        开启后也会保存实验报告和复测时间。记录仅保存在当前设备，公共电脑建议保持关闭。
      </p>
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
                  setReviewAnswer(null)
                  select(i)
                }}
              >
                <span className="block text-xs">
                  {state[item.id]?.due &&
                  (state[item.id]?.due || 0) <= now &&
                  !state[item.id]?.reviewed
                    ? '待复测 · '
                    : ''}
                  {item.grade} · {item.tag} ·{' '}
                  {state[item.id]?.passed === 2
                    ? '已完成当次检测'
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
      {matches(lesson) ? (
        <>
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
            className="my-3 h-2 w-full overflow-hidden rounded-full accent-teal-700"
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
                {lesson.id.split('-').length === 3 ? (
                  <Extension
                    key={lesson.id}
                    id={lesson.id}
                    record={value =>
                      change({
                        observation: [progress.observation, value].filter(Boolean).join('\n'),
                      })
                    }
                    remaining={400 - (progress.observation?.length || 0)}
                  />
                ) : (
                  <>
                    {' '}
                    <button className="lt-btn lt-btn-soft mt-2" onClick={() => onLab(lesson.id)}>
                      打开对应实验
                    </button>
                    <p className="text-sm">观察后回到上方，继续检测。切换实验会重置当前读数。</p>
                  </>
                )}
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
                        if (i === 1)
                          change({
                            passed: Math.max(passed, step - 2),
                            ...(step === 4 && !progress.due ? { due: Date.now() + day } : {}),
                          })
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
            <Link
              href={'/tutor/kp/' + lesson.id.split('-').slice(0, 2).join('-')}
              className="lt-link"
            >
              查看知识卡
            </Link>
          </div>
          {(step >= 2 || progress.observation || progress.conclusion) && (
            <details
              key={lesson.id}
              open={step === 2}
              className="my-4 rounded-xl border border-slate-300 p-4"
            >
              <summary className="cursor-pointer font-semibold">
                {lesson.tag}实验报告 ·{' '}
                {progress.observation?.trim() && progress.conclusion?.trim() ? '已填写' : '待填写'}
              </summary>
              <p className="my-2 text-sm">
                {accepted
                  ? '随本机学习进度保存。'
                  : '当前只在本页保留。离开前可导出，或开启本机保存。'}
                请勿填写个人信息。
              </p>
              <label className="block">
                实验观察
                <textarea
                  className="my-2 block w-full rounded-lg border p-2"
                  maxLength={400}
                  rows={2}
                  placeholder="记录改变的条件和前后两次读数或现象"
                  value={progress.observation || ''}
                  onChange={e => change({ observation: e.target.value })}
                />
              </label>
              <label className="block">
                我的结论
                <textarea
                  className="my-2 block w-full rounded-lg border p-2"
                  maxLength={400}
                  rows={2}
                  placeholder="用自己的话解释原因"
                  value={progress.conclusion || ''}
                  onChange={e => change({ conclusion: e.target.value })}
                />
              </label>
              <button
                className="lt-btn lt-btn-soft"
                disabled={!progress.observation?.trim() || !progress.conclusion?.trim()}
                onClick={report}
              >
                导出实验报告
              </button>
            </details>
          )}
          {passed === 2 && (
            <section aria-label="隔日复测" className="my-3 rounded-xl bg-teal-50 p-4 text-teal-950">
              <h4 className="font-semibold">隔日复测</h4>
              {progress.reviewed ? (
                <p role="status">复测已答对。{later[4]}</p>
              ) : due ? (
                <>
                  <p>{later[0]}</p>
                  <div className="flex flex-wrap gap-2">
                    {[1, 2, 3].map(i => (
                      <button
                        key={i}
                        className="lt-btn lt-btn-soft"
                        aria-pressed={reviewAnswer === i}
                        onClick={() => {
                          setReviewAnswer(i)
                          if (i === correct[selected]) change({ reviewed: Date.now() })
                        }}
                      >
                        {later[i]}
                      </button>
                    ))}
                  </div>
                  {reviewAnswer !== null && <p role="status">再想一想。{lesson.idea}</p>}
                </>
              ) : progress.due ? (
                <p>
                  {accepted
                    ? '下次复测时间：' + new Date(progress.due).toLocaleString('zh-CN')
                    : '开启本机保存，明天可回来做一道新题。'}
                </p>
              ) : (
                <button className="lt-link" onClick={() => change({ due: Date.now() + day })}>
                  安排 24 小时后复测
                </button>
              )}
            </section>
          )}
          {passed > 0 && (
            <p className="mt-3 text-sm">检测记录 · {passed}/2 题已答对，仅供自查，不计入掌握度。</p>
          )}
        </>
      ) : lessons.some(matches) ? (
        <p className="mt-3">请选择一节匹配的微课。</p>
      ) : null}
      {warning && <p role="alert">{warning}</p>}
    </section>
  )
}

function Extension({
  id,
  record,
  remaining,
}: {
  id: string
  record: (value: string) => void
  remaining: number
}) {
  const turn = id.endsWith('-turn'),
    eff = id.endsWith('-eff')
  const [n, set] = useState(turn ? 4 : eff ? 15 : 3)
  const max = turn ? 12 : eff ? 60 : 10
  const label = turn ? '右力臂' : eff ? '额外功' : '第二支路电流'
  const reading = turn ? n + ' cm' : eff ? n + ' J' : (n / 10).toFixed(1) + ' A'
  const result = turn
    ? '右力矩 ' + 2 * n + ' N·cm，' + (n === 6 ? '保持平衡' : n > 6 ? '右端下沉' : '左端下沉')
    : eff
      ? '总功 ' + (60 + n) + ' J，效率 ' + (6000 / (60 + n)).toFixed(1) + '%'
      : '第一支路 0.2 A，干路 ' + ((2 + n) / 10).toFixed(1) + ' A'
  const row = label + ' ' + reading + ' → ' + result
  const full = row.length + 1 > remaining
  return (
    <fieldset className="my-3 rounded-xl border p-4">
      <legend>变量实验</legend>
      <label>
        {label} · {reading}
        <input
          className="block my-3 w-full accent-teal-700"
          type="range"
          min={0}
          max={max}
          value={n}
          onChange={e => set(Number(e.target.value))}
        />
      </label>
      <output className="block font-semibold" aria-live="polite">
        {result}
      </output>
      <button
        type="button"
        className="lt-btn lt-btn-soft mt-3"
        disabled={full}
        onClick={() => record(row)}
      >
        记录到实验观察
      </button>
      {full && <p>观察栏空间不足，请先整理已有记录。</p>}
    </fieldset>
  )
}
