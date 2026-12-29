import {afterEach,expect,it,vi} from 'vitest'
import {render,cleanup,screen,fireEvent} from '@testing-library/react'
import {arithmetic,inspect,attempts} from '@/lib/work-review'
import {PageWatch} from '@/lib/page-watch'
import {WorkReview} from '@/components/camera/WorkReview'
vi.mock('@/lib/tutor-profile-api',()=>({getActiveChildId:()=>'sample'}))
afterEach(()=>{cleanup();localStorage.clear()})
it('checks simple equalities exactly and ignores incomplete work',()=>{
 for(const line of ['0.1+0.2=0.3','1/2=2/4=0.5','5−7=-2','12÷4=3','0.2×0.5=0.1'])expect(arithmetic(line)).toBe(true)
 for(const line of ['x=3','1/0=3','2 1=21','3+4','3+2*4=11'])expect(arithmetic(line)).toBeNull()
 expect(arithmetic('3×2=7')).toBe(false)
})
it('earliest suspicion wins and stale model result is dropped',()=>{
 const steps=['x=2','2+2=5','5-1=3']
 const model={steps,suspect:0,reason:'列式'}
 expect(inspect(steps,model)?.index).toBe(0)
 expect(inspect(['x=1',...steps.slice(1)],model)?.index).toBe(1)
 expect(inspect(steps,{...model,suspect:2})?.index).toBe(1)
})
it('localizes new dark strokes after motion',()=>{
 const w=new PageWatch(),frame=new Uint8Array(6912).fill(200)
 for(let i=0;i<6;i++)w.push(frame)
 const next=frame.slice();next.fill(10,0,25)
 for(let i=0;i<6;i++)w.push(next)
 expect(w.message).toContain('疑似新增笔迹')
})
it.each([true,false])('separates confirmed attempts, assisted %s',assisted=>{
 render(<WorkReview problem={{id:'a',question_text:'练习',answer_text:'1+2=3；3×2=7',kp_tags:[{kp_id:'k1',label:'乘法'}]}}/>)
 expect(screen.getByRole('status',{hidden:true}).textContent).toContain('第 2 步')
 fireEvent.click(screen.getByText(/检查手写步骤/))
 if(assisted)fireEvent.click(screen.getByText('给我一个提示'))
 fireEvent.change(screen.getByLabelText('关联知识点'),{target:{value:'k1'}})
 fireEvent.click(screen.getByRole('checkbox'))
 fireEvent.click(screen.getByText('记录到本机'))
 expect(attempts('sample')[0].mode).toBe(assisted?'提示后练习':'独立尝试')
 expect(JSON.stringify(attempts('sample'))).not.toContain('3×2')
 expect(attempts('other')).toEqual([])
})