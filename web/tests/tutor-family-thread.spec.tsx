import {expect,it} from 'vitest'
import {boxOf,eventsFor,needsAction,isAsk,stateOf,type Mark} from '@/components/tutor/FamilyThread'

const ask:Mark={annotation_id:'q1',locator:1,quote:'',kind:'note',note:'问家长',created_at:1,source_anchor:'family:box:0.15,0.2,0.5,0.4'}
function event(action:string,time:number,id='q1'):Mark {
  return {...ask,annotation_id:'a'+time,created_at:time,source_anchor:'family:event:'+id+':'+action}
}
it('keeps the selected area relative to the page',()=>{
 expect(boxOf(ask)).toEqual([0.15,0.2,0.5,0.4])
 expect(boxOf({...ask,source_anchor:''})).toBeUndefined()
})
it('separates conversations on the same page and orders their replies',()=>{
 const a=event('reply',2),b=event('done',3)
 expect(isAsk(a)).toBe(false)
 expect(eventsFor(ask,[ask,b,event('again',4,'q11'),a])).toEqual([a,b])
})
it('waits for the child and permits another question after confirmation',()=>{
 const events:Mark[]=[]
 for(const [action,state] of [['reply','家长已回复'],['done','等孩子确认'],['again','等家长回复'],['reply','家长已回复'],['yes','孩子已听懂'],['again','等家长回复']]){
  events.push(event(action,events.length+2))
  expect(stateOf(events)).toContain(state)
 }
})

it('only notifies the person who can take the next step',()=>{
 expect(needsAction([],true)).toBe(true)
 expect(needsAction([],false)).toBe(false)
 for(const action of ['reply','done','again','yes']){
  expect(needsAction([event(action,1)],true)).toBe(action==='again')
  expect(needsAction([event(action,1)],false)).toBe(['reply','done'].includes(action))
 }
 expect(isAsk({...ask,source_anchor:'personal:note'})).toBe(false)
})
