import {act,cleanup,fireEvent,render,screen} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import ScreenQuestion,{oneFrame} from '@/components/chat/home/ScreenQuestion'
vi.mock('@/components/homework/ShotCropper',()=>({default:({onConfirm,hideWhole}:any)=><>
 <button onClick={()=>onConfirm(null,null)}>no selection</button>
 <button onClick={()=>onConfirm({x:.1,y:.1,w:.2,h:.3},'data:image/jpeg;base64,Yg==')}>{hideWhole?'crop':'whole'}</button></>}))
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals()})
function setup(){
 const stop=vi.fn()
 const stream={getTracks:()=>[{stop}]}
 const capture=vi.fn(async()=>stream)
 vi.stubGlobal('navigator',{mediaDevices:{getDisplayMedia:capture}})
 vi.spyOn(HTMLMediaElement.prototype,'play').mockResolvedValue()
 vi.spyOn(HTMLVideoElement.prototype,'videoWidth','get').mockReturnValue(600)
 vi.spyOn(HTMLVideoElement.prototype,'videoHeight','get').mockReturnValue(400)
 const drawImage=vi.fn()
 vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({drawImage} as any)
 vi.spyOn(HTMLCanvasElement.prototype,'toDataURL').mockReturnValue('data:image/png;base64,YQ==')
 return {stop,stream,capture,drawImage}
}
it('one gesture, video only, one frame and no full image handoff',async()=>{
 const {stop,capture,drawImage}=setup()
 const accept=vi.fn()
 render(<ScreenQuestion close={vi.fn()} accept={accept}/>)
 expect(capture).not.toHaveBeenCalled()
 fireEvent.click(screen.getByText('选择窗口并截取一帧'))
 await screen.findByText('crop')
 expect(capture).toHaveBeenCalledWith({audio:false,video:true})
 expect(drawImage).toHaveBeenCalledOnce()
 expect(stop).toHaveBeenCalledOnce()
 fireEvent.click(screen.getByText('no selection'))
 expect(screen.queryByText('确认发送选区并读题')).toBeNull()
 fireEvent.click(screen.getByText('crop'))
 fireEvent.click(screen.getByText('重新框选'))
 fireEvent.click(screen.getByText('crop'))
 expect(accept).not.toHaveBeenCalled()
 fireEvent.click(screen.getByText('确认发送选区并读题'))
 expect(accept).toHaveBeenCalledWith('data:image/jpeg;base64,Yg==')
})
it('releases late permission on scope unmount',async()=>{
 const {capture,stop,stream,drawImage}=setup()
 let allow!:(s:typeof stream)=>void
 capture.mockImplementationOnce(()=>new Promise(r=>allow=r))
 const view=render(<ScreenQuestion close={vi.fn()} accept={vi.fn()}/>)
 fireEvent.click(screen.getByText('选择窗口并截取一帧'))
 view.unmount()
 await act(async()=>allow(stream))
 expect(stop).toHaveBeenCalledOnce()
 expect(drawImage).not.toHaveBeenCalled()
})
it('release on failed play',async()=>{
 const {stop}=setup()
 vi.mocked(HTMLMediaElement.prototype.play).mockRejectedValueOnce(Error())
 await expect(oneFrame(new AbortController().signal)).rejects.toBeDefined()
 expect(stop).toHaveBeenCalledOnce()
})
it('no permission prompt if unsupported',()=>{
 vi.stubGlobal('navigator',{})
 const close=vi.fn()
 render(<ScreenQuestion close={close} accept={vi.fn()}/>)
 fireEvent.click(screen.getByText('选择窗口并截取一帧'))
 expect(screen.getByRole('alert').textContent).toContain('Win + Shift + S')
 fireEvent.keyDown(window,{key:'Escape'})
 expect(close).toHaveBeenCalledOnce()
})