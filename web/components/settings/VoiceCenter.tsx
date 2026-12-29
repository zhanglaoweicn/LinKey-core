import {useEffect,useRef,useState} from 'react'
import {constraints,defaults,key,preferences,type Prefs} from '@/lib/voice-device'
import {stopSpeech} from '@/lib/speech-focus'

export function VoiceCenter(){
 const [p,set]=useState(defaults)
 const [devices,list]=useState<MediaDeviceInfo[]>([])
 const [msg,say]=useState('')
 const [live,show]=useState(false)
 const [volume,meter]=useState(0)
 const session=useRef<AbortController|null>(null)
 async function refresh(){
  try{list((await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='audioinput'&&d.deviceId))}
  catch{say('设备列表不可用，请检查系统麦克风权限')}
 }
 useEffect(()=>{
  set(preferences())
  void refresh()
  const change=()=>void refresh()
  navigator.mediaDevices?.addEventListener?.('devicechange',change)
  return ()=>{session.current?.abort();navigator.mediaDevices?.removeEventListener?.('devicechange',change)}
 },[])
 function save(patch:Partial<Prefs>){
  const next={...p,...patch}
  try{localStorage.setItem(key,JSON.stringify(next));set(next);say('已保存，下次录音或打开会话时生效')}
  catch{say('无法保存，请检查本机存储权限')}
 }
 function stop(text:string){
  session.current?.abort()
  session.current=null
  show(false);meter(0);say(text)
 }
 async function test(){
  const ac=session.current=new AbortController()
  show(true);say('请对着麦克风说一句话')
  stopSpeech()
  let peak=0
  const timer=setTimeout(()=>stop(peak>=p.level?'音量达到插话阈值':'声音较轻，请检查设备或提高灵敏度'),6000)
  ac.signal.addEventListener('abort',()=>clearTimeout(timer))
  try{
   const stream=await navigator.mediaDevices.getUserMedia(constraints(p))
   const close=()=>stream.getTracks().forEach(t=>t.stop())
   if(ac.signal.aborted){close();return}
   ac.signal.addEventListener('abort',close)
   void refresh()
   const track=stream.getAudioTracks()[0]
   say('正在检测 · '+(track.label||'系统麦克风'))
   const ctx=new AudioContext()
   ac.signal.addEventListener('abort',()=>void ctx.close().catch(()=>{}))
   const analyser=ctx.createAnalyser()
   ctx.createMediaStreamSource(stream).connect(analyser)
   await ctx.resume()
   if(ac.signal.aborted)return
   const samples=new Float32Array(analyser.fftSize)
   const interval=setInterval(()=>{
    analyser.getFloatTimeDomainData(samples)
    const rms=Math.sqrt(samples.reduce((s,x)=>s+x*x,0)/samples.length)
    peak=Math.max(peak,rms)
    meter(Math.min(100,Math.round(60*rms/p.level)))
   },80)
   ac.signal.addEventListener('abort',()=>clearInterval(interval))
  }catch{if(!ac.signal.aborted)stop('无法使用麦克风，请检查设备及系统权限')}
 }
 const unavailable=p.mic&&!devices.some(d=>d.deviceId===p.mic)
 return <section className="mb-6 rounded-2xl border border-[var(--border)] p-4 text-sm">
  <h2 className="font-semibold">语音控制中心</h2>
  <p className="my-2 text-xs opacity-75">本机偏好 · 普通录音和语音插话共用麦克风。会话单独设置的语速优先。模型和音色可在下方配置。</p>
  <fieldset disabled={live} className="grid gap-3 sm:grid-cols-2 [&_select]:block [&_select]:w-full [&_select]:rounded-lg [&_select]:border [&_select]:bg-[var(--background)] [&_select]:p-2">
   <label>首选麦克风<select value={p.mic} onChange={e=>save({mic:e.target.value})}>
    <option value="">跟随系统</option>
    {unavailable&&<option value={p.mic}>未识别首选设备，可能使用系统默认</option>}
    {devices.map((d,i)=><option key={d.deviceId} value={d.deviceId}>{d.label||'麦克风 '+(i+1)}</option>)}
   </select></label>
   <label>默认朗读速度<select value={p.rate} onChange={e=>save({rate:Number(e.target.value)})}>{[.75,1,1.25,1.5,2].map(r=><option key={r} value={r}>{r} 倍</option>)}</select></label>
   <label>插话灵敏度<select value={p.level} onChange={e=>save({level:Number(e.target.value)})}>
    <option value="0.018">高 · 轻声说话</option><option value="0.035">标准</option><option value="0.065">低 · 减少外放误触</option>
   </select></label>
   <label>停顿多久结束插话<select value={p.pause} onChange={e=>save({pause:Number(e.target.value)})}>{[.75,1.1,1.8].map(n=><option key={n} value={n}>{n} 秒</option>)}</select></label>
   <label><input type="checkbox" checked={p.echo} onChange={e=>save({echo:e.target.checked})}/> 请求设备回声消除</label>
   <button type="button" onClick={()=>save(defaults)}>恢复本机默认值</button>
  </fieldset>
  <div className="mt-4 flex flex-wrap items-center gap-3">
   <button className="rounded-lg bg-blue-600 px-3 py-2 text-white" type="button" onClick={()=>live?stop('检测已停止'):void test()}>{live?'停止检测':'检测麦克风'}</button>
   {live&&<progress aria-label="麦克风音量" value={volume} max={100}/>}
   <span className="text-xs" role="status">{msg||'本地检测 6 秒，不保存、不上传音频'}</span>
  </div>
 </section>
}