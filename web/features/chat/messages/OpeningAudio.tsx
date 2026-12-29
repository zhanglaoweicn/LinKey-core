import {useEffect,useRef,useState} from "react";
import {apiFetch,apiUrl} from "@/shared/api/client";
import {getActiveChildId} from "@/lib/tutor-profile-api";

export function OpeningAudio({token}:{token:string}) {
  const player=useRef<HTMLAudioElement>(null);
  const request=useRef<AbortController|null>(null);
  const [state,setState]=useState("idle");
  useEffect(()=>{
    const audio=player.current;
    const child=getActiveChildId();
    const timer=setInterval(()=>{
      if(child!==getActiveChildId()){
        release();
        setState("expired");
      }
    },500);
    return release;
    function release(){
      clearInterval(timer);
      request.current?.abort();
      if(audio?.src){
        audio.pause();
        URL.revokeObjectURL(audio.src);
        audio.removeAttribute("src");
      }
    };
  },[token]);
  async function listen(){
    if(request.current) return;
    const controller=new AbortController();
    request.current=controller;
    setState("loading");
    try {
      const child=getActiveChildId();
      if(!child) throw Error();
      const response=await apiFetch(apiUrl("/api/homework/video-lessons/first-audio"),{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({token,child_id:child}),signal:controller.signal,
      });
      if(!response.ok || response.headers.get("content-type")?.split(";")[0]!=="audio/mpeg") throw Error();
      const blob=await response.blob();
      const audio=player.current;
      if(controller.signal.aborted || !audio) return;
      if(child!==getActiveChildId() || !blob.size || blob.size>2000000) throw Error();
      audio.src=URL.createObjectURL(blob);
      setState("ready");
      void audio.play().catch(()=>{}); // Native controls remain available if autoplay is blocked.
    } catch {
      if(!controller.signal.aborted){
        request.current=null;
        setState("error");
      }
    }
  }
  if(state==="expired") return null;
  return <div className="my-2">
    {state!=="ready" && <button type="button" className="underline" onClick={listen} disabled={state==="loading"}>
      {state==="loading"?"正在载入第一幕…":state==="error"?"试听暂不可用，点击重试":"试听第一幕"}
    </button>}
    <audio hidden={state!=="ready"} ref={player} aria-label="第一幕配音" controls preload="none"/>
  </div>;
}
