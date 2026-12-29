'use client'
/**
 * 学生壳：完整知识库管理（只管理当前档案的教材库）。
 *
 * 不显示总览、新建、引擎/连接源——一个档案一个库，聊天的检索绑定
 * 同一个库（见 tutor-kb.ts 与 profiles.kb_name_for）。
 */

import Link from 'next/link'
import { getKnowledgeBaseIngestStatus } from '@/features/knowledge/api/files'
import { apiFetch, apiUrl } from '@/lib/api'
import { findStudentKb, parseKbList, studentKbFailureMessage } from '@/lib/tutor-kb'
import { Suspense, useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import KnowledgePage from '@/components/knowledge/KnowledgePage'
import FeatureDisabled from '@/components/tutor/FeatureDisabled'
import ShelfTabs from '@/components/tutor/ShelfTabs'
import { useTutorProfile } from '@/components/tutor/TutorProfileProvider'
import { useFeatureFlags } from '@/hooks/useFeatureFlags'
import { studentKbName } from '@/lib/tutor-kb'

function ScopedKnowledgePage() {
  const { activeProfile } = useTutorProfile()
  return <KnowledgePage scopedKbName={studentKbName(activeProfile)} />
}

function BookStatus({ name, manage }: { name: string; manage: () => void }) {
  const [files, set] = useState<{ name: string; state: string }[]>([])
  const [message, note] = useState('')
  const [busy, wait] = useState(true)
  const [refresh, update] = useState(0)
  const flags = useFeatureFlags()
  useEffect(() => {
    let alive = true
    wait(true)
    void (async () => {
      try {
        const res = await apiFetch(apiUrl('/api/knowledge-bases/list'), { cache: 'no-store' })
        if (!res.ok) throw Error()
        const kb = findStudentKb(parseKbList(await res.json()), name)
        const rows = kb ? (await getKnowledgeBaseIngestStatus(name)).files : []
        if (alive) {
          set(rows || [])
          note(kb ? studentKbFailureMessage(kb) || '' : '')
        }
      } catch {
        if (alive) {
          set([])
          note('暂时查不到教材状态，请稍后再试。')
        }
      } finally {
        if (alive) wait(false)
      }
    })()
    return () => {
      alive = false
    }
  }, [name, refresh])
  return (
    <section className="lk-learn">
      <div className="lk-band">
        <div>
          <h1 className="lt-h1">教材库</h1>
          <p>想自己读，直接看原文件。想让老师从书里找答案，先看下面的准备情况。</p>
        </div>
        <Link href="/tutor/materials" className="lt-btn lt-btn-primary">
          去资料架选书
        </Link>
      </div>
      <div className="lk-picks">
        {flags.tutorReadingCenter && (
          <Link className="lt-btn lt-btn-soft" href="/tutor/reading">
            继续阅读
          </Link>
        )}
        <Link className="lt-btn lt-btn-soft" href="/tutor/knowledge-map">
          看知识卡
        </Link>
        <button onClick={() => update(refresh + 1)} disabled={busy}>
          刷新状态
        </button>
      </div>
      <section className="lt-card p-5">
        <h2>哪些书可以用来找答案？</h2>
        {busy ? (
          <p role="status">正在查看教材…</p>
        ) : (
          <>
            {message && (
              <details>
                <summary>查找功能还没准备好，仍可看原文件</summary>
                <p>{message}</p>
              </details>
            )}
            {!files.length && !message && (
              <p>这里还没有教材。在资料架选一本书，点「收进教材库」。</p>
            )}
            {files.map(f => (
              <div key={f.name} className="lk-file-row">
                <strong>{f.name.split('/').pop()}</strong>
                {f.state === 'indexed' ? (
                  <span>可以查找 · 讲题还需配置模型</span>
                ) : f.state === 'processing' ? (
                  '正在整理…'
                ) : (
                  '暂时不能查找，可以先读原文'
                )}
              </div>
            ))}
          </>
        )}
      </section>
      <div>
        <button className="lt-btn lt-btn-soft" onClick={manage}>
          家长管理教材与查找设置
        </button>
      </div>
    </section>
  )
}

function KnowledgePageInner() {
  const { activeProfile } = useTutorProfile()
  const [advanced, manage] = useState(false)
  useEffect(() => {
    if (new URLSearchParams(location.search).has('section')) manage(true)
  }, [])

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="shrink-0 px-4 pt-3">
        <ShelfTabs />
      </div>
      {!advanced ? (
        <div className="lt-page lt-scroll">
          <BookStatus
            key={activeProfile.id}
            name={studentKbName(activeProfile)}
            manage={() => manage(true)}
          />
        </div>
      ) : (
        <>
          <div className="px-4 py-2">
            <button className="lt-btn lt-btn-soft" onClick={() => manage(false)}>
              ← 回教材概览
            </button>
          </div>
          <div className="min-h-0 flex-1">
            <Suspense
              fallback={
                <div className="flex min-h-[50vh] items-center justify-center text-[13px] text-[var(--muted-foreground)]">
                  <Loader2 className="h-5 w-5 animate-spin" />
                </div>
              }
            >
              <ScopedKnowledgePage />
            </Suspense>
          </div>
        </>
      )}
    </div>
  )
}

export default function Page() {
  const flags = useFeatureFlags()
  if (!flags.tutorMaterials) {
    return (
      <FeatureDisabled
        title="教材库入口已隐藏"
        description="资料架和教材库暂未开放。以前收进教材库的资料仍保存在这台电脑上。需要开启时，请家长在本机 linkey_features.json 中开启 tutor_materials。"
      />
    )
  }
  return <KnowledgePageInner />
}
