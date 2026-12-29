'use client'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Mic, Square, X } from 'lucide-react'
import { useVoiceRecorder } from '@/hooks/useVoiceRecorder'
import { useSttReadiness } from '@/lib/stt-readiness'

function eligible(el: Element | null): el is HTMLElement {
  if (
    !(el instanceof HTMLElement) ||
    el.closest('[data-voice="off"],[inert],[aria-hidden="true"],[aria-disabled="true"]')
  )
    return false
  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
    if (
      el.readOnly ||
      el.matches(':disabled') ||
      !['textarea', 'text', 'search', 'tel', 'email', 'url'].includes(el.type)
    )
      return false
    const hints = [
      el.name,
      el.id,
      el.autocomplete,
      el.placeholder,
      el.getAttribute('aria-label'),
      ...Array.from(el.labels ?? [], l => l.textContent),
    ].join(' ')
    return !/password|one-time-code|cc-|api[ _-]?key|secret|token|验证码|密码|口令|密钥|令牌|sk-\.\.\./i.test(
      hints
    )
  }
  return el.matches(
    '[contenteditable="true"],[contenteditable=""],[contenteditable="plaintext-only"]'
  )
}

function insert(el: HTMLElement, text: string) {
  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
    const start = el.selectionStart ?? el.value.length,
      end = el.selectionEnd ?? start
    const next = el.value.slice(0, start) + text + el.value.slice(end)
    if (el.maxLength >= 0 && next.length > el.maxLength) return '超过字数限制，请缩短后再说'
    // Use the native setter so React's change tracker sees the input event.
    const proto =
      el instanceof HTMLInputElement ? HTMLInputElement.prototype : HTMLTextAreaElement.prototype
    Object.getOwnPropertyDescriptor(proto, 'value')!.set!.call(el, next)
    if (el.selectionStart !== null) el.setSelectionRange(start + text.length, start + text.length)
    el.dispatchEvent(
      new InputEvent('input', { bubbles: true, inputType: 'insertText', data: text })
    )
  } else {
    const selection = window.getSelection()
    if (
      !selection ||
      !el.contains(selection.anchorNode) ||
      !el.contains(selection.focusNode) ||
      !document.execCommand?.('insertText', false, text)
    )
      return '请先点选要插入文字的位置'
  }
  return ''
}

export default function FieldDictation() {
  const [field, setField] = useState<HTMLElement | null>(null)
  useEffect(() => {
    function sync(event?: Event) {
      if (event?.target instanceof Element && event.target.closest('[data-dictation-toolbar]'))
        return
      const el = document.activeElement
      if (el?.closest('[data-dictation-toolbar]')) return
      setField(eligible(el) ? el : null)
    }
    function blur(event: FocusEvent) {
      if (!event.relatedTarget) setField(null)
    }
    sync()
    document.addEventListener('focusin', sync)
    document.addEventListener('click', sync)
    document.addEventListener('focusout', blur)
    return () => {
      document.removeEventListener('focusin', sync)
      document.removeEventListener('click', sync)
      document.removeEventListener('focusout', blur)
    }
  }, [])
  return field ? <Toolbar key={fieldKey(field)} field={field} close={() => setField(null)} /> : null
}

// A new field must never inherit a previous field's recording session.
const ids = new WeakMap<HTMLElement, number>()
let sequence = 0
function fieldKey(field: HTMLElement) {
  if (!ids.has(field)) ids.set(field, ++sequence)
  return ids.get(field)
}

function Toolbar({ field, close }: { field: HTMLElement; close: () => void }) {
  const bar = useRef<HTMLDivElement>(null)
  const ready = useSttReadiness()
  const [message, setMessage] = useState('')
  const [opening, setOpening] = useState(false)
  const [system, setSystem] = useState(false)
  const recorder = useVoiceRecorder(text => {
    if (!bar.current || !field.isConnected || !eligible(field)) return
    if (bar.current?.contains(document.activeElement)) field.focus({ preventScroll: true })
    if (document.activeElement === field) setMessage(insert(field, text))
  })
  useLayoutEffect(() => {
    function position() {
      if (!field.isConnected || !eligible(field)) {
        close()
        return
      }
      const node = bar.current
      if (!node) return
      const r = field.getBoundingClientRect()
      const view = window.visualViewport
      const bottom = (view?.offsetTop ?? 0) + (view?.height ?? innerHeight)
      const top = view?.offsetTop ?? 0
      const h = node.offsetHeight
      node.style.left =
        Math.max(6, Math.min(r.right - node.offsetWidth, innerWidth - node.offsetWidth - 6)) + 'px'
      node.style.top =
        Math.max(
          top + 6,
          Math.min(bottom - h - 6, r.top > top + h + 6 ? r.top - h - 5 : r.bottom + 5)
        ) + 'px'
    }
    position()
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(position) : null
    observer?.observe(field)
    if (bar.current) observer?.observe(bar.current)
    const changes = new MutationObserver(position)
    changes.observe(document.body, { childList: true, subtree: true })
    changes.observe(field, { attributes: true })
    window.addEventListener('scroll', position, true)
    window.addEventListener('resize', position)
    window.visualViewport?.addEventListener('resize', position)
    return () => {
      observer?.disconnect()
      changes.disconnect()
      window.removeEventListener('scroll', position, true)
      window.removeEventListener('resize', position)
      window.visualViewport?.removeEventListener('resize', position)
    }
  }, [field, close])
  const recording = recorder.state === 'recording'
  const active = opening || recorder.state !== 'idle'
  async function start() {
    setMessage('')
    setSystem(false)
    setOpening(true)
    try {
      await recorder.start()
    } finally {
      setOpening(false)
    }
  }
  const error = message || recorder.error
  return createPortal(
    <div
      ref={bar}
      data-dictation-toolbar=""
      onMouseDown={e => e.preventDefault()}
      className="fixed z-[2147483646] flex max-w-[95vw] items-center gap-2 rounded-xl border border-blue-200 bg-white p-1 text-sm text-slate-800 shadow-lg"
    >
      {active ? (
        <span role="status" className="max-w-[45vw] truncate px-2">
          {opening
            ? '开启麦克风…'
            : recording
              ? '正在录音'
              : recorder.partial || (system ? '请说话…' : '正在转写…')}
        </span>
      ) : error ? (
        <span role="alert" className="max-w-[48vw] px-2">
          {error}
        </span>
      ) : null}
      {recording ? (
        <button
          type="button"
          className="flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-2 text-white"
          onClick={recorder.stop}
        >
          <Square size={14} />
          完成
        </button>
      ) : null}
      {!active && ready !== false && (
        <button
          type="button"
          onClick={start}
          className="flex shrink-0 items-center gap-1 rounded-lg bg-blue-600 px-3 py-2 text-white"
        >
          <Mic size={17} />
          语音输入
        </button>
      )}
      {!active &&
        (ready === false || recorder.error) &&
        (recorder.browserSttAvailable ? (
          <button
            type="button"
            className="px-2 py-2 text-blue-700"
            onClick={() => {
              setMessage('')
              setSystem(true)
              recorder.startBrowserFallback()
            }}
          >
            系统听写
          </button>
        ) : ready === false ? (
          <span className="px-2">{error ? '' : '请在设置中开启语音识别'}</span>
        ) : null)}
      <button
        type="button"
        aria-label={active ? '取消录音' : '关闭语音输入'}
        className="p-2"
        onClick={() => {
          recorder.cancel()
          close()
        }}
      >
        <X size={17} />
      </button>
    </div>,
    field.closest('dialog[open]') ?? document.body
  )
}
