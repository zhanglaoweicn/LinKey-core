"use client"
import RegionLesson from "@/components/camera/RegionLesson"
import {useEffect,useRef,useState} from "react"
import {createPortal} from "react-dom"
import ShotCropper from "@/components/homework/ShotCropper"

export async function oneFrame(signal:AbortSignal){
 const stream=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false})
 const video=document.createElement("video")
 let stopped=false
 const stop=()=>{if(!stopped){stopped=true;stream.getTracks().forEach(t=>t.stop())}}
 let timer:ReturnType<typeof setTimeout>|undefined
 let abort=()=>{}
 try{
  signal.throwIfAborted()
  video.muted=true
  video.srcObject=stream
  await Promise.race([video.play(),new Promise<never>((_,reject)=>{
   abort=()=>reject(new Error("cancelled"))
   signal.addEventListener("abort",abort,{once:true})
   timer=setTimeout(()=>reject(new Error("timeout")),6000)
  })])
  signal.throwIfAborted()
  const w=video.videoWidth,h=video.videoHeight
  if(!w||!h)throw Error("empty")
  const c=document.createElement("canvas")
  const scale=Math.min(1,4096/Math.max(w,h))
  c.width=Math.round(w*scale);c.height=Math.round(h*scale)
  const ctx=c.getContext("2d")
  if(!ctx)throw Error("canvas")
  ctx.drawImage(video,0,0,c.width,c.height)
  stop()
  return c.toDataURL("image/png")
 }finally{
  clearTimeout(timer)
  signal.removeEventListener("abort",abort)
  stop()
  video.srcObject=null
 }
}

export default function ScreenQuestion({close,accept}:{close:()=>void;accept:(url:string)=>void}){
 const [image,setImage]=useState("")
 const [crop,setCrop]=useState("")
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState("")
 const request=useRef<AbortController|null>(null)
 const alive=useRef(true)
 useEffect(()=>{
  alive.current=true
  const escape=(e:KeyboardEvent)=>{if(e.key==="Escape"){e.preventDefault();close()}}
  window.addEventListener("keydown",escape)
  return ()=>{alive.current=false;request.current?.abort();window.removeEventListener("keydown",escape)}
 },[close])
 async function choose(){
  if(!navigator.mediaDevices?.getDisplayMedia){setError("当前环境不支持窗口选择，请按 Win + Shift + S 截取题目，关闭后粘贴。");return}
  const ac=request.current=new AbortController()
  setBusy(true);setError("");setImage("");setCrop("")
  try{
   const data=await oneFrame(ac.signal)
   if(!ac.signal.aborted)setImage(data)
  }catch{
   if(!ac.signal.aborted)setError("未取得画面。可重新选择，或按 Win + Shift + S 截图后粘贴。")
  }finally{if(!ac.signal.aborted)setBusy(false)}
 }
 return createPortal(<div role="dialog" aria-modal="true" aria-label="屏幕选题" className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/60 p-4">
  <div className={'flex max-h-[92vh] w-full flex-col gap-3 rounded-2xl bg-[var(--background)] p-5 text-sm text-[var(--foreground)] '+(image?'h-[90vh] max-w-5xl':'max-w-lg')}>
   <div className="flex items-center justify-between"><strong>屏幕选题 · {crop?'确认选区':image?'本地框选':'选择窗口'}</strong>
   <button autoFocus type="button" onClick={close}>取消</button></div>
   {crop?<><p>仅将下方选区发送至已配置的读题服务，可能消耗额度。请避开姓名、账号和其他隐私。</p>
    <img className="min-h-0 flex-1 object-contain" src={crop} alt="待识别的选区"/>
    <div className="flex justify-end gap-4"><RegionLesson src={crop}/><button type="button" onClick={()=>setCrop("")}>重新框选</button>
    <button type="button" className="rounded-xl bg-blue-600 px-4 py-2 text-white" onClick={()=>accept(crop)}>确认发送选区并读题</button></div></>:
    image?<><p>共享已停止。拖框保留题干、图和必要条件，下一步先预览。</p>
    <div className="min-h-0 flex-1"><ShotCropper fill hideWhole src={image} alt="本地截屏" confirmLabel="预览选区"
      onConfirm={(box,data)=>{if(alive.current&&box&&data&&data!==image)setCrop(data)}}/></div></>:
    <><p>先打开题目，再选择它所在的窗口。只截取一帧，随即停止共享，不录声音。框选并确认前不会上传。</p>
    <p>读题后可核对文字，在当前对话里解题、画图讲或生成课件。</p>
    {error&&<p role="alert">{error}</p>}
    <button type="button" disabled={busy} onClick={choose} className="rounded-xl bg-blue-600 px-4 py-2 text-white">{busy?'等待窗口授权…':'选择窗口并截取一帧'}</button></>}
  </div>
 </div>,document.body)
}