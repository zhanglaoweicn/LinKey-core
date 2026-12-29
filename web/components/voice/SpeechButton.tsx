'use client'

import { playChunks,voiceTiming } from '@/lib/voice-stream'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Loader2, Play, Square, Volume2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import Tooltip from '@/shared/ui/Tooltip'
import { apiFetch, apiUrl } from '@/lib/api'
import { notify } from '@/lib/notifications'
import { useVoiceAutoplay } from '@/hooks/useVoiceAutoplay'
import { SPEECH_PLAYBACK_FAILURE_MESSAGE, SPEECH_TIMEOUT_MESSAGE } from '@/lib/voice-settings'

// Speaker button: synthesizes this one reply and plays it. Auto-play of later
// replies is a Settings preference (`autoPlayFresh`), not a first-click prompt.
import { preferences } from "@/lib/voice-device"
import { claimSpeech, releaseSpeech, voiceHeld } from '@/lib/speech-focus'
// 50 ms of playable unsigned 8-bit PCM silence; an empty WAV cannot unlock playback.
const SILENT_UNLOCK_WAV =
  'data:audio/wav;base64,UklGRrQBAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YZABAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICA'

async function ttsErrorMessage(resp: Response): Promise<string> {
  try {
    const body = (await resp.json()) as { detail?: unknown }
    if (typeof body.detail === 'string' && body.detail.trim()) return body.detail
    if (Array.isArray(body.detail)) {
      const first = body.detail[0] as { msg?: string } | undefined
      if (typeof first?.msg === 'string' && first.msg.trim()) return first.msg
    }
  } catch {
    /* non-JSON error body */
  }
  return ''
}

