import {cleanup,fireEvent,render,screen} from '@testing-library/react'
import {afterEach,it,vi,expect} from 'vitest'
import RegionLesson,{segments,markBounds} from '@/components/camera/RegionLesson'
vi.mock('@/components/tutor/TutorSpeakButton',()=>({default:({text}:{text:string})=><button>{text}</button>}))
afterEach(()=>{cleanup();vi.unstubAllGlobals()})
function open(question='水有2.5升，倒出1升，还剩多少？'){
 render(<RegionLesson src="data:image/png;base64,YQ==" question={question}/>)
 fireEvent.click(screen.getByText('标注讲解'))
 const svg=screen.getByLabelText('题图标注区') as unknown as SVGSVGElement
 svg.getScreenCTM=vi.fn(()=>({inverse:()=>({})})) as any
 svg.setPointerCapture=vi.fn()
 vi.stubGlobal('DOMPoint',class{constructor(public x:number,public y:number){}matrixTransform(){return {x:this.x/2,y:this.y/2}}})
 return svg
}
function add(svg:SVGSVGElement,x=400,y=200){
 fireEvent.pointerDown(svg,{pointerId:1,button:0,clientX:x,clientY:y})
 fireEvent.pointerUp(svg,{pointerId:1,button:0,clientX:100,clientY:100})
}
it('keeps decimal notation and normalizes reversed boxes',()=>{
 expect(segments('2.5米，剩多少？')).toEqual(['2.5米','剩多少'])
 expect(markBounds({a:{x:80,y:90},b:{x:20,y:10},tool:'矩形',role:'条件',note:''})).toEqual({x:20,y:10,width:60,height:80})
})
it('transforms pointer coordinates, magnifies and restores',()=>{
 const svg=open()
 add(svg)
 expect(svg.querySelector('rect')?.getAttribute('width')).toBe('150')
 fireEvent.click(screen.getByText('局部放大'))
 expect(svg.getAttribute('viewBox')).not.toBe('0 0 1000 750')
 fireEvent.click(screen.getByText('返回全图'))
 expect(svg.getAttribute('viewBox')).toBe('0 0 1000 750')
})
it('maps text to each region and isolates speech across steps',()=>{
 const svg=open()
 add(svg)
 fireEvent.change(screen.getByLabelText('关联题干'),{target:{value:'水有2.5升'}})
 expect(screen.getByText('条件。水有2.5升')).toBeTruthy()
 fireEvent.click(screen.getByText('箭头'))
 fireEvent.change(screen.getByLabelText(/新标注/),{target:{value:'求解目标'}})
 add(svg,600,340)
 expect(svg.querySelector('line')).toBeTruthy()
 expect(screen.queryByText('条件。水有2.5升')).toBeNull()
 fireEvent.change(screen.getByLabelText('本步讲解'),{target:{value:'还剩多少'}})
 expect(screen.getByText('求解目标。还剩多少')).toBeTruthy()
 fireEvent.click(screen.getByText('上一步'))
 expect(screen.getByText('条件。水有2.5升')).toBeTruthy()
 fireEvent.click(screen.getByText('删除本步'))
 expect(screen.getByText('求解目标。还剩多少')).toBeTruthy()
})
it('no speech before confirmation, empty taps ignored, escape closes only board',()=>{
 const svg=open('')
 add(svg,100,100)
 expect(screen.queryByLabelText('本步讲解')).toBeNull()
 fireEvent.click(screen.getByText('高亮'));add(svg)
 expect(svg.querySelector('rect')?.getAttribute('fill')).not.toBe('none')
 fireEvent.click(screen.getByText('圈选'));add(svg)
 expect(svg.querySelector('ellipse')).toBeTruthy()
 fireEvent.change(screen.getByLabelText('本步讲解'),{target:{value:'本地笔记'}})
 expect(screen.queryByText('条件。本地笔记')).toBeNull()
 fireEvent.keyDown(window,{key:'Escape'})
 expect(screen.queryByLabelText('题图标注区')).toBeNull()
})
it('binds a suggested target to the next manual annotation',()=>{
 const svg=open()
 fireEvent.click(screen.getByText('求解目标 · 还剩多少'))
 add(svg)
 expect(screen.getByText('求解目标。还剩多少')).toBeTruthy()
})
