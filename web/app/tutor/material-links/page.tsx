'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { setPendingPromptPayload } from '@/lib/pending-prompt'
import { useEffect, useRef, useState } from 'react'
import { apiFetch, apiUrl } from '@/lib/api'
import ShelfTabs from '@/components/tutor/ShelfTabs'
import { useTutorProfile } from '@/components/tutor/TutorProfileProvider'
import { useFeatureFlags } from '@/hooks/useFeatureFlags'

type Source = { id: string; name: string; archive?: boolean }
type Point = {
  id: string
  title: string
  count: number
  level: number | null
  mistakes: { id: string; text: string }[]
  explanations: { id: number; question: string; solution: string }[]
  explanation_count: number
  related?: Source[]
}
type Report = {
  selected: string
  sources: Source[]
  conflicts: string[]
  units: {
    ordinal: number
    label: string
    page: number
    method: string
    excerpt: string
    ids: string[]
  }[]
  info: null | {
    kind: string
    subject: string
    subject_label: string
    grade: number
    band_label: string
    semester: string
    edition_label: string
  }
  points: Point[]
}
const labels: Record<string, string> = {
  paper: '试卷',
  textbook: '教材',
  handout: '讲义',
  homework: '作业',
  other: '资料',
}

function Overview({ child }: { child: string }) {
  const router = useRouter()
  const flags = useFeatureFlags()
  const [source, setSource] = useState('')
  const [revision, refresh] = useState(0)
  const [data, setData] = useState<Report>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)
  const [focus, setFocus] = useState('')
  const batch = useRef<AbortController | null>(null)
  const [progress, setProgress] = useState('')
  const [summary, setSummary] = useState('')
  useEffect(() => () => batch.current?.abort(), [])
  async function linkAll() {
    if (!data || batch.current) return
    const controller = new AbortController()
    batch.current = controller
    setSummary('')
    let failed = 0
    let done = 0
    for (const item of data.sources) {
      if (controller.signal.aborted) break
      setProgress('正在关联 ' + (done + 1) + ' / ' + data.sources.length)
      const params = new URLSearchParams({ child_id: child, source: item.id })
      try {
        const res = await apiFetch(apiUrl('/api/homework/material-links?' + params), {
          signal: controller.signal,
        })
        if (!res.ok || !(await res.json()).units?.length) failed++
      } catch {
        if (controller.signal.aborted) break
        failed++
      }
      done++
    }
    batch.current = null
    setProgress('')
    setSummary(
      '已分析 ' + (done - failed) + ' 份资料' + (failed ? '，另有 ' + failed + ' 份暂不可用' : '')
    )
    refresh(n => n + 1)
  }
  useEffect(() => {
    const controller = new AbortController()
    setBusy(true)
    setError('')
    setFocus('')
    const params = new URLSearchParams({ child_id: child, source })
    apiFetch(apiUrl('/api/homework/material-links?' + params), { signal: controller.signal })
      .then(async res => {
        if (!res.ok)
          throw new Error(
            res.status === 404
              ? '资料已变更，请重新加载列表。'
              : '暂时无法分析，请等待索引完成后重试。'
          )
        return (await res.json()) as Report
      })
      .then(result => {
        if (!controller.signal.aborted) setData(result)
      })
      .catch(err => {
        if (!controller.signal.aborted) setError(err.message)
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false)
      })
    return () => controller.abort()
  }, [child, source, revision])

  function teach(point: Point, mode: 'deep_solve'|'visualize'|'video_lesson'|'micro') {
    if (!data?.info || data.conflicts.length) return
    const question = data.units.find(u=>u.ids.includes(point.id))?.excerpt || ''
    const action = {deep_solve:'请沿用资料中的讲法，先解释关键一步，再引导我自己完成。',
      visualize:'请把资料中的方法画成分步图解，解释图中每个量。',
      video_lesson:'请制作讲题视频，分步演示资料中这道题或例子。',
      micro:'请制作一节适合我的微课，包含一个新例子和一道自检题。'}[mode]
    const text = action + '知识点：' + point.title + (mode==='micro'||!question ? '' : '\n题目：'+question.split(/参考答案|标准答案|正确答案|【解析】|【答案】|答案\s*[:：]|解析\s*[:：]/)[0])
    const sent = setPendingPromptPayload({text, capability:mode==='micro'?'video_lesson':mode,
      tools:[],autoConfig:true,solveOwner:child,createdAt:Date.now(),subject:data.info.subject,
      materialLesson:{source:data.selected,point:point.id,micro:mode==='micro'}})
    if(sent) router.push('/tutor/chat')
    else setSummary('暂时不能打开讲解，请刷新后重试。')
  }
  const info = data?.info
  const points = new Map(data?.points.map(p => [p.id, p]))
  const units =
    data?.units.filter(u => !focus || (focus === '?' ? !u.ids.length : u.ids.includes(focus))) ?? []
  const pending = data?.units.filter(u => !u.ids.length).length ?? 0
  const reviewCount = new Set(data?.points.flatMap(p => p.mistakes.map(m => m.id))).size
  return (
    <div className="lk-study mx-auto w-full max-w-5xl space-y-5 p-5">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">资料与学情</h1>
          <p className="mt-1 text-sm text-[var(--muted-foreground)]">
            选一个知识点，把原文和做错的题放在一起看。还想不起来时，翻翻以前的讲解。查看资料不会改变掌握等级。
          </p>
        </div>
        <button
          className="lt-btn lt-btn-soft"
          disabled={busy || !!progress}
          onClick={() => {
            if (error) setSource('')
            refresh(n => n + 1)
          }}
        >
          刷新
        </button>
      </header>
      {!!data?.sources.length && (
        <select
          disabled={!!progress}
          aria-label="选择学习资料"
          className="w-full rounded-lg border bg-[var(--background)] p-3 text-sm"
          value={source || data.selected}
          onChange={e => setSource(e.target.value)}
        >
          {data.sources.map(s => (
            <option key={s.id} value={s.id}>
              {s.archive ? '原卷档案' : '教材库'} · {s.name}
            </option>
          ))}
        </select>
      )}
      {data && data.sources.length > 1 && !error && (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <button
            className="lt-btn lt-btn-soft lt-btn-sm"
            disabled={busy}
            onClick={() => (progress ? batch.current?.abort() : void linkAll())}
          >
            {progress ? '停止关联' : '关联全部资料'}
          </button>
          <span role="status">
            {progress || summary || '分析后可在同一知识点下切换教材、讲义和试卷。'}
          </span>
        </div>
      )}
      {!busy && data?.sources.length === 1 && summary && <p role="status">{summary}</p>}
      {busy ? (
        <p role="status">正在整理知识点与学习记录…</p>
      ) : error ? (
        <p role="alert">{error}</p>
      ) : !data || !info ? (
        <p>
          还没有可分析的资料。请先把文件
          <Link className="underline" href="/tutor/materials">
            收进教材库
          </Link>
          ，或在作业中识别试卷。
        </p>
      ) : (
        <>
          <div className="flex flex-wrap gap-2 text-sm">
            {[
              labels[info.kind],
              info.subject_label,
              info.grade
                ? info.grade > 9
                  ? '高' + (info.grade - 9)
                  : info.grade + '年级'
                : info.band_label,
              info.semester,
              info.edition_label,
            ]
              .filter(Boolean)
              .map(v => (
                <span key={v} className="rounded-md bg-[var(--muted)] px-2 py-1">
                  {v}
                </span>
              ))}
          </div>
          {!!data.conflicts.length && (
            <p className="text-sm text-amber-700">
              资料的学段或教材版本与当前档案不一致。请核对资料，答疑默认会筛除不匹配的来源。
            </p>
          )}
          {!data.units.length ? (
            <p>没有可验证的正文。请检查索引，扫描试卷可先用作业读题。</p>
          ) : (
            <>
              <section className="grid grid-cols-3 gap-3">
                {[
                  [data.points.length, '关联知识点'],
                  [reviewCount, '待复习错题'],
                  [pending, '待确认片段'],
                ].map(([n, title]) => (
                  <div key={title} className="rounded-xl border p-3">
                    <strong className="block text-2xl">{n}</strong>
                    <span className="text-sm">{title}</span>
                  </div>
                ))}
              </section>
              <h2 className="font-semibold">知识点与复习顺序</h2>
              <p className="text-xs text-[var(--muted-foreground)]">
                有待复习错题的知识点排在前面。L3
                及以上表示可独立完成，暂无记录不代表未掌握。自动匹配请对照原文确认。
              </p>
              <div className="space-y-2">
                {data.points.map(p => (
                  <details key={p.id} className="rounded-xl border p-3 text-sm">
                    <summary className="cursor-pointer font-medium">
                      {p.title} · {p.level == null ? '暂无记录' : 'L' + p.level} ·{' '}
                      {p.mistakes.length} 道错题 · {p.explanation_count} 道已讲题
                    </summary>
                    <div className="mt-3 flex flex-wrap gap-3 text-[var(--primary)]">
                      <Link href={'/tutor/kp/' + encodeURIComponent(p.id)}>知识卡</Link>
                      <button
                        onClick={() => {
                          setFocus(p.id)
                          document.getElementById('material-evidence')?.scrollIntoView()
                        }}
                      >
                        查看 {p.count} 处原文
                      </button>
                      <Link href={'/tutor/knowledge-map?focus=' + encodeURIComponent(p.id)}>
                        知识地图
                      </Link>
                    </div>
                    {!data.conflicts.length && <div className="mt-3 flex flex-wrap gap-2">
                      <button className="lt-btn lt-btn-soft lt-btn-sm" onClick={()=>teach(p,'deep_solve')}>按资料讲解</button>
                      <button className="lt-btn lt-btn-soft lt-btn-sm" onClick={()=>teach(p,'visualize')}>分步图解</button>
                      <button className="lt-btn lt-btn-soft lt-btn-sm" onClick={()=>teach(p,'video_lesson')}>视频讲题</button>
                      <button className="lt-btn lt-btn-soft lt-btn-sm" onClick={()=>teach(p,'micro')}>我的专属微课</button>
                      {flags.tutorPracticeCenter && <Link className="lt-btn lt-btn-soft lt-btn-sm"
                        href={'/tutor/practice?material='+encodeURIComponent(data.selected)+'&point='+encodeURIComponent(p.id)}>靶向练习</Link>}
                    </div>}
                    {p.mistakes.map(m => (
                      <Link
                        key={m.id}
                        className="mt-2 block underline"
                        href={'/tutor/mistakes?focus=' + encodeURIComponent(m.id)}
                      >
                        复习错题 · {m.text}
                      </Link>
                    ))}
                    {p.explanations.map(t => (
                      <details key={t.id} className="mt-2">
                        <summary className="cursor-pointer">查看上次讲解 · {t.question}</summary>
                        <div className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-[var(--muted)] p-3">
                          {t.solution}
                        </div>
                      </details>
                    ))}
                    {p.related?.map(r => (
                      <button
                        key={r.id}
                        className="mt-2 block text-left underline"
                        onClick={() => setSource(r.id)}
                      >
                        关联资料 · {r.name}
                      </button>
                    ))}
                  </details>
                ))}
              </div>
              <section id="material-evidence" className="space-y-3">
                <div className="flex flex-wrap items-center gap-3">
                  <h2 className="font-semibold">原文对照</h2>
                  <button className="lt-btn lt-btn-soft lt-btn-sm" onClick={() => setFocus('')}>
                    全部 {data.units.length}
                  </button>
                  {!!pending && (
                    <button className="lt-btn lt-btn-soft lt-btn-sm" onClick={() => setFocus('?')}>
                      待确认 {pending}
                    </button>
                  )}
                  {focus && points.get(focus)?.title}
                </div>
                {units.map(u => (
                  <article key={u.ordinal} className="border-t py-3 text-sm">
                    <div className="text-xs text-[var(--muted-foreground)]">
                      {u.page ? '第 ' + u.page + ' 页 · ' : ''}
                      {u.label} · {u.method}
                    </div>
                    <p className="my-2 whitespace-pre-wrap break-words">{u.excerpt}</p>
                    {u.ids.map(id => (
                      <Link
                        key={id}
                        className="mr-3 inline-block text-[var(--primary)]"
                        href={'/tutor/kp/' + encodeURIComponent(id)}
                      >
                        {points.get(id)?.title}
                      </Link>
                    ))}
                  </article>
                ))}
              </section>
            </>
          )}
        </>
      )}
    </div>
  )
}

export default function Page() {
  const { activeProfile } = useTutorProfile()
  const flags = useFeatureFlags()
  if (!flags.tutorMaterials) return <p>学习资料功能未启用。</p>
  return (
    <main className="h-full overflow-auto">
      <div className="px-4 pt-3">
        <ShelfTabs />
      </div>
      <Overview key={activeProfile.id} child={activeProfile.id} />
    </main>
  )
}
