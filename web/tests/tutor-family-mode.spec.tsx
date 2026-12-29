import {it,expect} from 'vitest'
import {familyMode} from '@/components/tutor/FamilyPreference'
const p={id:'a',name:'a',grade_band:'primary_low',color:'sky',created_at:1}
it('starts older readers with a collapsed help entry and respects explicit choices',()=>{
 expect(familyMode()).toBe('hidden')
 expect(familyMode(p)).toBe('direct')
 for(const grade_band of ['junior','senior_high']){
  expect(familyMode({...p,grade_band})).toBe('optional')
  expect(familyMode({...p,grade_band,family_mode:'direct'})).toBe('direct')
 }
 expect(familyMode({...p,family_mode:'hidden'})).toBe('hidden')
 expect(familyMode({...p,family_mode:'optional'})).toBe('optional')
})