export function PlayAudioButton({
  content,
  conversationKey,
  autoPlayFresh,
  selection = false,
  playbackRate = preferences().rate,
  tutorLabel,
  compact,
  className,
}: {
  content: string
  conversationKey?: string
  autoPlayFresh: boolean
  playbackRate?: number
  selection?: boolean
  tutorLabel?: string
  compact?: boolean
  className?: string
}) {
  const { t, i18n } = useTranslation()
  const { autoplayEnabled } = useVoiceAutoplay(conversationKey)
  const [state, setState] = useState<'idle' | 'loading' | 'playing'>('idle')
  const pcmRef = useRef<AudioContext|null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const rateRef = useRef(playbackRate)
  useEffect(() => {
    rateRef.current = playbackRate
    if (audioRef.current) audioRef.current.playbackRate = playbackRate
  }, [playbackRate])
  const urlRef = useRef<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const genRef = useRef(0)
  const autoPlayedRef = useRef(false)
  const playbackOwnerRef = useRef<object>({})
  const [systemVoice, setSystemVoice] = useState(false)
  const browserSpeechRef = useRef(false)

  const cleanup = useCallback(() => {
    if (browserSpeechRef.current && typeof window !== "undefined" && window.speechSynthesis) {
      window.speechSynthesis.cancel()
      browserSpeechRef.current = false
    }
    if(pcmRef.current){void pcmRef.current.close().catch(()=>{});pcmRef.current=null}
    abortRef.current?.abort()
    abortRef.current = null
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current = null
    }
    if (urlRef.current) {
      URL.revokeObjectURL(urlRef.current)
      urlRef.current = null
    }
  }, [])

  const stop = useCallback(() => {
    genRef.current += 1
    cleanup()
    setState('idle')
    releaseSpeech(playbackOwnerRef.current)
  }, [cleanup])

  /** 没有配置 TTS 模型时，用系统自带朗读兜底；不依赖云端/Key。 */
  const speakWithBrowser = useCallback(
    (text: string, gen: number): boolean => {
      if (typeof window === "undefined" || !window.speechSynthesis) return false
      try {
        window.speechSynthesis.cancel()
        const utter = new SpeechSynthesisUtterance(text)
        utter.lang = i18n?.language?.startsWith("en") ? "en-US" : "zh-CN"
        utter.rate = rateRef.current
        utter.onend = () => {
          if (gen !== genRef.current) return
          setState("idle")
          cleanup()
          releaseSpeech(playbackOwnerRef.current)
        }
        utter.onerror = () => {
          if (gen !== genRef.current) return
          notify(t(SPEECH_PLAYBACK_FAILURE_MESSAGE), { tone: "error" })
          stop()
        }
        browserSpeechRef.current = true
        window.speechSynthesis.speak(utter)
        setSystemVoice(true)
        notify("在线合成不可用，本次使用系统朗读。可在设置中检查语音模型。", { tone: "info" })
        setState("playing")
        return true
      } catch {
        return false
      }
    },
    [cleanup, i18n?.language, stop, t],
  )

  const play = useCallback(async () => {
    if(voiceHeld())return
    claimSpeech(playbackOwnerRef.current, stop, ()=>{
      const ctx=pcmRef.current
      if(ctx && ctx.state==='running'){
        const suspended=ctx.suspend().then(()=>true,()=>false)
        return async()=>{
          if(!await suspended || pcmRef.current!==ctx)throw Error()
          await ctx.resume()
        }
      }
      const source=audioRef.current
      if(source && urlRef.current && !source.paused){
        source.pause()
        return ()=>source.play()
      }
    })
    const gen = ++genRef.current
    abortRef.current?.abort()
    const startedAt = performance.now()
    let streamed=false
    const ac = new AbortController()
    abortRef.current = ac
    setSystemVoice(false)
    setState('loading')

    // WebKit evaluates media playback eligibility when play() is called. Keep
    // this element unlocked in the click task, then replace its source after
    // synthesis completes rather than constructing a new audio element then.
    const audio = new Audio(SILENT_UNLOCK_WAV)
    audioRef.current = audio
    void Promise.resolve(audio.play()).catch(() => {
      /* Unlocking playback can fail on clients that already permit it. */
    })

    try {
      // Let the active provider apply the user's configured voice, format and
      // language. Provider-specific voice IDs are not portable across services.
      const resp = await apiFetch(apiUrl('/api/voice/tts'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...(typeof window.AudioContext==='function'?{Accept:'application/x-ndjson'}:{}) },
        body: JSON.stringify({ text: content }),
        signal: ac.signal,
      })
      if (gen !== genRef.current) return
      if (!resp.ok) {
        const detail = await ttsErrorMessage(resp)
        if (gen !== genRef.current) return
        // 学生端常见：还没配置 TTS 模型。直接报错会打断阅读，
        // 先用系统朗读兜底；系统没有语音再显示配置提示。
        if (speakWithBrowser(content, gen)) {
          return
        }
        notify(
          t(
            detail ||
              (resp.status === 504 ? SPEECH_TIMEOUT_MESSAGE : SPEECH_PLAYBACK_FAILURE_MESSAGE)
          ),
          { tone: 'error' }
        )
        stop()
        return
      }
      if(resp.headers?.get?.("content-type")?.includes("application/x-ndjson")){
        const ctx=new AudioContext()
        pcmRef.current=ctx
        await playChunks(resp,ctx,ac.signal,()=>rateRef.current,()=>{
          streamed=true
          voiceTiming("tts_first_scheduled",startedAt)
          setState("playing")
        })
        if(gen===genRef.current)stop()
        return
      }
      const blob = await resp.blob()
      if (!blob.size) throw new Error('Speech returned empty audio')
      if (gen !== genRef.current) return
      if (urlRef.current) {
        URL.revokeObjectURL(urlRef.current)
        urlRef.current = null
      }
      const url = URL.createObjectURL(blob)
      urlRef.current = url
      audio.src = url
      audio.load()
      audio.playbackRate = rateRef.current
      audio.onended = () => {
        if (gen !== genRef.current) return
        setState('idle')
        cleanup()
        releaseSpeech(playbackOwnerRef.current)
      }
      audio.onerror = () => {
        if (gen !== genRef.current) return
        notify(t(SPEECH_PLAYBACK_FAILURE_MESSAGE), {
          tone: 'error',
        })
        stop()
      }
      await audio.play()
      if (gen !== genRef.current) {
        audio.pause()
        return
      }
      voiceTiming('tts_file_play',startedAt)
      setState('playing')
    } catch {
      if (gen !== genRef.current) return
      if (ac.signal.aborted) return
      if(pcmRef.current){void pcmRef.current.close().catch(()=>{});pcmRef.current=null}
      if (!streamed && !urlRef.current && speakWithBrowser(content, gen)) return
      notify(t(SPEECH_PLAYBACK_FAILURE_MESSAGE), {
        tone: 'error',
      })
      stop()
    }
  }, [cleanup, content, speakWithBrowser, stop, t])

  const handleClick = useCallback(() => {
    if (state === 'playing' || state === 'loading') {
      stop()
      return
    }
    void play()
  }, [play, state, stop])

  // Auto-play a freshly-generated reply when Settings auto-play is on.
  useEffect(() => {
    if (!autoPlayFresh || !autoplayEnabled) return
    if (autoPlayedRef.current) return
    if (!content.trim()) return
    const id = window.setTimeout(() => {
      autoPlayedRef.current = true
      void play()
    }, 0)
    return () => window.clearTimeout(id)
  }, [autoPlayFresh, autoplayEnabled, content, play])

  useEffect(
    () => () => {
      genRef.current += 1
      cleanup()
      releaseSpeech(playbackOwnerRef.current)
    },
    [cleanup]
  )

  const system = state === 'playing' && systemVoice
  const action = state === 'loading' ? '取消合成' : system ? '停止系统朗读' : '停止朗读'
  if (tutorLabel !== undefined) {
    const label = state === 'idle' ? tutorLabel : action
    return <button type="button" onClick={handleClick} aria-label={label} title={label}
      disabled={!content.trim()} aria-busy={state === 'loading'} className={className}>
      {state === 'loading' ? <Loader2 size={13} className="animate-spin"/> :
        state === 'playing' ? <Square size={12}/> : <Volume2 size={13}/>}
      {!compact && <span>{label}</span>}
    </button>
  }
  return (
    <div className={`relative inline-flex ${selection ? 'h-full' : ''}`}>
      <Tooltip
        label={system ? action : state !== 'idle' ? t('Stop') : t(selection ? 'Read aloud' : 'Play aloud')}
        side="top"
      >
        <button
          type="button"
          onClick={handleClick}
          aria-label={system ? action : state !== 'idle' ? t('Stop') : t(selection ? 'Read aloud' : 'Play aloud')}
          aria-busy={state === 'loading'}
          className={
            className ??
            `inline-flex items-center justify-center rounded-md p-1 transition-colors ${
              state === 'playing'
                ? 'text-[var(--primary)]'
                : 'text-[var(--muted-foreground)] hover:bg-[var(--muted)]/50 hover:text-[var(--foreground)]'
            }`
          }
        >
          {state === 'loading' ? (
            <Loader2 size={15} strokeWidth={1.8} className="animate-spin" />
          ) : state === 'playing' ? (
            <Square size={13} strokeWidth={1.8} className="fill-current" />
          ) : selection ? (
            <Play size={15} strokeWidth={1.8} className="fill-current" />
          ) : (
            <Volume2 size={15} strokeWidth={1.5} />
          )}
        </button>
      </Tooltip>
    </div>
  )
}
