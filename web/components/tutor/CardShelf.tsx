'use client'
import { useEffect, useState } from 'react'
import Link from 'next/link'
import { BookOpen, Star, Network, ChevronRight } from 'lucide-react'
import { apiUrl, apiFetch } from '@/lib/api'

type Card = { id: string; title: string; grade: string; chapter: string }
const subjects: Record<string, string> = {
  math: '数学',
  science: '科学',
  chinese: '语文',
  english: '英语',
  physics: '物理',
  chemistry: '化学',
  biology: '生物',
  geography: '地理',
}
function useStars(owner: string) {
  const key = 'linkey.cardStars.' + owner
  const [items, set] = useState<Card[]>([])
  const [error, warn] = useState(false)
  useEffect(() => {
    try {
      const list = JSON.parse(localStorage.getItem(key) || '[]')
      set(Array.isArray(list) ? list : [])
    } catch {
      warn(true)
    }
  }, [key])
  function toggle(c: Card) {
    const next = items.some(x => x.id === c.id) ? items.filter(x => x.id !== c.id) : [c, ...items]
    try {
      localStorage.setItem(key, JSON.stringify(next))
      set(next)
      warn(false)
    } catch {
      warn(true)
    }
  }
  return { items, toggle, error }
}
export function StarCard({ owner, card }: { owner: string; card: Card }) {
  const { items, toggle, error } = useStars(owner)
  const on = items.some(c => c.id === card.id)
  return (
    <button
      type="button"
      aria-pressed={on}
      className="lt-btn lt-btn-soft"
      onClick={() => toggle(card)}
    >
      <Star size={17} fill={on ? 'currentColor' : 'none'} />
      {error ? '未能保存，请重试' : on ? '已收藏，下次从地图找' : '收藏知识卡'}
    </button>
  )
}
export function CardShelf({
  owner,
  stage,
  openGraph,
}: {
  owner: string
  stage: string
  openGraph: () => void
}) {
  const key = 'linkey.browse.' + owner + '.' + stage
  const { items } = useStars(owner)
  const [subject, pick] = useState('math'),
    [grade, change] = useState(''),
    [chapter, choose] = useState('')
  const [list, fill] = useState<Card[] | null>(null),
    [fail, failed] = useState(false),
    [retry, again] = useState(0)
  useEffect(() => {
    try {
      const prev = JSON.parse(sessionStorage.getItem(key) || 'null')
      if (prev) {
        pick(prev.subject)
        change(prev.grade)
        choose(prev.chapter)
      }
    } catch {}
  }, [key])
  function select(s: string, g = '', c = '') {
    if (s !== subject) {
      fill(null)
      failed(false)
    }
    pick(s)
    change(g)
    choose(c)
    try {
      sessionStorage.setItem(key, JSON.stringify({ subject: s, grade: g, chapter: c }))
    } catch {}
  }
  useEffect(() => {
    const ctrl = new AbortController()
    failed(false)
    apiFetch(apiUrl('/api/knowledge-cards?subject=' + subject), { signal: ctrl.signal })
      .then(r => r.json())
      .then(data => {
        if (!ctrl.signal.aborted) fill(data.cards.filter((x: Card) => x.id && x.title))
      })
      .catch(() => {
        if (!ctrl.signal.aborted) failed(true)
      })
    return () => ctrl.abort()
  }, [subject, retry])
  const band =
    stage === 'primary'
      ? /^[一二三四五六]年级|小学/
      : stage === 'junior'
        ? /^[七八九]年级|初[中一二三]/
        : stage === 'senior'
          ? /高中|高[一二三]|必修/
          : /./
  const grades = Array.from(new Set(list?.map(x => x.grade || '其他'))).sort(
    (a, b) => Number(band.test(b)) - Number(band.test(a))
  )
  const current = grades.includes(grade) ? grade : grades[0]
  const group = list?.filter(x => (x.grade || '其他') === current) || []
  const chapters = Array.from(new Set(group.map(x => x.chapter || '其他')))
  const unit = chapters.includes(chapter) ? chapter : chapters[0]
  const links = (cards: Card[]) => (
    <div className="lk-topic-grid">
      {cards.map(c => (
        <Link key={c.id} href={'/tutor/kp/' + encodeURIComponent(c.id)}>
          <BookOpen size={18} />
          <span>{c.title}</span>
          <ChevronRight size={16} />
        </Link>
      ))}
    </div>
  )
  return (
    <section className="lk-learn">
      <div className="lk-band">
        <div>
          <h1 className="lt-h1">今天想学什么？</h1>
          <p>选学科，再点一张卡。想看知识之间的联系，打开关系图。</p>
        </div>
        <button className="lt-btn lt-btn-soft" onClick={openGraph}>
          <Network size={17} />
          看关系图
        </button>
      </div>
      {items.length > 0 && (
        <details open>
          <summary>我的收藏 · {items.length}</summary>
          {links(items)}
        </details>
      )}
      <div className="lk-picks">
        {Object.entries(subjects).map(([id, label]) => (
          <button key={id} aria-pressed={subject === id} onClick={() => select(id)}>
            {label}
          </button>
        ))}
      </div>
      {fail ? (
        <button className="lt-btn lt-btn-soft" onClick={() => again(retry + 1)}>
          没能打开知识卡，点这里重试
        </button>
      ) : !list ? (
        <p role="status">正在打开知识卡…</p>
      ) : !list.length ? (
        <p>这里暂时没有卡片，换个学科看看。</p>
      ) : (
        <>
          <label>
            年级和课本　
            <select
              className="lt-input !w-auto"
              value={current}
              onChange={e => select(subject, e.target.value)}
            >
              {grades.map(g => (
                <option key={g}>{g}</option>
              ))}
            </select>
          </label>
          {stage && !band.test(current) && <p>当前显示其他学段的内容，可以换学科或换课本。</p>}
          <div className="lk-chapters">
            <div className="lk-picks">
              {chapters.map(ch => (
                <button
                  aria-pressed={ch === unit}
                  key={ch}
                  onClick={() => select(subject, current, ch)}
                >
                  {ch.replace(/^三年级原创试学 · /, '试学 · ')}
                </button>
              ))}
            </div>
            <div>
              <h2>{unit}</h2>
              {links(group.filter(x => (x.chapter || '其他') === unit))}
            </div>
          </div>
        </>
      )}
    </section>
  )
}
