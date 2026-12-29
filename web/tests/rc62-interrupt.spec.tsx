import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import {VoiceInterruption} from '@/components/chat/home/VoiceInterruption'
import {claimSpeech,voiceHeld,stopSpeech} from '@/lib/speech-focus'
import {listenOnce} from '@/lib/barge-in'
import {apiFetch} from '@/lib/api'
import {recognize} from '@/lib/voice-stream'
vi.mock('@/lib/api',()=>({apiFetch:vi.fn(),apiUrl:(s:string)=>s}))
vi.mock('@/lib/barge-in',()=>({listenOnce:vi.fn()}))
vi.mock('@/lib/voice-stream',()=>({recognize:vi.fn()}))
afterEach(()=>{cleanup();stopSpeech();vi.resetAllMocks()})
function setup(){
 const props={busy:true,cancel:vi.fn(),onText:vi.fn(),lock:vi.fn()}
 const play=vi.fn(async()=>{})
 claimSpeech({},vi.fn(),()=>play)
 vi.mocked(listenOnce).mockImplementation(async(_,interrupt)=>{interrupt();return new Blob(['sample'])})
 vi.mocked(apiFetch).mockResolvedValue({ok:true} as Response)
 const view=render(<VoiceInterruption key="A" {...props}/>)
 expect(listenOnce).not.toHaveBeenCalled()
 fireEvent.click(screen.getByText('语音插话'))
 return {props,play,view}
}
it('requires explicit upload and explicit resume',async()=>{
 const {props,play}=setup()
 const confirm=await screen.findByText('确认转写')
 expect(apiFetch).not.toHaveBeenCalled()
 expect(voiceHeld()).toBe(true)
 expect(props.cancel).toHaveBeenCalledOnce()
 vi.mocked(recognize).mockResolvedValue('上一步为什么')
 fireEvent.click(confirm)
 await waitFor(()=>expect(props.onText).toHaveBeenCalledWith('上一步为什么'))
 expect(apiFetch).toHaveBeenCalledOnce()
 expect(voiceHeld()).toBe(false)
 expect(play).not.toHaveBeenCalled()
 fireEvent.click(screen.getByText('继续原朗读'))
 await waitFor(()=>expect(play).toHaveBeenCalledOnce())
})
it('cancel discards local recording',async()=>{
 setup()
 await screen.findByText('确认转写')
 fireEvent.click(screen.getByText('取消'))
 expect(voiceHeld()).toBe(false)
 expect(apiFetch).not.toHaveBeenCalled()
})
it('scope switch aborts pending upload and ignores delayed text',async()=>{
 const {props,view,play}=setup()
 let finish!:(v:string)=>void
 vi.mocked(recognize).mockImplementation(()=>new Promise(resolve=>{finish=resolve}))
 fireEvent.click(await screen.findByText('确认转写'))
 await waitFor(()=>expect(recognize).toHaveBeenCalledOnce())
 view.rerender(<VoiceInterruption key="B" {...props}/>)
 expect(vi.mocked(recognize).mock.calls[0][1].aborted).toBe(true)
 await act(async()=>finish('旧学生问题'))
 expect(props.onText).not.toHaveBeenCalled()
 expect(play).not.toHaveBeenCalled()
 expect(screen.queryByText('继续原朗读')).toBeNull()
})
it('shows the interruption action only while playback is active on an idle chat',()=>{
 render(<VoiceInterruption busy={false} cancel={vi.fn()} onText={vi.fn()} lock={vi.fn()}/>)
 expect(screen.queryByText('语音插话')).toBeNull()
 act(()=>claimSpeech({},vi.fn()))
 expect(screen.getByText('语音插话')).toBeTruthy()
 act(()=>stopSpeech())
 expect(screen.queryByText('语音插话')).toBeNull()
})
