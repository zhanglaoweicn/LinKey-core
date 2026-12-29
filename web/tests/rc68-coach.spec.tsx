import {act,cleanup,render,screen,fireEvent} from '@testing-library/react'
import {beforeEach,afterEach,expect,it,vi} from 'vitest'
import {StudyCoach} from '@/components/camera/StudyCoach'
import {claimSpeech,stopSpeech} from '@/lib/speech-focus'
vi.mock('@/components/tutor/TutorSpeakButton',()=>({default:({text}:{text:string})=><button>{text}</button>}))
beforeEach(()=>{vi.useFakeTimers()})
afterEach(()=>{cleanup();stopSpeech();vi.useRealTimers()})
const tick=(s:number)=>act(()=>{vi.advanceTimersByTime(s*1000)})
const click=(s:string)=>fireEvent.click(screen.getByText(s))
const offered=()=>!!screen.queryByText('需要一点提示吗？')
const start=()=>click('开启陪学提醒')
it('requires opt in and never speaks or provides hints without a click',()=>{
 const help=vi.fn()
 render(<StudyCoach activity={0} tip="检查单位" onHelp={help}/>)
 tick(200);expect(offered()).toBe(false)
 start();tick(59);expect(offered()).toBe(false)
 tick(1);expect(offered()).toBe(true)
 expect(help).not.toHaveBeenCalled()
 expect(screen.queryByText('检查单位')).toBeNull()
 click('看提示');expect(help).toHaveBeenCalledOnce()
})
it('resets after writing and pauses when busy',()=>{
 const view=render(<StudyCoach activity={0} tip="提示"/>)
 start();tick(50)
 view.rerender(<StudyCoach activity={1} tip="提示"/>)
 tick(59);expect(offered()).toBe(false)
 claimSpeech({},vi.fn());tick(70)
 expect(offered()).toBe(false)
 stopSpeech();tick(60);expect(offered()).toBe(true)
})
it('cooldown and offer limit',()=>{
 render(<StudyCoach activity={0} tip="提示"/>)
 start();tick(60);click('再想想')
 tick(119);expect(offered()).toBe(false)
 tick(1);tick(60);expect(offered()).toBe(true)
 click('看提示');click('继续练习');tick(500)
 expect(offered()).toBe(false)
})
it('pause, resume, close, configurable delay',()=>{
 render(<StudyCoach activity={0} tip="提示"/>)
 start();fireEvent.change(screen.getByLabelText('安静多久后询问'),{target:{value:'30'}})
 click('暂停陪学');tick(100);expect(offered()).toBe(false)
 click('恢复陪学');tick(30);expect(offered()).toBe(true)
 click('关闭提醒');tick(150);expect(offered()).toBe(false)
})
it('no prompting on dark or moving frames',()=>{
 render(<StudyCoach activity={10} tip="提示" camera blocked/>)
 start();tick(300);expect(offered()).toBe(false)
})