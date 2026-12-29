import {constraints,preferences} from './voice-device'
// One-shot local capture. No network or persistent storage.
export class Gate {
  chunks: Float32Array[]=[]
  voiced=0
  quiet=0
  total=0
  triggered=false
  constructor(readonly rate:number,readonly prefs=preferences(),readonly keepAll=false){}
  push(frame: Float32Array){
    const dt=frame.length/this.rate
    this.total+=dt
    const loud=frame.reduce((sum,x)=>sum+x*x,0)>frame.length*this.prefs.level**2
    this.chunks.push(frame.slice())
    if(!this.triggered){
      if(!this.keepAll&&this.chunks.length>Math.ceil(.4/dt))this.chunks.shift()
      this.voiced=loud?this.voiced+dt:0
      if(this.voiced>=.11){
        this.triggered=true
        this.total=0
        return 'interrupt'
      }
      if(this.total>=12)return 'timeout'
    }else{
      this.quiet=loud?0:this.quiet+dt
      if(this.quiet>=this.prefs.pause||this.total>=20)return 'done'
    }
  }
  wav(){
    const n=this.chunks.reduce((s,c)=>s+c.length,0)*2
    const bytes=new ArrayBuffer(44+n),v=new DataView(bytes)
    const label=(off:number,x:string)=>[...x].forEach((c,i)=>v.setUint8(off+i,c.charCodeAt(0)))
    label(0,'RIFF');label(8,'WAVEfmt ');label(36,'data')
    for(const [i,x] of [[4,n+36],[16,16],[24,this.rate],[28,this.rate*2],[40,n]])v.setUint32(i,x,true)
    for(const [i,x] of [[20,1],[22,1],[32,2],[34,16]])v.setUint16(i,x,true)
    let p=44
    for(const c of this.chunks)for(const x of c){v.setInt16(p,Math.max(-1,Math.min(1,x))*32767,true);p+=2}
    return new Blob([bytes],{type:'audio/wav'})
  }
}

export async function listenOnce(signal:AbortSignal,interrupt:()=>void,stop?:AbortSignal){
  const media=await navigator.mediaDevices.getUserMedia(constraints())
  let ctx: AudioContext|undefined
  try{
    signal.throwIfAborted()
    const audio=ctx=new AudioContext()
    const gate=new Gate(audio.sampleRate,preferences(),true)
    const node=audio.createScriptProcessor(2048,1,1)
    const source=audio.createMediaStreamSource(media)
    return await new Promise<Blob|null>((resolve,reject)=>{
      let started=false
      const complete=()=>finish(gate.chunks.length?gate.wav():null)
      stop?.addEventListener('abort',complete,{once:true})
      const timer=setTimeout(()=>finish(null),34000)
      const abort=()=>finish(null)
      function finish(blob:Blob|null){
        clearTimeout(timer)
        stop?.removeEventListener('abort',complete)
        signal.removeEventListener('abort',abort)
        node.onaudioprocess=null
        node.disconnect()
        resolve(blob)
      }
      signal.addEventListener('abort',abort,{once:true})
      node.onaudioprocess=e=>{
        const event=gate.push(e.inputBuffer.getChannelData(0))
        if(!started){
          started=true
          interrupt()
        }
        switch(event){
          case 'interrupt':break
          case 'done':finish(gate.wav());break
          case 'timeout':finish(null)
        }
      }
      source.connect(node);node.connect(audio.destination)
      audio.resume().catch(()=>finish(null))
    })
  }finally{
    media.getTracks().forEach(t=>t.stop())
    void ctx?.close().catch(()=>{})
  }
}
