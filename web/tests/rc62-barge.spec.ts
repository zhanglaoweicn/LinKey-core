import {it,expect,vi,afterEach} from 'vitest'
import {Gate,listenOnce} from '@/lib/barge-in'
import {claimSpeech,stopSpeech,interruptSpeech,voiceHeld,holdVoice} from '@/lib/speech-focus'
afterEach(()=>{stopSpeech();vi.unstubAllGlobals()})
const frame=(n:number)=>new Float32Array(480).fill(n)
it('ignores low noise and isolated knocks, expires',()=>{
 const g=new Gate(48000)
 for(let i=0;i<1199;i++)expect(g.push(frame(i%100===0?.3:.005))).toBeUndefined()
 expect([g.push(frame(0)),g.push(frame(0))]).toContain('timeout')
 expect(g.chunks.length).toBeLessThanOrEqual(40)
})
it('interrupts once with preroll and ends on silence',async()=>{
 const g=new Gate(48000)
 const events=Array.from({length:180},(_,i)=>g.push(frame(i>=30&&i<60?.08:0))).filter(Boolean)
 expect(events[0]).toBe('interrupt')
 expect(events[1]).toBe('done')
 expect(events.filter(e=>e==='interrupt')).toHaveLength(1)
 expect(g.wav().size).toBe(44+960*g.chunks.length)
})
it('caps continuous input',()=>{
 const g=new Gate(48000)
 for(let i=0;i<2020;i++)if(g.push(frame(.1))==='done')return
 throw Error('no cap')
})
it('late permission after navigation closes device',async()=>{
 const stop=vi.fn()
 vi.stubGlobal('navigator',{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[{stop}]})}})
 const ac=new AbortController()
 const result=listenOnce(ac.signal,vi.fn())
 ac.abort()
 await expect(result).rejects.toBeDefined()
 expect(stop).toHaveBeenCalledOnce()
})
it('resume is one shot',async()=>{
 const play=vi.fn(async()=>{})
 claimSpeech({},vi.fn(),()=>play)
 const p=interruptSpeech()!
 expect(await p.resume()).toBe(true)
 expect(await p.resume()).toBe(false)
 expect(play).toHaveBeenCalledOnce()
})
it('stale playback never resumes or stops new lease',async()=>{
 const owner={},play=vi.fn(async()=>{}),next=vi.fn()
 claimSpeech(owner,vi.fn(),()=>play)
 const p=interruptSpeech()!
 claimSpeech(owner,next)
 expect(await p.resume()).toBe(false)
 p.discard()
 expect(next).not.toHaveBeenCalled()
 expect(play).not.toHaveBeenCalled()
})
it('stops non-resumable output and isolates capture ownership',()=>{
 const stop=vi.fn(),owner={}
 claimSpeech({},stop)
 expect(interruptSpeech()).toBeUndefined()
 expect(stop).toHaveBeenCalledOnce()
 holdVoice(owner,true);holdVoice({},false)
 expect(voiceHeld()).toBe(true)
 holdVoice(owner,false)
 expect(voiceHeld()).toBe(false)
})
it('interrupts on the first frame and retains quiet speech until manual finish',async()=>{
 const stop=vi.fn(),interrupt=vi.fn(),finish=new AbortController()
 const node={connect:vi.fn(),disconnect:vi.fn(),onaudioprocess:null as any}
 vi.stubGlobal('navigator',{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[{stop}]})}})
 vi.stubGlobal('AudioContext',class {
   sampleRate=48000
   createScriptProcessor(){return node}
   createMediaStreamSource(){return {connect:vi.fn()}}
   async resume(){}
   async close(){}
 })
 const result=listenOnce(new AbortController().signal,interrupt,finish.signal)
 await vi.waitFor(()=>expect(node.onaudioprocess).toBeTruthy())
 expect(interrupt).not.toHaveBeenCalled()
 for(let i=0;i<100;i++)node.onaudioprocess({inputBuffer:{getChannelData:()=>frame(.01)}})
 expect(interrupt).toHaveBeenCalledOnce()
 finish.abort()
 expect((await result)?.size).toBe(96044)
 expect(stop).toHaveBeenCalledOnce()
})
