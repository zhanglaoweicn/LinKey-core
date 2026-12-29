import {useEffect,useRef,useState,useSyncExternalStore} from 'react'
import {apiFetch,apiUrl} from '@/lib/api'
import {recognize} from '@/lib/voice-stream'
import {listenOnce} from '@/lib/barge-in'
import {subscribeSpeech,playingSpeech,holdVoice,interruptSpeech} from '@/lib/speech-focus'

export function VoiceInterruption({busy,cancel,onText,lock}:{
 busy:boolean;cancel:()=>void;onText:(s:string)=>void;lock:(v:boolean)=>void
}){
 const playing=useSyncExternalStore(subscribeSpeech,playingSpeech,()=>false)
 const finish=useRef<AbortController|null>(null)
 const [phase,set]=useState<'idle'|'listen'|'record'|'confirm'|'sending'>('idle')
 const [note,show]=useState('')
 const request=useRef<AbortController|null>(null)
 const audio=useRef<Blob|null>(null)
 const paused=useRef<ReturnType<typeof interruptSpeech>>(undefined)
 const current=useRef({busy,cancel})
 current.current={busy,cancel}
 function clear(){
   request.current?.abort()
   request.current=null
   audio.current=null
   holdVoice(paused,false)
   lock(false)
 }
 useEffect(()=>()=>{clear();paused.current?.discard()},[])
 function reset(msg=''){clear();set('idle');show(msg)}
 async function start(){
   paused.current?.discard()
   paused.current=undefined
   const ac=request.current=new AbortController()
   finish.current=new AbortController()
   lock(true);show('');set('listen')
   try{
     const clip=await listenOnce(ac.signal,()=>{
       if(ac.signal.aborted)return
       holdVoice(paused,true)
       paused.current=interruptSpeech()
       set('record')
       if(current.current.busy)current.current.cancel()
     },finish.current.signal)
     if(ac.signal.aborted)return
     if(!clip)return reset('未检测到说话声，请检查麦克风或调高灵敏度')
     audio.current=clip
     set('confirm')
   }catch{if(!ac.signal.aborted)reset('无法监听，请检查麦克风权限')}
 }
 async function send(){
   const ac=request.current
   if(!audio.current||!ac)return
   set('sending')
   try{
     const body=new FormData()
     body.append('file',audio.current,'question.wav')
     const resp=await apiFetch(apiUrl('/api/voice/stt'),{method:'POST',body,signal:ac.signal,headers:{Accept:'application/x-ndjson'}})
     if(!resp.ok)throw Error()
     const text=await recognize(resp,ac.signal,s=>{if(!ac.signal.aborted)show(s)})
     if(ac.signal.aborted)return
     if(text.trim())onText(text.trim())
     reset(text.trim()?'请核对输入框后发送':'未听清，请重试')
   }catch{if(!ac.signal.aborted)reset('转写失败，请重试')}
 }
 const available=busy||playing
 if(phase==='idle'&&!available&&!paused.current&&!note)return null
 return <div className="flex flex-wrap items-center gap-2 px-2 py-1 text-xs text-slate-500">
   {phase==='idle'?<>
     {available&&<button type="button" className="font-medium text-blue-600" onClick={start}>语音插话</button>}
     {paused.current&&<button type="button" onClick={async()=>{
       const p=paused.current
       paused.current=undefined
       show('恢复中…')
       const ok=await p?.resume()
       if(!request.current)show(ok?'':'原朗读已结束，可发送“继续”')
     }}>继续原朗读</button>}
     <span role="status">{note||(available?'点击打断并录音':'')}</span>
   </>:<>
    <span role="status" className="max-w-xs truncate">{phase==='listen'?'正在开启麦克风…':phase==='record'?'正在录音，请在 12 秒内开口，停顿后自动结束':phase==='confirm'?'录音仅在本机，确认后送至语音服务':note||'正在转写…'}</span>
    {phase==='record'&&<button type="button" onClick={()=>finish.current?.abort()}>结束录音</button>}
    {phase==='confirm'&&<button type="button" onClick={send}>确认转写</button>}
    <button type="button" onClick={()=>reset()}>取消</button>
   </>}
 </div>
}
