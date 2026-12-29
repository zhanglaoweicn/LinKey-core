type Resume=()=>Promise<void>
type Lease={owner:object;stop:()=>void;pause?:()=>Resume|undefined;paused?:boolean}
let active:Lease|undefined
const subscribers=new Set<()=>void>()
export function subscribeSpeech(fn:()=>void){
  subscribers.add(fn)
  return ()=>{subscribers.delete(fn)}
}
export function playingSpeech(){return !!active && !active.paused}
function notify(){subscribers.forEach(fn=>fn())}
let blocked:object|undefined
export function holdVoice(owner:object,hold:boolean){
  if(hold)blocked=owner
  else if(blocked===owner)blocked=undefined
}
export function speechBusy(){return !!active||!!blocked}
export function voiceHeld(){return !!blocked}
export function stopSpeech(){
  const old=active
  active=undefined
  old?.stop();notify()
}
export function claimSpeech(owner:object,stop:()=>void,pause?:Lease['pause']){
  stopSpeech()
  active={owner,stop,pause};notify()
}
export function releaseSpeech(owner:object){
  if(active?.owner===owner){active=undefined;notify()}
}
export function interruptSpeech(){
  const old=active
  if(!old || old.paused)return
  const resume=old.pause?.()
  if(!resume){stopSpeech();return}
  old.paused=true;notify()
  return {
    discard(){if(active===old)stopSpeech()},
    async resume(){
      if(active!==old||!old.paused||blocked)return false
      old.paused=false;notify()
      try{await resume();return active===old}
      catch{if(active===old)stopSpeech();return false}
    }
  }
}
