import {expect,it} from 'vitest'
import {PageWatch,getCues} from '@/lib/page-watch'
const page=()=>new Uint8Array(96*72).fill(200)
function stable(w:PageWatch,f:Uint8Array){
 let msg=''
 for(let i=0;i<6;i++)msg=w.push(f)
 return msg
}
it('waits for a quiet interval and tolerates exposure shifts',()=>{
 const w=new PageWatch()
 expect(w.push(page())).not.toContain('稳定')
 expect(stable(w,page())).toContain('稳定')
 expect(w.push(page().fill(150))).toContain('稳定')
})
it('localizes changes after a pause',()=>{
 const w=new PageWatch()
 stable(w,page())
 const f=page()
 for(let y=48;y<68;y++)f.fill(0,y*96+70,y*96+90)
 expect(w.push(f)).toContain('移动')
 expect(stable(w,f)).toContain('下右')
})
it('distinguishes major changes and forgets a previous stream',()=>{
 const w=new PageWatch()
 stable(w,page())
 const f=page().fill(0,0,2400)
 expect(stable(w,f)).toContain('可能翻页')
 expect(stable(new PageWatch(),f)).toContain('稳定')
})
it('extracts known values and target when no model fragments arrive',()=>{
 const result=getCues('2. 一个水杯，装有2.5升水，还剩多少？')
 expect(result.map(c=>c.role)).toEqual(['条件','已知量','求解目标'])
 expect(result[1].text).toBe('装有2.5升水')
})
it('rejects model suggestions not in the current question',()=>{
 const valid={role:'已知量',text:'3米'}
 expect(getCues('绳长3米',[valid,{role:'条件',text:'2米'}])).toEqual([valid])
})