import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import {VoiceCenter} from '@/components/settings/VoiceCenter'
import {constraints,defaults,key,preferences} from '@/lib/voice-device'
import {Gate} from '@/lib/barge-in'
afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.removeItem(key)})
it('rejects malformed values',()=>{
 localStorage.setItem(key,'{')
 expect(preferences()).toEqual(defaults)
 localStorage.setItem(key,JSON.stringify({level:-1,rate:88,pause:'1',mic:123}))
 expect(preferences()).toEqual(defaults)
})
it('device selection and reset never open the microphone',async()=>{
 const getUserMedia=vi.fn()
 vi.stubGlobal('navigator',{mediaDevices:{enumerateDevices:async()=>[{kind:'audioinput',label:'USB mic',deviceId:'A'}],getUserMedia}})
 render(<VoiceCenter/>)
 await screen.findByText('USB mic')
 fireEvent.change(screen.getByLabelText(/首选麦克风/),{target:{value:'A'}})
 fireEvent.change(screen.getByLabelText(/默认朗读速度/),{target:{value:'1.25'}})
 fireEvent.click(screen.getByRole('checkbox'))
 expect(preferences().rate).toBe(1.25)
 expect(constraints().audio).toEqual({deviceId:{ideal:'A'},echoCancellation:false,noiseSuppression:true})
 fireEvent.click(screen.getByText('恢复本机默认值'))
 expect(preferences()).toEqual(defaults)
 expect(getUserMedia).not.toHaveBeenCalled()
})
it('stops late microphone after cancellation',async()=>{
 let resolve!:(stream:unknown)=>void
 const stop=vi.fn()
 vi.stubGlobal('navigator',{mediaDevices:{enumerateDevices:async()=>[],getUserMedia:()=>new Promise(r=>resolve=r)}})
 render(<VoiceCenter/>)
 fireEvent.click(screen.getByText('检测麦克风'))
 fireEvent.click(screen.getByText('停止检测'))
 await act(async()=>resolve({getTracks:()=>[{stop}]}))
 expect(stop).toHaveBeenCalledOnce()
})
it('releases live device when leaving page',async()=>{
 const stop=vi.fn(),close=vi.fn(async()=>{})
 vi.stubGlobal('navigator',{mediaDevices:{enumerateDevices:async()=>[],getUserMedia:async()=>({getTracks:()=>[{stop}],getAudioTracks:()=>[{label:'Test mic'}]})}})
 vi.stubGlobal('AudioContext',class{
  close=close
  resume=async()=>{}
  createAnalyser=()=>({fftSize:128,getFloatTimeDomainData:vi.fn()})
  createMediaStreamSource=()=>({connect:vi.fn()})
 })
 const view=render(<VoiceCenter/>)
 fireEvent.click(screen.getByText('检测麦克风'))
 await screen.findByText(/Test mic/)
 view.unmount()
 expect(stop).toHaveBeenCalledOnce()
 expect(close).toHaveBeenCalledOnce()
})
it('adjusts threshold and end silence',()=>{
 const soft=new Gate(48000,{...defaults,level:.018,pause:.75})
 const loud=new Gate(48000,{...defaults,level:.065})
 const f=new Float32Array(480).fill(.024)
 for(let i=0;i<15;i++){soft.push(f);loud.push(f)}
 expect(soft.triggered).toBe(true)
 expect(loud.triggered).toBe(false)
 expect(Array.from({length:80},()=>soft.push(f.fill(0)))).toContain('done')
})