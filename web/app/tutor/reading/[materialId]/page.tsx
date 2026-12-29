'use client'
/**
 * LinkTutor · 阅读器（按 locator 翻页/翻章）
 *
 * 复用 /api/tutor/reading/*：进度、书签、批注、完成记录；朗读走 /api/voice/tts。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  boxOf,
  Picker,
  Conversation,
  eventsFor,
  isAsk,
  isEvent,
  type Box,
} from '@/components/tutor/FamilyThread'
import { confirmLearning } from '@/lib/confirm-learning'
import { familyMode } from '@/components/tutor/FamilyPreference'
import { useTutorProfile } from '@/components/tutor/TutorProfileProvider'
import { getActiveChildId } from '@/lib/tutor-profile-api'
import Link from 'next/link'
import { useParams } from 'next/navigation'
import {
  ArrowLeft,
  Bookmark,
  Check,
  ChevronLeft,
  ChevronRight,
  Loader2,
  Plus,
  Trash2,
} from 'lucide-react'
import RichInlineMarkdown from '@/components/common/RichInlineMarkdown'
import FeatureDisabled from '@/components/tutor/FeatureDisabled'
import { useFeatureFlags } from '@/hooks/useFeatureFlags'
import TutorSpeakButton from '@/components/tutor/TutorSpeakButton'
import TutorInputAssist from '@/components/tutor/TutorInputAssist'
import {
  addReadingAnnotation,
  addReadingBookmark,
  completeReadingSection,
  deleteReadingAnnotation,
  deleteReadingBookmark,
  getReadingMaterial,
  readReadingUnit,
  saveReadingPosition,
  type ReadingDetail,
} from '@/lib/tutor-study-api'

function TutorReadingReaderPageInner() {
  const { activeProfile } = useTutorProfile()
  const mode = familyMode(activeProfile)
  const older = mode === 'optional'
  const allowed = mode !== 'hidden'
  const [expanded, expand] = useState(false)
  const showFamily = allowed && (!older || expanded)
  const params = useParams<{ materialId: string }>()
  const materialId = String(params?.materialId || '')
  const [detail, setDetail] = useState<ReadingDetail | null>(null)
  const [locator, setLocator] = useState(1)
  const [pageImage, setPageImage] = useState('')
  const [zoom, setZoom] = useState(false)
  const [text, setText] = useState('')
  const [loading, setLoading] = useState(true)
  const [unitLoading, setUnitLoading] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [noteText, setNoteText] = useState('')
  const [picking, pick] = useState(false),
    [box, setBox] = useState<Box>()
  const [reason, setReason] = useState('')
  const [quoteText, setQuoteText] = useState('')
  const [nodeId, setNodeId] = useState('')
  const [notice, setNotice] = useState('')
  const saveTimer = useRef<number | null>(null)

  const loadDetail = useCallback(async () => {
    if (!materialId) return null
    const res = await getReadingMaterial(materialId)
    setDetail(res.material)
    return res.material
  }, [materialId])

  const loadUnit = useCallback(
    async (target: number, total?: number) => {
      setUnitLoading(true)
      try {
        const res = await readReadingUnit(materialId, Math.max(1, target))
        setPageImage(res.page_image || '')
        setZoom(false)
        setText((res.text || '').replace(/\[图片\s*\d+[:：][^\]]*\]/g, '').trim())
        setReason('')
        expand(false)
        pick(false)
        setBox(undefined)
        setQuoteText('')
        setLocator(res.locator || target)
        if (total) {
          setDetail(prev => (prev ? { ...prev, unit_count: total } : prev))
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : '读取失败')
        return false
      } finally {
        setUnitLoading(false)
      }
      return true
    },
    [materialId]
  )

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError('')
    void (async () => {
      try {
        const material = await loadDetail()
        if (!alive || !material) return
        const start = Math.max(
          1,
          Math.min(material.unit_count || 1, material.position?.locator || 1)
        )
        await loadUnit(start)
      } catch (err) {
        if (alive) {
          const message = err instanceof Error ? err.message : ''
          setError(
            /invalid material|not found|404/i.test(message)
              ? '资料链接无效或已失效，请回阅读中心重新选择。'
              : /[\u4e00-\u9fff]/.test(message)
                ? message
                : '暂时无法读取资料，请稍后重试。'
          )
        }
      } finally {
        if (alive) setLoading(false)
      }
    })()
    return () => {
      alive = false
    }
  }, [loadDetail, loadUnit])

  const total = detail?.unit_count || 1
  const unitLabel = detail?.unit === 'page' ? '页' : detail?.unit === 'chapter' ? '章' : '节'

  const goTo = async (nextLocator: number) => {
    const target = Math.max(1, Math.min(total, nextLocator))
    if (target === locator) return
    if (unitLoading || !(await loadUnit(target))) return
    const percentage = Math.round((target / total) * 10000) / 10000
    try {
      await saveReadingPosition(materialId, { locator: target, percentage })
      if (saveTimer.current) window.clearTimeout(saveTimer.current)
      saveTimer.current = window.setTimeout(() => {
        void loadDetail().catch(() => undefined)
      }, 300)
    } catch {
      /* 进度保存失败不阻断阅读 */
    }
    setNotice('')
  }

  const bookmarkCurrent = async () => {
    if (busy) return
    setBusy('bookmark')
    try {
      if (detail?.bookmarks.some(b => b.locator === locator)) {
        setNotice('这里已经有书签了')
        return
      }
      await addReadingBookmark(materialId, locator, `第 ${locator} ${unitLabel}`)
      await loadDetail()
      setNotice('已加书签，下次直接点书签回到这里。')
    } catch (err) {
      setError(err instanceof Error ? err.message : '添加书签失败')
    } finally {
      setBusy('')
    }
  }

  const removeBookmark = async (bookmarkId: string) => {
    try {
      await deleteReadingBookmark(materialId, bookmarkId)
      await loadDetail()
    } catch {
      /* ignore */
    }
  }

  const addAnnotation = async (quick?: string) => {
    if (unitLoading || busy || (!quick && !noteText.trim() && !quoteText.trim())) return
    setBusy('annotation')
    setError('')
    try {
      await addReadingAnnotation(materialId, {
        locator,
        source_anchor:
          quick === '问家长'
            ? box
              ? 'family:box:' + box.join(',')
              : 'family:ask'
            : 'personal:note',
        quote: quick === '问家长' ? quoteText.trim() : quick ? '' : quoteText.trim(),
        note: quick === '问家长' && reason ? '问家长 · ' + reason : quick || noteText.trim(),
        kind: 'note',
      })
      if (quick === '问家长') {
        pick(false)
        setBox(undefined)
        setReason('')
        setQuoteText('')
      }
      if (!quick) {
        setNoteText('')
        setQuoteText('')
      }
      await loadDetail()
      setNotice(
        quick === '问家长' ? '已送到这台电脑的家长入口，家长可以看到这一页。' : '批注已保存'
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存批注失败')
    } finally {
      setBusy('')
    }
  }

  const removeAnnotation = async (annotationId: string) => {
    if (
      detail?.annotations.some(a => a.annotation_id === annotationId && isAsk(a)) &&
      !(await confirmLearning('删除提问后，你和家长都看不到这段对话了。确定删除吗？'))
    )
      return
    try {
      await deleteReadingAnnotation(materialId, annotationId)
      await loadDetail()
    } catch {
      /* ignore */
    }
  }

  const markComplete = async () => {
    if (busy) return
    setBusy('complete')
    setError('')
    try {
      const res = await completeReadingSection(materialId, {
        locator,
        node_id: nodeId.trim() || undefined,
      })
      setNotice(
        res.finished
          ? '已读完全部内容，阅读记录已写入学习证据。'
          : `已记录本次阅读进度（${Math.round(res.percentage * 100)}%）${res.evidence_recorded ? '，并写入学习证据' : ''}`
      )
      await loadDetail()
    } catch (err) {
      setError(err instanceof Error ? err.message : '记录失败')
    } finally {
      setBusy('')
    }
  }

  const speakText = useMemo(() => {
    const title = detail?.title || detail?.filename || ''
    return `${title}\n${text}`.slice(0, 4000)
  }, [detail?.filename, detail?.title, text])

  if (loading) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll">
        <div className="flex items-center justify-center gap-2 py-16 text-[12.5px] text-[var(--lt-muted)]">
          <Loader2 size={15} className="animate-spin" /> 正在打开阅读资料…
        </div>
      </div>
    )
  }

  if (!detail) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll">
        <div className="lt-card p-6">
          <div className="lt-empty">
            <span className="lt-empty-icon">
              <Bookmark size={22} />
            </span>
            <div className="text-[14px] font-semibold">{error || '没有找到这份阅读资料'}</div>
            <Link href="/tutor/reading" className="lt-btn lt-btn-soft lt-btn-sm mt-2">
              返回阅读中心
            </Link>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="lt-page lt-scroll">
      <header className="lt-page-head">
        <div className="flex items-start gap-3">
          <Link
            href="/tutor/reading"
            className="lt-btn lt-btn-soft lt-btn-sm mt-1"
            aria-label="返回阅读中心"
          >
            <ArrowLeft size={14} />
          </Link>
          <div className="min-w-0">
            <p className="lt-eyebrow">
              阅读 · 第 {locator} / {total} {unitLabel}
            </p>
            <h1 className="lt-h1 mt-1 !text-[21px]">{detail.title || detail.filename}</h1>
            <p className="text-[11px] text-[var(--lt-muted)]">
              进度 {Math.round(Math.max(0, Math.min(1, locator / Math.max(1, total))) * 100)}%
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {text && <TutorSpeakButton text={speakText} label="朗读本页" />}
          <button
            type="button"
            className="lt-btn lt-btn-soft"
            onClick={() => void bookmarkCurrent()}
            disabled={busy === 'bookmark'}
          >
            <Bookmark size={14} /> 加书签
          </button>
          <button
            type="button"
            className="lt-btn lt-btn-soft"
            onClick={() => void markComplete()}
            disabled={busy === 'complete'}
          >
            {busy === 'complete' ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <Check size={14} />
            )}
            记录读完本{unitLabel}
          </button>
        </div>
      </header>

      {error ? (
        <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
          {error}
        </div>
      ) : null}
      {notice ? <p className="text-[12px] text-[var(--lt-teal)]">{notice}</p> : null}

      <div className="lk-picks">
        <Link className="lt-btn lt-btn-soft" href="/tutor/reading">
          ← 回阅读中心
        </Link>
        {total > 1 && (
          <label>
            翻到　
            <select
              className="lt-input !w-auto"
              value={locator}
              disabled={unitLoading || !!busy}
              onChange={e => void goTo(Number(e.target.value))}
            >
              {Array.from({ length: total }, (_, i) => (
                <option key={i} value={i + 1}>
                  第 {i + 1} {unitLabel}
                </option>
              ))}
            </select>
          </label>
        )}
        <span>点一下做标记</span>
        {['没看懂', '记重点'].map(tag => (
          <button
            key={tag}
            aria-pressed={detail.annotations.some(a => a.locator === locator && a.note === tag)}
            disabled={
              !!busy ||
              unitLoading ||
              detail.annotations.some(a => a.locator === locator && a.note === tag)
            }
            onClick={() => void addAnnotation(tag)}
          >
            {tag}
          </button>
        ))}
      </div>
      {older && (
        <button
          className="lt-btn lt-btn-soft"
          aria-expanded={expanded}
          onClick={() => {
            expand(!expanded)
            pick(false)
            setBox(undefined)
          }}
        >
          {expanded ? '收起求助' : '需要时再问家长'}
        </button>
      )}
      {showFamily && (
        <div id="ask-actions" className="lk-picks rounded-xl bg-blue-50 p-3">
          {pageImage && (
            <button
              aria-pressed={picking}
              onClick={() => {
                pick(!picking)
                setBox(undefined)
              }}
            >
              {picking ? '取消圈选' : '圈出题目'}
            </button>
          )}
          {picking && !box && <strong>在下面的试卷上按住拖动，框住一道题</strong>}
          {quoteText && !pageImage && <mark className="max-w-xs truncate">已选：{quoteText}</mark>}
          {picking && box && <strong>已圈好，可以重新拖动</strong>}
          {(!detail.annotations.some(a => a.locator === locator && isAsk(a)) ||
            (picking && box) ||
            (!pageImage && quoteText)) &&
            (!picking || box) && (
              <>
                <span>点“问家长”才会分享这一页。可以先选原因</span>
                {['题意看不懂', '不知道怎么做', '帮我检查'].map(t => (
                  <button
                    key={t}
                    aria-pressed={reason === t}
                    onClick={() => setReason(reason === t ? '' : t)}
                  >
                    {t}
                  </button>
                ))}
                <button
                  className="lt-btn lt-btn-primary"
                  disabled={!!busy || unitLoading}
                  onClick={() => void addAnnotation('问家长')}
                >
                  问家长
                </button>
              </>
            )}
        </div>
      )}
      {showFamily &&
        !picking &&
        detail.annotations
          .filter(a => a.locator === locator && isAsk(a))
          .map((a, i) => (
            <div key={a.annotation_id}>
              <b>
                第 {i + 1} 个问题 · {a.note}
              </b>
              {a.quote && <mark>{a.quote}</mark>}
              {pageImage && boxOf(a) && (
                <button
                  className="lt-btn lt-btn-soft"
                  onClick={() => {
                    setBox(boxOf(a))
                    const panel = document.querySelector('[aria-label="原页预览"]')
                    const img = panel?.querySelector('img'),
                      b = boxOf(a)
                    if (panel && img && b) {
                      panel.scrollTop = img.height * b[1] - 40
                      panel.scrollLeft = img.width * b[0] - 40
                      panel.scrollIntoView({ block: 'center' })
                    }
                  }}
                >
                  看圈题位置
                </button>
              )}
              <Conversation
                owner={getActiveChildId()}
                id={materialId}
                parent={false}
                ask={a}
                events={eventsFor(a, detail.annotations)}
                update={e =>
                  setDetail(prev =>
                    prev ? { ...prev, annotations: [...prev.annotations, e] } : prev
                  )
                }
              />
            </div>
          ))}
      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_280px]">
        <main className="lt-card p-4">
          <div className="min-h-[280px] whitespace-pre-wrap text-[14px] leading-[1.85]">
            {unitLoading ? (
              <div className="flex items-center justify-center gap-2 py-12 text-[12.5px] text-[var(--lt-muted)]">
                <Loader2 size={15} className="animate-spin" /> 正在翻页…
              </div>
            ) : pageImage ? (
              <div className="space-y-2">
                <button
                  type="button"
                  aria-pressed={zoom}
                  className="lt-btn lt-btn-soft lt-btn-sm"
                  onClick={() => setZoom(v => !v)}
                >
                  {zoom ? '适应宽度' : '放大原页'}
                </button>
                <div
                  className="overflow-auto max-h-[65vh]"
                  key={locator}
                  tabIndex={0}
                  aria-label="原页预览"
                >
                  <Picker
                    src={pageImage}
                    alt={`原文第 ${locator} 页`}
                    zoom={zoom}
                    active={picking}
                    box={
                      box ||
                      (showFamily && !picking
                        ? boxOf(
                            detail.annotations
                              .filter(a => a.locator === locator && isAsk(a))
                              .slice(-1)[0]
                          )
                        : undefined)
                    }
                    change={b => {
                      setBox(b)
                      requestAnimationFrame(() =>
                        document.getElementById('ask-actions')?.scrollIntoView({ block: 'nearest' })
                      )
                    }}
                  />
                </div>
                {text && (
                  <details>
                    <summary className="cursor-pointer">查看提取的文字</summary>
                    {text}
                  </details>
                )}
              </div>
            ) : text ? (
              <div className="whitespace-pre-wrap">
                {showFamily && (
                  <button
                    className="lt-btn lt-btn-soft"
                    onClick={() => {
                      expand(true)
                      pick(!picking)
                    }}
                  >
                    {picking ? '取消选段' : '选择要问的段落'}
                  </button>
                )}
                {picking
                  ? text
                      .split(/\n+/)
                      .filter(Boolean)
                      .map((t, i) => (
                        <button
                          className="block w-full rounded-lg border p-2 text-left hover:bg-blue-50 aria-pressed:bg-blue-100"
                          key={i}
                          aria-pressed={quoteText === t}
                          onClick={() => {
                            setQuoteText(t)
                            requestAnimationFrame(() =>
                              document
                                .getElementById('ask-actions')
                                ?.scrollIntoView({ block: 'center' })
                            )
                            pick(false)
                          }}
                        >
                          {t}
                        </button>
                      ))
                  : text}
              </div>
            ) : (
              <p className="text-[12.5px] text-[var(--lt-muted)]">
                这一{unitLabel}没有可显示的文字（可能是纯图片页）。
              </p>
            )}
          </div>
          <div className="mt-5 flex items-center justify-between gap-2 border-t border-[var(--lt-line)] pt-3">
            <button
              type="button"
              className="lt-btn lt-btn-soft"
              disabled={unitLoading || locator <= 1}
              onClick={() => void goTo(locator - 1)}
            >
              <ChevronLeft size={14} /> 上一{unitLabel}
            </button>
            <span className="text-[11px] text-[var(--lt-muted)]">
              {locator} / {total}
            </span>
            <button
              type="button"
              className="lt-btn lt-btn-primary"
              disabled={unitLoading || locator >= total}
              onClick={() => void goTo(locator + 1)}
            >
              下一{unitLabel} <ChevronRight size={14} />
            </button>
          </div>
        </main>

        <aside className="space-y-3">
          <section className="lt-card p-3">
            <div className="text-[11px] font-semibold text-[var(--lt-muted)]">
              写批注（当前位置）
            </div>
            <input
              data-voice="off"
              value={quoteText}
              onChange={e => setQuoteText(e.target.value)}
              placeholder="摘录（可选；可语音/拍照）"
              className="mt-2 w-full rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12px]"
            />
            <TutorInputAssist
              className="mt-1.5"
              compact
              disabled={busy === 'annotation'}
              photoTitle="拍摘录"
              photoHint="拍下书上的重点句，识别后填入摘录。"
              onText={text =>
                setQuoteText(prev => `${prev}${prev ? ' ' : ''}${text.replace(/\s+/g, ' ').trim()}`)
              }
            />
            <textarea
              data-voice="off"
              value={noteText}
              onChange={e => setNoteText(e.target.value)}
              placeholder="我的想法 / 疑问 / 重点（可语音说 / 拍照 / 导入）"
              className="mt-1.5 min-h-[72px] w-full rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12px]"
            />
            <TutorInputAssist
              className="mt-1.5"
              compact
              disabled={busy === 'annotation'}
              photoTitle="拍笔记"
              photoHint="拍下你的手写笔记，识别后填入批注。"
              onText={text => setNoteText(prev => `${prev}${prev ? '\n' : ''}${text}`)}
            />
            <button
              type="button"
              className="lt-btn lt-btn-primary lt-btn-sm mt-2 w-full"
              onClick={() => void addAnnotation()}
              disabled={busy === 'annotation'}
            >
              {busy === 'annotation' ? (
                <Loader2 size={12} className="animate-spin" />
              ) : (
                <Plus size={12} />
              )}{' '}
              保存批注
            </button>
            <input
              value={nodeId}
              onChange={e => setNodeId(e.target.value)}
              placeholder="知识点编号（选填，不知道可以留空。填写后会计入学情记录）"
              className="mt-2 w-full rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[11.5px]"
            />
          </section>

          {detail.bookmarks.length > 0 ? (
            <section className="lt-card p-3">
              <div className="text-[11px] font-semibold text-[var(--lt-muted)]">
                书签（{detail.bookmarks.length}）
              </div>
              <div className="mt-2 space-y-1">
                {detail.bookmarks.map(bm => (
                  <div
                    key={bm.bookmark_id}
                    className="flex items-center justify-between gap-1 rounded-lg border border-[var(--lt-line)] px-2 py-1.5 text-[11.5px]"
                  >
                    <button
                      type="button"
                      className="min-w-0 flex-1 truncate text-left"
                      onClick={() => void goTo(bm.locator)}
                    >
                      第 {bm.locator} {unitLabel}
                      {bm.label &&
                      ![
                        `第 ${bm.locator} ${unitLabel}`,
                        `第 ${bm.locator} ${detail.unit}`,
                      ].includes(bm.label.trim())
                        ? ` · ${bm.label}`
                        : ''}
                    </button>
                    <button
                      type="button"
                      className="lt-btn lt-btn-soft lt-btn-sm"
                      onClick={() => void removeBookmark(bm.bookmark_id)}
                    >
                      <Trash2 size={10} />
                    </button>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          {detail.annotations.filter(a => !isEvent(a) && (showFamily || !isAsk(a))).length > 0 ? (
            <section className="lt-card p-3">
              <div className="text-[11px] font-semibold text-[var(--lt-muted)]">
                批注（{detail.annotations.filter(a => !isEvent(a) && (showFamily || !isAsk(a))).length}
                ）
              </div>
              <div className="mt-2 space-y-2">
                {detail.annotations
                  .filter(a => !isEvent(a) && (showFamily || !isAsk(a)))
                  .map(an => (
                    <div
                      key={an.annotation_id}
                      className="rounded-lg border border-[var(--lt-line)] p-2 text-[11.5px]"
                    >
                      <div className="flex items-center justify-between gap-1 text-[10.5px] text-[var(--lt-muted)]">
                        <button
                          type="button"
                          className="underline-offset-2 hover:underline"
                          onClick={() => void goTo(an.locator)}
                        >
                          第 {an.locator} {unitLabel}
                        </button>
                        <button
                          type="button"
                          className="lt-btn lt-btn-soft lt-btn-sm"
                          onClick={() => void removeAnnotation(an.annotation_id)}
                        >
                          <Trash2 size={10} />
                        </button>
                      </div>
                      {an.quote ? (
                        <div className="mt-1 italic text-[var(--lt-muted)]">“{an.quote}”</div>
                      ) : null}
                      {an.note ? (
                        <div className="mt-1 whitespace-pre-wrap">
                          <RichInlineMarkdown content={an.note} />
                        </div>
                      ) : null}
                    </div>
                  ))}
              </div>
            </section>
          ) : null}
        </aside>
      </div>
    </div>
  )
}

export default function TutorReadingReaderPage() {
  const flags = useFeatureFlags()
  if (!flags.tutorReadingCenter) {
    return (
      <FeatureDisabled
        title="阅读中心入口已隐藏"
        description="本阶段阅读中心暂时下线，已上传的阅读资料与批注仍保留在本机数据中。如需恢复，可在本机配置 linkey_features.json 开启 tutor_reading_center。"
      />
    )
  }
  return <TutorReadingReaderPageInner />
}
